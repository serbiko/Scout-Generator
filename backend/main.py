"""
API FastAPI do analisador de partidas.

Fluxo:
  POST /api/jobs              -> cria um job (URL do YouTube + opções)
  GET  /api/jobs/{id}/stream  -> SSE com o progresso em tempo real
  GET  /api/jobs/{id}         -> estado/resultado atual (polling alternativo)
  GET  /api/system            -> capacidade detectada do sistema
  GET  /api/analises          -> lista as análises já salvas no computador
  GET  /api/analises/{id}     -> uma análise salva (info + relatório)
  GET  /data/...              -> arquivos gerados (capas, etc.)

CONCORRÊNCIA: o processamento é pesado (especialmente em CPU). Rodar duas
transcrições ao mesmo tempo travava a máquina. Por isso os jobs entram numa
FILA e um ÚNICO worker os processa em sequência — abrir uma segunda aba apenas
enfileira o novo pedido, sem competir por CPU/RAM.
"""
from __future__ import annotations

import json
import queue
import threading
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import DATA_DIR, FORCAR_DEVICE, FORCAR_MODELO, MODO_VELOCIDADE
from pipeline import processar, processar_escalacao, processar_final
from system_check import detectar_plano

app = FastAPI(title="Scout Generator")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/data", StaticFiles(directory=str(DATA_DIR)), name="data")


# --------------------------------------------------------------------------
# Jobs + fila com worker único
# --------------------------------------------------------------------------
class Job:
    def __init__(self, fase: str = "completo", url: str = "", params: dict | None = None):
        self.id = uuid.uuid4().hex[:12]
        self.fase = fase                  # completo | escalacao | final
        self.url = url
        self.params = params or {}
        self.status = "queued"            # queued | running | aguardando_edicao | done | error
        self.eventos: list[dict] = []
        self.fila: queue.Queue = queue.Queue()
        self.resultado: dict | None = None
        self.erro: str | None = None

    def push(self, evento: dict):
        self.eventos.append(evento)
        self.fila.put(evento)


JOBS: dict[str, Job] = {}
FILA_TRABALHO: "queue.Queue[str]" = queue.Queue()   # ids aguardando processamento
FILA_ORDEM: list[str] = []                            # ordem de espera (para posição)
_LOCK = threading.Lock()


def _posicao_na_fila(job_id: str) -> int:
    """Quantos jobs estão à frente deste (0 = será o próximo / já rodando)."""
    with _LOCK:
        try:
            return FILA_ORDEM.index(job_id)
        except ValueError:
            return 0


def _worker():
    """Processa um job de cada vez, na ordem de chegada."""
    while True:
        job_id = FILA_TRABALHO.get()
        job = JOBS.get(job_id)
        if job is None:
            continue
        with _LOCK:
            if job_id in FILA_ORDEM:
                FILA_ORDEM.remove(job_id)
        job.status = "running"
        try:
            if job.fase == "escalacao":
                resultado = processar_escalacao(job.url, cb=job.push)
                job.resultado = resultado
                job.status = "aguardando_edicao"
            elif job.fase == "final":
                resultado = processar_final(
                    job.params["video_id"], job.params["escalacoes"],
                    job.params.get("inicio_segundos", 0), cb=job.push)
                job.resultado = resultado
                job.status = "done"
            else:
                resultado = processar(job.url, cb=job.push)
                job.resultado = resultado
                job.status = "done"
        except Exception as e:
            job.erro = str(e)
            job.status = "error"
            job.push({"stage": "error", "progress": None,
                      "message": str(e), "data": {}})
        finally:
            job.fila.put(None)  # sentinela: encerra o stream


# inicia o worker único em background
threading.Thread(target=_worker, daemon=True).start()


# --------------------------------------------------------------------------
# Modelos de entrada
# --------------------------------------------------------------------------
class NovoJob(BaseModel):
    url: str
    incluir_escalacao: bool = False


class FinalizarJob(BaseModel):
    video_id: str
    escalacoes: dict
    inicio_segundos: float = 0


# --------------------------------------------------------------------------
# Rotas de processamento
# --------------------------------------------------------------------------
@app.get("/api/system")
def info_sistema() -> dict[str, Any]:
    return detectar_plano(FORCAR_DEVICE, FORCAR_MODELO, MODO_VELOCIDADE).to_dict()


@app.post("/api/jobs")
def criar_job(payload: NovoJob) -> dict[str, Any]:
    url = (payload.url or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL vazia.")
    if "youtu" not in url:
        raise HTTPException(status_code=400, detail="Informe uma URL do YouTube válida.")

    fase = "escalacao" if payload.incluir_escalacao else "completo"
    job = Job(fase=fase, url=url)
    JOBS[job.id] = job
    _enfileirar(job)
    return {"job_id": job.id, "posicao": _posicao_na_fila(job.id), "fase": fase}


@app.post("/api/finalizar")
def finalizar(payload: FinalizarJob) -> dict[str, Any]:
    """FASE 2: roda a análise final com as escalações revisadas pelo usuário."""
    if not (DATA_DIR / payload.video_id / "transcricao.json").exists():
        raise HTTPException(status_code=404,
                            detail="Transcrição não encontrada para este vídeo.")
    job = Job(fase="final", params={
        "video_id": payload.video_id,
        "escalacoes": payload.escalacoes,
        "inicio_segundos": payload.inicio_segundos,
    })
    JOBS[job.id] = job
    _enfileirar(job)
    return {"job_id": job.id, "posicao": _posicao_na_fila(job.id)}


def _enfileirar(job: "Job") -> None:
    with _LOCK:
        FILA_ORDEM.append(job.id)
    posicao = _posicao_na_fila(job.id)
    job.push({
        "stage": "queued",
        "progress": 0,
        "message": ("Na fila..." if posicao > 0 else "Aguardando início..."),
        "data": {"posicao": posicao},
    })
    FILA_TRABALHO.put(job.id)


@app.get("/api/jobs/{job_id}")
def estado_job(job_id: str) -> dict[str, Any]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado.")
    return {
        "id": job.id,
        "status": job.status,
        "posicao": _posicao_na_fila(job.id),
        "eventos": job.eventos,
        "resultado": job.resultado,
        "erro": job.erro,
    }


@app.get("/api/jobs/{job_id}/stream")
def stream_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado.")

    def gerar():
        for ev in list(job.eventos):
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        while True:
            try:
                ev = job.fila.get(timeout=15)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if ev is None:
                break
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }
    return StreamingResponse(gerar(), media_type="text/event-stream", headers=headers)


# --------------------------------------------------------------------------
# Rotas de análises salvas
# --------------------------------------------------------------------------
def _ler_json(caminho: Path):
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


@app.get("/api/analises")
def listar_analises() -> list[dict[str, Any]]:
    """Lista todas as partidas já analisadas e salvas em backend/data/."""
    itens = []
    for pasta in DATA_DIR.iterdir():
        if not pasta.is_dir():
            continue
        relatorio = _ler_json(pasta / "relatorio.json")
        if relatorio is None:
            continue  # só conta como análise se houver relatório
        info = _ler_json(pasta / "info.json") or {}
        capa = None
        if (pasta / "capa.jpg").exists():
            capa = f"/data/{pasta.name}/capa.jpg"
        elif info.get("thumbnail_url"):
            capa = info["thumbnail_url"]
        itens.append({
            "video_id": pasta.name,
            "titulo": info.get("titulo", pasta.name),
            "autor": info.get("autor", ""),
            "resultado_final": relatorio.get("resultado_final", ""),
            "incluiu_escalacao": info.get("incluiu_escalacao",
                                          "escalacoes" in relatorio),
            "analisado_em": info.get("analisado_em"),
            "capa": capa,
        })
    # mais recentes primeiro (quando houver data)
    itens.sort(key=lambda x: x.get("analisado_em") or "", reverse=True)
    return itens


@app.get("/api/analises/{video_id}")
def obter_analise(video_id: str) -> dict[str, Any]:
    pasta = DATA_DIR / video_id
    relatorio = _ler_json(pasta / "relatorio.json")
    if relatorio is None:
        raise HTTPException(status_code=404, detail="Análise não encontrada.")
    info = _ler_json(pasta / "info.json") or {}
    info["video_id"] = video_id
    return {"video_id": video_id, "info": info, "relatorio": relatorio}


@app.get("/")
def raiz():
    return {"servico": "Scout Generator", "ok": True}
