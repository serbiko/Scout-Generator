"""Configuração central do backend (lê variáveis de ambiente / .env)."""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    # Carrega o .env que estiver na pasta backend/
    load_dotenv(Path(__file__).resolve().parent / ".env")
except Exception:
    # python-dotenv é opcional; sem ele apenas usamos variáveis já no ambiente.
    pass

# Chave da OpenRouter — NUNCA deixe hardcoded. Defina no arquivo backend/.env
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()

# Modelos da IA analista, em ordem de preferência (cai para o próximo se falhar).
OPENROUTER_MODELOS = [
    m.strip() for m in os.getenv(
        "OPENROUTER_MODELOS",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
    ).split(",") if m.strip()
]

# Sobrescritas opcionais da detecção automática de hardware.
#   FORCAR_DEVICE = "cuda" | "cpu" | ""   ("" = automático)
#   FORCAR_MODELO = "large-v3" | "small" | ...  ("" = automático)
FORCAR_DEVICE = (os.getenv("FORCAR_DEVICE", "").strip() or None)
FORCAR_MODELO = (os.getenv("FORCAR_MODELO", "").strip() or None)

# Modo de performance da transcrição: rapido | equilibrado | preciso
MODO_VELOCIDADE = (os.getenv("MODO_VELOCIDADE", "rapido").strip().lower() or "rapido")

# Pasta onde ficam os dados gerados (um subdiretório por vídeo).
DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
