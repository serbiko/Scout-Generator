"""
Detecção de capacidade do sistema + escolha de parâmetros de performance.

Decide, em tempo de execução, se a transcrição roda na GPU (CUDA) ou na CPU e
seleciona o modelo Whisper, a quantização E os parâmetros de velocidade
(beam_size, threads) mais adequados ao hardware.

O "modo" controla o equilíbrio velocidade × qualidade:
    rapido      -> modelos pequenos, decodificação gananciosa (mais rápido)
    equilibrado -> modelo médio com ajustes de velocidade
    preciso     -> modelo grande, busca em feixe (mais lento, mais preciso)
"""
from __future__ import annotations

import os
from dataclasses import dataclass, asdict

MODOS_VALIDOS = ("rapido", "equilibrado", "preciso")


@dataclass
class PlanoExecucao:
    """Como a transcrição deve ser executada nesta máquina."""
    device: str          # "cuda" ou "cpu"
    compute_type: str    # ex.: "int8_float16", "int8"
    modelo: str          # ex.: "large-v3", "small", "base"
    beam_size: int       # 1 = ganancioso (rápido); >1 = busca em feixe
    cpu_threads: int     # núcleos usados na CPU (0 = padrão da lib)
    modo: str            # rapido | equilibrado | preciso
    descricao: str       # texto amigável para o usuário
    # hardware detectado (informativo)
    tem_cuda: bool
    num_gpus: int
    nome_gpu: str | None
    vram_gb: float | None
    num_cpus: int
    ram_gb: float | None

    def to_dict(self) -> dict:
        return asdict(self)


def _detectar_cuda() -> tuple[int, str | None, float | None]:
    num_gpus = 0
    nome_gpu = None
    vram_gb = None
    try:
        import ctranslate2  # type: ignore
        num_gpus = ctranslate2.get_cuda_device_count()
    except Exception:
        num_gpus = 0
    if num_gpus > 0:
        try:
            import torch  # type: ignore
            if torch.cuda.is_available():
                nome_gpu = torch.cuda.get_device_name(0)
                props = torch.cuda.get_device_properties(0)
                vram_gb = round(props.total_memory / (1024 ** 3), 1)
        except Exception:
            pass
    return num_gpus, nome_gpu, vram_gb


def _detectar_cpu_ram() -> tuple[int, float | None]:
    num_cpus = os.cpu_count() or 1
    ram_gb = None
    try:
        import psutil  # type: ignore
        ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 1)
    except Exception:
        pass
    return num_cpus, ram_gb


# Mapa modo -> modelo, por tipo de dispositivo.
_MODELOS_GPU = {"rapido": "small", "equilibrado": "medium", "preciso": "large-v3"}
_MODELOS_CPU = {"rapido": "base", "equilibrado": "small", "preciso": "medium"}
# beam_size por modo (1 = ganancioso, bem mais rápido).
_BEAM = {"rapido": 1, "equilibrado": 2, "preciso": 5}


def detectar_plano(forcar_device: str | None = None,
                   forcar_modelo: str | None = None,
                   modo: str = "rapido") -> PlanoExecucao:
    """Monta o plano de execução otimizado para a máquina e o modo escolhido."""
    modo = modo if modo in MODOS_VALIDOS else "rapido"
    num_gpus, nome_gpu, vram_gb = _detectar_cuda()
    num_cpus, ram_gb = _detectar_cpu_ram()
    tem_cuda = num_gpus > 0
    beam = _BEAM[modo]

    usar_gpu = tem_cuda if forcar_device is None else (forcar_device == "cuda")

    if usar_gpu and tem_cuda:
        compute_type = "float16" if (vram_gb or 0) >= 10 else "int8_float16"
        modelo = forcar_modelo or _MODELOS_GPU[modo]
        descricao = (
            f"GPU detectada ({nome_gpu or 'CUDA'}"
            + (f", {vram_gb} GB VRAM" if vram_gb else "")
            + f") — modo '{modo}', modelo '{modelo}', beam={beam}."
        )
        return PlanoExecucao(
            device="cuda", compute_type=compute_type, modelo=modelo,
            beam_size=beam, cpu_threads=0, modo=modo, descricao=descricao,
            tem_cuda=True, num_gpus=num_gpus, nome_gpu=nome_gpu, vram_gb=vram_gb,
            num_cpus=num_cpus, ram_gb=ram_gb,
        )

    # ---- Caminho CPU (otimizado para velocidade) ----
    modelo = forcar_modelo or _MODELOS_CPU[modo]
    # Em CPU com pouca RAM, evita o 'medium' (estoura memória / fica lentíssimo).
    if (ram_gb or 99) < 8 and modelo == "medium":
        modelo = "small"
    cpu_threads = num_cpus  # usa todos os núcleos
    motivo = "GPU não disponível" if not tem_cuda else "GPU desativada por configuração"
    descricao = (
        f"{motivo} — CPU ({num_cpus} núcleos"
        + (f", {ram_gb} GB RAM" if ram_gb else "")
        + f"), modo '{modo}', modelo '{modelo}', beam={beam}, threads={cpu_threads}."
    )
    return PlanoExecucao(
        device="cpu", compute_type="int8", modelo=modelo, beam_size=beam,
        cpu_threads=cpu_threads, modo=modo, descricao=descricao,
        tem_cuda=tem_cuda, num_gpus=num_gpus, nome_gpu=nome_gpu, vram_gb=vram_gb,
        num_cpus=num_cpus, ram_gb=ram_gb,
    )


if __name__ == "__main__":
    import json
    for m in MODOS_VALIDOS:
        print(f"--- modo={m} ---")
        print(json.dumps(detectar_plano(modo=m).to_dict(), ensure_ascii=False, indent=2))
