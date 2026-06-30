"""
Pipeline de processamento de uma partida.

Etapas:
  1. Obter informações do vídeo (título + capa) com yt-dlp
  2. Baixar o áudio (mp3)
  3. Detectar capacidade do sistema e transcrever com faster-whisper
  4. Analisar a transcrição com a IA (OpenRouter) e extrair gols/eventos

O progresso de cada etapa é reportado através de um callback `on_event`, o que
permite ao backend repassar tudo ao frontend em tempo real (via SSE).

Organização dos arquivos (evita misturar partidas):
    data/<video_id>/
        info.json          -> título, autor, url, capa
        capa.jpg           -> miniatura do vídeo
        audio.mp3          -> áudio baixado
        transcricao.json   -> segmentos do Whisper
        relatorio.json     -> relatório analítico final
"""
from __future__ import annotations

import json
import re
import shutil
import urllib.request
from pathlib import Path
from typing import Callable

import yt_dlp

from config import (
    DATA_DIR, FORCAR_DEVICE, FORCAR_MODELO, MODO_VELOCIDADE,
    OPENROUTER_API_KEY, OPENROUTER_MODELOS,
)
from system_check import detectar_plano

# Tipo do callback de eventos: recebe um dicionário e o repassa ao cliente.
EventCallback = Callable[[dict], None]


# ==========================================================================
# Prompt da IA analista
# ==========================================================================
def montar_prompt(titulo: str | None, incluir_escalacao: bool) -> str:
    """
    Monta o prompt do sistema injetando o TÍTULO do vídeo (fonte mais confiável
    para os nomes dos times do que a narração transcrita).
    """
    titulo = (titulo or "").strip() or "(título não disponível)"

    bloco_titulo = f"""
TÍTULO OFICIAL DO VÍDEO: "{titulo}"

USO DO TÍTULO (prioridade máxima):
- O título quase sempre tem o formato "TIME A x TIME B - campeonato/data". Extraia dele os nomes EXATOS dos dois times.
- O primeiro time citado no título é o MANDANTE; o segundo é o VISITANTE.
- Use SEMPRE esses nomes oficiais no campo "time" dos gols e nas escalações. NUNCA invente nomes de time a partir da narração: a transcrição é automática e erra nomes próprios. O título é a verdade.
- Se o título não permitir identificar os times, e só nesse caso, use os nomes que o narrador repetir com mais frequência.
"""

    regras_escalacao = ""
    campo_escalacao = ""
    if incluir_escalacao:
        regras_escalacao = """
9. ESCALAÇÃO: liste os jogadores de cada time citados na narração. Atribua cada jogador ao time pelos nomes oficiais do título. Inclua apenas nomes citados de forma clara (autores de gols, defesas, faltas). Se não tiver certeza do time de um jogador, NÃO o inclua. Liste cada jogador uma única vez. Se nenhum jogador for identificável para um time, devolva lista vazia.
"""
        campo_escalacao = """
  "escalacoes": {
    "time_mandante": {"nome": "Nome oficial do time (do título)", "jogadores": ["Nome 1", "Nome 2"]},
    "time_visitante": {"nome": "Nome oficial do time (do título)", "jogadores": ["Nome 1", "Nome 2"]}
  },"""

    return f"""Você é um Analista de Dados Esportivos Sênior. Leia a transcrição automática (formato "[segundos] texto", que CONTÉM ERROS de nomes próprios) e produza um relatório ESTRITAMENTE em JSON.
{bloco_titulo}
REGRAS CRÍTICAS:
1. PRECISÃO ACIMA DE TUDO: só registre um gol quando a narração indicar claramente que a bola entrou (grito prolongado de "gol", "é gol", "balançou a rede", "abriu o placar", "empatou", "virou"). Lances como "quase", "na trave", "pra fora", "defendeu" NÃO são gols.
2. Placar: começa em 0x0 e aumenta +1 para o time que marcou, na ordem cronológica dos gols. O campo "placar_momento" de cada gol deve refletir o placar logo APÓS aquele gol.
3. CONSISTÊNCIA: "resultado_final" DEVE ser igual ao "placar_momento" do último gol. O número de gols de cada time na lista "gols" DEVE bater com o placar final. Confira isso antes de responder.
4. Autor do gol: se o narrador disser o nome de quem marcou, use-o (corrigindo para grafia plausível). Se o nome não estiver claro, use "Não identificado" — não invente. Se ele se corrigir depois, use a correção.
5. O jogo NÃO começa em 00:00. O início cronológico é quando o narrador diz "rolou a bola" ou equivalente. Se não houver menção clara de fim/segundo tempo, deixe o campo como "".
6. PRORROGAÇÃO: alguns jogos têm prorrogação (tempo extra) após o segundo tempo, normalmente com duas etapas. Fique atento a expressões como "prorrogação", "tempo extra", "primeira/segunda prorrogação", "tempo suplementar". Se houver, preencha os campos de prorrogação na cronologia e marque "houve_prorrogacao": true. Gols marcados na prorrogação contam normalmente no placar e devem entrar na lista "gols". Se NÃO houver prorrogação, deixe esses campos como "" e "houve_prorrogacao": false.
7. Ignore conversas sobre sinal de internet, áudio travando, pedidos de inscrição no canal e propaganda.
8. Converta os segundos para o formato MM:SS. Tipos de evento permitidos: 'Defesa', 'Falta', 'Chute Perigoso', 'Bola na Trave', 'Pênalti', 'Cartão Amarelo', 'Cartão Vermelho'. Diferencie 'Bola na Trave' (acertou a trave/travessão) de 'Chute Perigoso'. Inclua só os lances relevantes (no máximo ~25).
9. CADA lance em "eventos_importantes" DEVE conter "tempo", "tipo", "time" e "jogador" (autor; "" se não identificado). NÃO inclua gols em "eventos_importantes" — eles vão só na lista "gols".
10. FALTAS: registre TODAS as faltas claramente mencionadas pelo narrador; não omita faltas identificáveis.
11. UM LANCE = UM REGISTRO: cada jogada gera no máximo UM evento de cada tipo. Uma cobrança de pênalti é um único lance: se a bola bate na trave, registre no máximo UM 'Pênalti' e UMA 'Bola na Trave' — nunca repita o mesmo lance, mesmo que o narrador comente de novo ou narre o replay. Use o tempo do INSTANTE do lance, não o do comentário posterior.
12. RELAÇÃO DEFESA-CHUTE: toda defesa do goleiro de um time corresponde a uma finalização do adversário. Ao registrar 'Defesa', "time" é o do goleiro que defendeu, e some a finalização para o adversário.
13. ESTATÍSTICAS (scout): contabilize, POR TIME, ao longo de toda a partida: gols, finalizações (chutes ao gol, incluindo gols, defesas sofridas pelo adversário e bolas na trave), defesas do goleiro, bolas na trave, faltas, pênaltis, cartões amarelos e vermelhos. O total de gols por time deve bater com a lista "gols" e o placar.{regras_escalacao}
Responda APENAS com o JSON, sem texto antes ou depois, sem comentários, sem markdown.

FORMATO DE SAÍDA:
{{
  "resultado_final": "TIME A 0 x 0 TIME B",{campo_escalacao}
  "cronologia": {{
    "inicio_primeiro_tempo": "MM:SS",
    "fim_primeiro_tempo": "MM:SS",
    "inicio_segundo_tempo": "MM:SS",
    "fim_segundo_tempo": "MM:SS",
    "houve_prorrogacao": false,
    "inicio_primeira_prorrogacao": "MM:SS",
    "fim_primeira_prorrogacao": "MM:SS",
    "inicio_segunda_prorrogacao": "MM:SS",
    "fim_segunda_prorrogacao": "MM:SS"
  }},
  "estatisticas": {{
    "time_mandante": {{"gols": 0, "finalizacoes": 0, "defesas": 0, "bolas_na_trave": 0, "faltas": 0, "penaltis": 0, "cartoes_amarelos": 0, "cartoes_vermelhos": 0}},
    "time_visitante": {{"gols": 0, "finalizacoes": 0, "defesas": 0, "bolas_na_trave": 0, "faltas": 0, "penaltis": 0, "cartoes_amarelos": 0, "cartoes_vermelhos": 0}}
  }},
  "gols": [
    {{"tempo": "MM:SS", "jogador": "Nome", "time": "Nome oficial do time", "placar_momento": "X x X"}}
  ],
  "eventos_importantes": [
    {{"tempo": "MM:SS", "tipo": "Defesa", "time": "Nome oficial do time", "jogador": "Nome", "descricao": "Resumo do lance"}}
  ]
}}"""


def montar_prompt_escalacao(titulo: str | None) -> str:
    """
    Prompt da FASE 1: analisa apenas o início da transmissão para extrair as
    escalações dos dois times e o instante em que a leitura das escalações termina
    (a partir do qual a análise da partida deverá começar na fase 2).
    """
    titulo = (titulo or "").strip() or "(título não disponível)"
    return f"""Você é um Analista de Dados Esportivos. Recebe o INÍCIO da transcrição automática (formato "[segundos] texto", que CONTÉM ERROS de nomes próprios) da narração de uma partida de futsal. Sua única tarefa nesta etapa é identificar as ESCALAÇÕES dos dois times e o momento em que a apresentação das escalações termina.

TÍTULO OFICIAL DO VÍDEO: "{titulo}"
- O título costuma ter o formato "TIME A x TIME B - ...". Extraia dele os nomes EXATOS dos times. O primeiro é o MANDANTE; o segundo, o VISITANTE.

REGRAS:
1. Liste os jogadores citados pelo narrador para cada time durante a apresentação inicial. Use os nomes oficiais do título para cada equipe.
2. A transcrição erra nomes próprios; transcreva o melhor que conseguir — o usuário vai corrigir depois.
3. Identifique o instante (em SEGUNDOS, número) em que a leitura das escalações termina / a bola vai rolar. Use a marcação "[segundos]" mais próxima desse momento. Se não houver escalação clara, devolva 0.
4. Responda APENAS com JSON, sem texto antes ou depois, sem markdown.

FORMATO DE SAÍDA:
{{
  "escalacoes": {{
    "time_mandante": {{"nome": "Nome oficial do time", "jogadores": ["Nome 1", "Nome 2"]}},
    "time_visitante": {{"nome": "Nome oficial do time", "jogadores": ["Nome 1", "Nome 2"]}}
  }},
  "fim_escalacao_segundos": 0
}}"""


def montar_prompt_final(titulo: str | None, escalacoes: dict | None) -> str:
    """
    Prompt da FASE 2: analisa a partida a partir da minutagem informada, RESTRITO
    aos jogadores confirmados pelo usuário. Toda ação só pode ser atribuída a um
    desses jogadores.
    """
    titulo = (titulo or "").strip() or "(título não disponível)"
    escalacoes = escalacoes or {}
    man = escalacoes.get("time_mandante", {}) or {}
    vis = escalacoes.get("time_visitante", {}) or {}
    nome_man = man.get("nome") or "Time Mandante"
    nome_vis = vis.get("nome") or "Time Visitante"
    jog_man = ", ".join(man.get("jogadores", []) or []) or "(não informado)"
    jog_vis = ", ".join(vis.get("jogadores", []) or []) or "(não informado)"

    bloco_escalacao = f"""
ESCALAÇÕES CONFIRMADAS PELO USUÁRIO (fonte da verdade — use exatamente estes nomes):
- {nome_man} (mandante): {jog_man}
- {nome_vis} (visitante): {jog_vis}

REGRA DE RESTRIÇÃO (obrigatória):
- Qualquer ação da partida (gol, defesa, falta, chute, pênalti) só pode ser atribuída a um jogador que esteja nas listas acima, no time correspondente.
- NUNCA atribua uma ação a um nome que não esteja nessas listas. Se o narrador citar um nome que não está na lista, escolha o jogador da lista cuja grafia mais se aproxima; se não houver correspondência plausível, use "Não identificado".
- Use apenas "{nome_man}" e "{nome_vis}" como nomes de time.
"""

    return f"""Você é um Analista de Dados Esportivos Sênior. Leia a transcrição automática (formato "[segundos] texto", que CONTÉM ERROS) de uma partida de futsal e produza um relatório ESTRITAMENTE em JSON. A transcrição fornecida já começa aproximadamente no início do jogo (após as escalações).

TÍTULO OFICIAL DO VÍDEO: "{titulo}"
{bloco_escalacao}
REGRAS CRÍTICAS:
1. PRECISÃO ACIMA DE TUDO: só registre um gol quando a narração indicar claramente que a bola entrou ("gol", "é gol", "balançou a rede", "abriu o placar", "empatou", "virou"). "Quase", "na trave", "pra fora", "defendeu" NÃO são gols.
2. Placar: começa em 0x0 e aumenta +1 para o time que marcou, na ordem cronológica. O "placar_momento" reflete o placar logo APÓS o gol.
3. CONSISTÊNCIA: "resultado_final" DEVE ser igual ao "placar_momento" do último gol, e o número de gols por time deve bater com o placar. Confira antes de responder.
4. Autores de gols e demais ações: SOMENTE jogadores das escalações acima (ver regra de restrição).
5. PRORROGAÇÃO: se houver tempo extra, preencha os campos de prorrogação e marque "houve_prorrogacao": true; senão, deixe "" e false.
6. Ignore conversas sobre sinal de internet, áudio travando, pedidos de inscrição e propaganda.
7. Converta os segundos para MM:SS. Tipos de evento permitidos: 'Defesa', 'Falta', 'Chute Perigoso', 'Bola na Trave', 'Pênalti', 'Cartão Amarelo', 'Cartão Vermelho'. Diferencie 'Bola na Trave' (a bola acerta a trave/travessão) de 'Chute Perigoso' (finalização perigosa que não acertou a trave). No máximo ~25 lances relevantes.
8. CADA lance em "eventos_importantes" DEVE conter "tempo", "tipo", "time" (o time responsável pela ação) e "jogador" (autor; "" se não identificado). NÃO inclua gols em "eventos_importantes" — os gols vão apenas na lista "gols".
9. FALTAS: registre em "eventos_importantes" TODAS as faltas claramente mencionadas pelo narrador, mesmo que pareçam comuns. Não omita faltas identificáveis.
10. UM LANCE = UM REGISTRO: cada jogada gera no máximo UM evento de cada tipo. Uma cobrança de pênalti é um único lance: se a bola bate na trave na cobrança, registre no máximo UM 'Pênalti' e UMA 'Bola na Trave' para aquela jogada — nunca repita. Se o narrador comentar o mesmo lance várias vezes, narrar o replay ou repetir a informação, conte UMA vez só. Use o tempo (MM:SS) do INSTANTE do lance (a finalização/cobrança em si), não o momento em que o narrador comenta depois.
11. RELAÇÃO DEFESA-CHUTE: toda defesa do goleiro de um time corresponde a uma finalização do time ADVERSÁRIO (quem chutou). Ao registrar uma 'Defesa', o "time" é o do GOLEIRO que defendeu, e a finalização correspondente deve ser contabilizada para o adversário nas estatísticas.
12. ESTATÍSTICAS (scout): contabilize, POR TIME, ao longo de toda a partida: gols, finalizações (chutes em direção ao gol, incluindo gols, defesas sofridas pelo adversário e bolas na trave), defesas do goleiro, bolas na trave, faltas cometidas, pênaltis, cartões amarelos e cartões vermelhos. Os números devem ser coerentes (gols por time batem com a lista "gols" e com o placar).
Responda APENAS com o JSON, sem texto antes ou depois, sem markdown.

FORMATO DE SAÍDA:
{{
  "resultado_final": "{nome_man} 0 x 0 {nome_vis}",
  "cronologia": {{
    "inicio_primeiro_tempo": "MM:SS",
    "fim_primeiro_tempo": "MM:SS",
    "inicio_segundo_tempo": "MM:SS",
    "fim_segundo_tempo": "MM:SS",
    "houve_prorrogacao": false,
    "inicio_primeira_prorrogacao": "MM:SS",
    "fim_primeira_prorrogacao": "MM:SS",
    "inicio_segunda_prorrogacao": "MM:SS",
    "fim_segunda_prorrogacao": "MM:SS"
  }},
  "estatisticas": {{
    "time_mandante": {{"gols": 0, "finalizacoes": 0, "defesas": 0, "bolas_na_trave": 0, "faltas": 0, "penaltis": 0, "cartoes_amarelos": 0, "cartoes_vermelhos": 0}},
    "time_visitante": {{"gols": 0, "finalizacoes": 0, "defesas": 0, "bolas_na_trave": 0, "faltas": 0, "penaltis": 0, "cartoes_amarelos": 0, "cartoes_vermelhos": 0}}
  }},
  "gols": [
    {{"tempo": "MM:SS", "jogador": "Nome", "time": "Nome oficial do time", "placar_momento": "X x X"}}
  ],
  "eventos_importantes": [
    {{"tempo": "MM:SS", "tipo": "Defesa", "time": "Nome oficial do time", "jogador": "Nome", "descricao": "Resumo do lance"}}
  ]
}}"""


# ==========================================================================
# Utilitários
# ==========================================================================
def _emitir(cb: EventCallback | None, stage: str, progress: float | None = None,
            message: str = "", data: dict | None = None) -> None:
    """Envia um evento de progresso padronizado."""
    if cb is None:
        return
    cb({
        "stage": stage,
        "progress": progress,
        "message": message,
        "data": data or {},
    })


def extrair_video_id(url: str) -> str:
    """Extrai o ID do vídeo do YouTube; usado para nomear a pasta da partida."""
    padroes = [
        r"(?:v=|/shorts/|/embed/|youtu\.be/)([A-Za-z0-9_-]{11})",
    ]
    for p in padroes:
        m = re.search(p, url)
        if m:
            return m.group(1)
    # fallback: sanitiza a url inteira
    return re.sub(r"[^A-Za-z0-9_-]", "_", url)[-40:] or "video"


def extrair_json(texto: str):
    """Extrai o objeto JSON de uma resposta da IA que pode vir com markdown."""
    texto = texto.strip()
    if "```" in texto:
        partes = texto.split("```")
        texto = max(partes, key=len).lstrip()
        if texto.lower().startswith("json"):
            texto = texto[4:]
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio != -1 and fim != -1:
        texto = texto[inicio:fim + 1]
    return json.loads(texto)


# ==========================================================================
# Etapas individuais
# ==========================================================================
def obter_info(url: str, pasta: Path, cb: EventCallback | None) -> dict:
    """Etapa 1 e 2 (parte da capa): baixa metadados e a miniatura."""
    _emitir(cb, "info", 5, "Buscando informações do vídeo...")
    opcoes = {"quiet": True, "skip_download": True, "noplaylist": True}
    with yt_dlp.YoutubeDL(opcoes) as ydl:
        info = ydl.extract_info(url, download=False)

    titulo = info.get("title", "Vídeo sem título")
    autor = info.get("uploader", "")
    duracao = info.get("duration")
    thumb_url = info.get("thumbnail")

    # Baixa a capa para servir localmente.
    capa_rel = None
    if thumb_url:
        try:
            capa_path = pasta / "capa.jpg"
            req = urllib.request.Request(thumb_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp, open(capa_path, "wb") as f:
                shutil.copyfileobj(resp, f)
            capa_rel = "capa.jpg"
        except Exception:
            capa_rel = None  # se falhar, o frontend usa a thumb_url remota

    info_resumida = {
        "titulo": titulo,
        "autor": autor,
        "duracao_segundos": duracao,
        "url": url,
        "thumbnail_url": thumb_url,
        "capa_local": capa_rel,
    }
    with open(pasta / "info.json", "w", encoding="utf-8") as f:
        json.dump(info_resumida, f, ensure_ascii=False, indent=2)

    _emitir(cb, "info", 12, f"Vídeo: {titulo}", {"info": info_resumida})
    return info_resumida


def baixar_audio(url: str, pasta: Path, cb: EventCallback | None) -> Path:
    """Etapa 3: baixa o áudio em mp3 (pula se já existir)."""
    audio_path = pasta / "audio.mp3"
    if audio_path.exists():
        _emitir(cb, "download", 30, "Áudio já baixado — reaproveitando.")
        return audio_path

    _emitir(cb, "download", 15, "Baixando o áudio da partida...")

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            baixado = d.get("downloaded_bytes", 0)
            if total:
                pct = baixado / total * 100
                # mapeia 0-100% do download para a faixa 15-30% do progresso geral
                geral = 15 + pct * 0.15
                _emitir(cb, "download", round(geral, 1),
                        f"Baixando áudio... {pct:4.1f}%")
        elif d.get("status") == "finished":
            _emitir(cb, "download", 30, "Áudio baixado. Convertendo para mp3...")

    opcoes = {
        "format": "bestaudio/best",
        "outtmpl": str(pasta / "audio.%(ext)s"),
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            # 96 kbps é suficiente para fala; o Whisper reamostra p/ 16 kHz mono.
            "preferredquality": "96",
        }],
        "quiet": True,
        "noplaylist": True,
        "progress_hooks": [hook],
    }
    with yt_dlp.YoutubeDL(opcoes) as ydl:
        ydl.download([url])

    if not audio_path.exists():
        # yt-dlp pode ter salvo com outra extensão antes da conversão
        candidatos = list(pasta.glob("audio.*"))
        mp3 = [c for c in candidatos if c.suffix == ".mp3"]
        if mp3:
            audio_path = mp3[0]
    return audio_path


def baixar_transcricao_youtube(url: str, pasta: Path,
                               cb: EventCallback | None = None) -> list | None:
    """
    Tenta obter a legenda do YouTube (manual ou automática, em português) no
    formato json3 e convertê-la para os mesmos segmentos do Whisper.
    Retorna a lista de segmentos ou None se não houver legenda utilizável.
    """
    try:
        opcoes = {"quiet": True, "skip_download": True, "noplaylist": True}
        with yt_dlp.YoutubeDL(opcoes) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception:
        return None

    subs = info.get("subtitles") or {}
    autos = info.get("automatic_captions") or {}
    # Preferência: legenda manual em pt; depois legenda automática em pt.
    listas = []
    for fonte in (subs, autos):
        for lang in ("pt", "pt-BR", "pt-PT", "pt-orig"):
            if lang in fonte:
                listas.append(fonte[lang])

    url_legenda = None
    for lista in listas:
        for item in lista:
            if item.get("ext") == "json3":
                url_legenda = item.get("url")
                break
        if url_legenda:
            break
    if not url_legenda:
        return None

    try:
        req = urllib.request.Request(url_legenda, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    dados = []
    ultimo_texto = None
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        texto = "".join(s.get("utf8", "") for s in segs).strip()
        if not texto:
            continue
        if texto == ultimo_texto:  # evita as repetições do modo "rolante"
            continue
        ini = round(ev.get("tStartMs", 0) / 1000, 1)
        dur = ev.get("dDurationMs", 0) or 0
        dados.append({
            "inicio_segundos": ini,
            "fim_segundos": round((ev.get("tStartMs", 0) + dur) / 1000, 1),
            "texto": texto,
        })
        ultimo_texto = texto

    return dados or None


def obter_transcricao(url: str, pasta: Path, cb: EventCallback | None) -> tuple[list, dict]:
    """
    Etapa 4: obtém a transcrição segundo a capacidade do sistema.

    Ordem de preferência:
      1. Com GPU CUDA -> Whisper large-v3 (melhor e rápido com aceleração).
      2. Sem CUDA      -> legenda do YouTube (costuma ser melhor que o Whisper
                          em CPU nesta máquina).
      3. Sem CUDA e sem legenda -> Whisper na CPU (fallback).
    """
    plano = detectar_plano(FORCAR_DEVICE, FORCAR_MODELO, MODO_VELOCIDADE)

    # Caminho preferencial em CPU: legenda do YouTube.
    if plano.device == "cpu":
        _emitir(cb, "transcribe", 32,
                "Sem GPU CUDA — tentando usar a legenda do YouTube...",
                {"plano": plano.to_dict()})
        dados = baixar_transcricao_youtube(url, pasta, cb)
        if dados:
            with open(pasta / "transcricao.json", "w", encoding="utf-8") as f:
                json.dump(dados, f, ensure_ascii=False, indent=2)
            plano_d = plano.to_dict()
            plano_d["fonte_transcricao"] = "youtube"
            plano_d["descricao"] = (
                "Sem GPU CUDA — usando a legenda do YouTube "
                f"({len(dados)} segmentos)."
            )
            _emitir(cb, "transcribe", 80,
                    f"Legenda do YouTube obtida: {len(dados)} segmentos.",
                    {"plano": plano_d})
            return dados, plano_d
        _emitir(cb, "transcribe", 34,
                "Legenda do YouTube indisponível — transcrevendo localmente na CPU...")

    # Caminho Whisper (sempre na GPU; na CPU apenas como fallback).
    audio_path = baixar_audio(url, pasta, cb)
    dados, plano_d = transcrever_whisper(audio_path, pasta, cb, plano)
    plano_d["fonte_transcricao"] = "whisper"
    return dados, plano_d


def transcrever_whisper(audio_path: Path, pasta: Path, cb: EventCallback | None,
                        plano) -> tuple[list, dict]:
    """Transcreve o áudio com o faster-whisper conforme o plano de hardware."""
    from faster_whisper import WhisperModel

    _emitir(cb, "transcribe", 35, plano.descricao, {"plano": plano.to_dict()})

    _emitir(cb, "transcribe", 36,
            f"Carregando modelo '{plano.modelo}' ({plano.device})...")
    # cpu_threads acelera a CPU usando todos os núcleos; ignorado na GPU.
    modelo = WhisperModel(
        plano.modelo,
        device=plano.device,
        compute_type=plano.compute_type,
        cpu_threads=plano.cpu_threads or 0,
    )

    _emitir(cb, "transcribe", 36, "Transcrevendo o áudio...")
    # Parâmetros focados em VELOCIDADE:
    #  - beam_size=1 (ganancioso) no modo rápido
    #  - condition_on_previous_text=False: mais rápido e evita loops de repetição
    #  - vad_filter pula silêncios (ótimo em partidas com pausas)
    segmentos, info = modelo.transcribe(
        str(audio_path),
        language="pt",
        beam_size=plano.beam_size,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        condition_on_previous_text=False,
    )
    duracao_total = info.duration or 0

    dados = []
    for seg in segmentos:
        dados.append({
            "inicio_segundos": round(seg.start, 1),
            "fim_segundos": round(seg.end, 1),
            "texto": seg.text.strip(),
        })
        if duracao_total:
            pct = min(100, seg.end / duracao_total * 100)
            # mapeia a transcrição para a faixa 36-80% do progresso geral
            geral = 36 + pct * 0.44
            _emitir(cb, "transcribe", round(geral, 1),
                    f"Transcrevendo... {pct:4.1f}% ({seg.end:.0f}s/{duracao_total:.0f}s)")

    with open(pasta / "transcricao.json", "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)

    _emitir(cb, "transcribe", 80,
            f"Transcrição concluída: {len(dados)} segmentos.",
            {"plano": plano.to_dict()})
    return dados, plano.to_dict()


def analisar(transcricao: list, pasta: Path, cb: EventCallback | None,
             incluir_escalacao: bool = False, titulo: str | None = None) -> dict:
    """Etapa 5: envia a transcrição para a IA e extrai o relatório."""
    from openai import OpenAI

    if not OPENROUTER_API_KEY:
        raise RuntimeError(
            "OPENROUTER_API_KEY não configurada. Defina-a em backend/.env"
        )

    prompt = montar_prompt(titulo, incluir_escalacao)

    _emitir(cb, "analyze", 82, "Preparando transcrição para análise da IA...")
    texto = "".join(
        f"[{s['inicio_segundos']}s] {s['texto']} " for s in transcricao
    )
    # Reforça o título também na mensagem do usuário.
    cabecalho = f'Título do vídeo: "{titulo}"\n\n' if titulo else ""

    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=OPENROUTER_API_KEY)

    relatorio = None
    ultimo_erro = None
    for i, modelo in enumerate(OPENROUTER_MODELOS):
        try:
            _emitir(cb, "analyze", 85,
                    f"Analisando com IA ({modelo})...")
            resp = client.chat.completions.create(
                model=modelo,
                temperature=0.1,
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": f"{cabecalho}Transcrição:\n{texto}"},
                ],
            )
            bruto = resp.choices[0].message.content
            if not bruto:
                raise ValueError("o modelo retornou resposta vazia")
            relatorio = extrair_json(bruto)
            break
        except Exception as e:
            ultimo_erro = e
            _emitir(cb, "analyze", 85, f"Modelo {modelo} falhou, tentando próximo...")

    if relatorio is None:
        raise RuntimeError(f"Nenhum modelo da IA funcionou. Último erro: {ultimo_erro}")

    with open(pasta / "relatorio.json", "w", encoding="utf-8") as f:
        json.dump(relatorio, f, ensure_ascii=False, indent=2)

    _emitir(cb, "analyze", 98, "Relatório gerado com sucesso.")
    return relatorio


def _chamar_ia(prompt_sistema: str, conteudo_usuario: str, cb, base_pct: int):
    """Chama a IA (com fallback entre modelos) e devolve o JSON extraído."""
    from openai import OpenAI

    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY não configurada. Defina-a em backend/.env")

    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=OPENROUTER_API_KEY)
    resultado = None
    ultimo_erro = None
    for modelo in OPENROUTER_MODELOS:
        try:
            _emitir(cb, "analyze", base_pct, f"Analisando com IA ({modelo})...")
            resp = client.chat.completions.create(
                model=modelo,
                temperature=0.1,
                messages=[
                    {"role": "system", "content": prompt_sistema},
                    {"role": "user", "content": conteudo_usuario},
                ],
            )
            bruto = resp.choices[0].message.content
            if not bruto:
                raise ValueError("o modelo retornou resposta vazia")
            resultado = extrair_json(bruto)
            break
        except Exception as e:
            ultimo_erro = e
            _emitir(cb, "analyze", base_pct, f"Modelo {modelo} falhou, tentando próximo...")
    if resultado is None:
        raise RuntimeError(
            "Nenhum dos modelos de IA configurados respondeu (podem estar fora do ar "
            "ou no limite de uso gratuito). Tente novamente em alguns minutos ou "
            "ajuste a lista OPENROUTER_MODELOS em backend/.env. "
            f"Último erro: {ultimo_erro}"
        )
    return resultado


def analisar_escalacao(transcricao: list, pasta: Path, cb, titulo: str | None) -> dict:
    """FASE 1: extrai escalações + instante de fim da escalação (usa só o início)."""
    _emitir(cb, "analyze", 82, "Procurando as escalações no início do jogo...")
    # A escalação é lida no começo: enviamos só os primeiros ~10 minutos.
    inicio = [s for s in transcricao if s["inicio_segundos"] <= 600][:200]
    if not inicio:
        inicio = transcricao[:200]
    texto = "".join(f"[{s['inicio_segundos']}s] {s['texto']} " for s in inicio)
    cabecalho = f'Título do vídeo: "{titulo}"\n\n' if titulo else ""

    esc = _chamar_ia(montar_prompt_escalacao(titulo),
                     f"{cabecalho}Início da transcrição:\n{texto}", cb, 85)

    # normaliza/garante estrutura
    esc.setdefault("escalacoes", {})
    esc["escalacoes"].setdefault("time_mandante", {"nome": "", "jogadores": []})
    esc["escalacoes"].setdefault("time_visitante", {"nome": "", "jogadores": []})
    try:
        esc["fim_escalacao_segundos"] = float(esc.get("fim_escalacao_segundos") or 0)
    except (TypeError, ValueError):
        esc["fim_escalacao_segundos"] = 0.0

    with open(pasta / "escalacao.json", "w", encoding="utf-8") as f:
        json.dump(esc, f, ensure_ascii=False, indent=2)
    _emitir(cb, "escalacao", 95, "Escalações identificadas. Aguardando revisão.")
    return esc


def analisar_final(transcricao: list, pasta: Path, cb, titulo: str | None,
                   escalacoes: dict, inicio_segundos: float) -> dict:
    """FASE 2: análise da partida a partir da minutagem, restrita às escalações."""
    _emitir(cb, "analyze", 82, "Preparando a análise da partida...")
    # Começa a análise a partir do fim da escalação informado.
    trecho = [s for s in transcricao if s["inicio_segundos"] >= (inicio_segundos or 0)]
    if not trecho:
        trecho = transcricao
    texto = "".join(f"[{s['inicio_segundos']}s] {s['texto']} " for s in trecho)
    cabecalho = f'Título do vídeo: "{titulo}"\n\n' if titulo else ""

    relatorio = _chamar_ia(montar_prompt_final(titulo, escalacoes),
                           f"{cabecalho}Transcrição (a partir do início do jogo):\n{texto}",
                           cb, 85)

    # As escalações confirmadas pelo usuário são a fonte da verdade no relatório.
    relatorio["escalacoes"] = escalacoes

    with open(pasta / "relatorio.json", "w", encoding="utf-8") as f:
        json.dump(relatorio, f, ensure_ascii=False, indent=2)
    _emitir(cb, "analyze", 98, "Relatório gerado com sucesso.")
    return relatorio


# ==========================================================================
# Orquestração completa
# ==========================================================================
def processar(url: str, cb: EventCallback | None = None,
              incluir_escalacao: bool = False) -> dict:
    """
    Executa o pipeline inteiro para uma URL do YouTube.
    Retorna um dicionário com info do vídeo, plano de hardware e relatório.
    """
    video_id = extrair_video_id(url)
    pasta = DATA_DIR / video_id
    pasta.mkdir(parents=True, exist_ok=True)

    _emitir(cb, "start", 0, "Iniciando processamento...", {"video_id": video_id})

    info = obter_info(url, pasta, cb)
    transcricao, plano = obter_transcricao(url, pasta, cb)
    relatorio = analisar(transcricao, pasta, cb, incluir_escalacao,
                         titulo=info.get("titulo"))

    # Registra metadados úteis para a galeria de análises salvas.
    import datetime
    info["video_id"] = video_id
    info["incluiu_escalacao"] = incluir_escalacao
    info["analisado_em"] = datetime.datetime.now().isoformat(timespec="seconds")
    with open(pasta / "info.json", "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)

    resultado = {
        "video_id": video_id,
        "info": info,
        "plano_hardware": plano,
        "relatorio": relatorio,
    }
    _emitir(cb, "done", 100, "Concluído!", resultado)
    return resultado


def processar_escalacao(url: str, cb: EventCallback | None = None) -> dict:
    """
    FASE 1: baixa, transcreve e extrai APENAS as escalações + o fim da escalação.
    Não gera o relatório final — isso fica para a fase 2, após a revisão do usuário.
    """
    video_id = extrair_video_id(url)
    pasta = DATA_DIR / video_id
    pasta.mkdir(parents=True, exist_ok=True)

    _emitir(cb, "start", 0, "Iniciando processamento...", {"video_id": video_id})

    info = obter_info(url, pasta, cb)
    transcricao, plano = obter_transcricao(url, pasta, cb)
    escalacao = analisar_escalacao(transcricao, pasta, cb, titulo=info.get("titulo"))

    info["video_id"] = video_id
    with open(pasta / "info.json", "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)

    resultado = {
        "video_id": video_id,
        "info": info,
        "plano_hardware": plano,
        "escalacao": escalacao,
    }
    # Evento que sinaliza ao frontend para abrir o editor de escalação.
    _emitir(cb, "escalacao_pronta", 100, "Escalações prontas para revisão.", resultado)
    return resultado


def processar_final(video_id: str, escalacoes: dict, inicio_segundos: float,
                    cb: EventCallback | None = None) -> dict:
    """
    FASE 2: usa a transcrição já salva para gerar o relatório final, restrito às
    escalações confirmadas pelo usuário e começando na minutagem informada.
    """
    pasta = DATA_DIR / video_id
    transcricao_path = pasta / "transcricao.json"
    if not transcricao_path.exists():
        raise RuntimeError("Transcrição não encontrada. Refaça a análise.")

    _emitir(cb, "analyze", 80, "Retomando análise da partida...", {"video_id": video_id})
    with open(transcricao_path, "r", encoding="utf-8") as f:
        transcricao = json.load(f)

    info = {}
    if (pasta / "info.json").exists():
        with open(pasta / "info.json", "r", encoding="utf-8") as f:
            info = json.load(f)

    relatorio = analisar_final(transcricao, pasta, cb, info.get("titulo"),
                               escalacoes, inicio_segundos)

    import datetime
    info["video_id"] = video_id
    info["incluiu_escalacao"] = True
    info["analisado_em"] = datetime.datetime.now().isoformat(timespec="seconds")
    with open(pasta / "info.json", "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)

    resultado = {"video_id": video_id, "info": info, "relatorio": relatorio}
    _emitir(cb, "done", 100, "Concluído!", resultado)
    return resultado
