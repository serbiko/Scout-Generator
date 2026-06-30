# ⚽ Scout Generator

Aplicação web que gera automaticamente o **scout** (relatório estatístico) de uma
partida de futsal a partir de um link do YouTube. O sistema baixa o vídeo, obtém a
transcrição da narração, analisa o áudio com IA e apresenta placar, escalações,
estatísticas comparativas, gols e principais lances — com a possibilidade de pular
direto para cada lance no YouTube e de exportar tudo em CSV.

## Principais recursos

- **Transcrição adaptativa:** usa a GPU (Whisper `large-v3` com CUDA) quando disponível;
  sem GPU, prefere a legenda do YouTube e, se ela ainda não existir (a plataforma pode
  levar ~24 h para gerá-la), transcreve localmente na CPU com o Whisper.
- **Análise por IA** (via OpenRouter) que extrai placar, cronologia, gols e lances.
- **Revisão das escalações:** a IA extrai os jogadores no início do jogo; o usuário
  confirma/corrige antes da análise, que passa a atribuir lances apenas a esses jogadores.
- **Estatísticas de scout por time:** gols, finalizações, defesas, bolas na trave,
  faltas, pênaltis e cartões, em um painel comparativo.
- **Lances clicáveis:** cada lance (e cada gol) abre o vídeo no YouTube no momento exato
  (com 10 s de margem), além de filtros por time e por tipo de ação.
- **Galeria de análises salvas** e **exportação CSV** em formato aberto.
- **Fila de processamento** com um único trabalhador, evitando sobrecarga ao processar
  várias partidas ao mesmo tempo.

## Estrutura

```
tcc/
├── backend/                # API FastAPI + pipeline de processamento
│   ├── main.py             # rotas da API, progresso (SSE) e fila de jobs
│   ├── pipeline.py         # transcrição → análise (escalação + partida) e prompts
│   ├── system_check.py     # detecção de GPU/CPU e modos de desempenho
│   ├── config.py           # leitura do .env
│   ├── requirements.txt
│   ├── .env.example        # modelo de configuração (copie para .env)
│   └── data/               # gerado: uma pasta por vídeo
├── frontend/               # interface React (Vite)
│   └── src/
│       ├── App.jsx             # fluxo principal e progresso
│       ├── EditorEscalacao.jsx # revisão das escalações (entre as duas fases)
│       ├── Relatorio.jsx       # painel de estatísticas, lances e exportação CSV
│       ├── Galeria.jsx         # análises salvas
│       └── styles.css
├── iniciar.bat             # atalho que sobe backend + frontend (Windows)
└── README.md
```

Cada vídeo processado gera `backend/data/<id_do_video>/` com `info.json`, `capa.jpg`,
`audio.mp3` (quando o Whisper é usado), `transcricao.json`, `escalacao.json` e
`relatorio.json`. Como o nome usa o ID único do YouTube, partidas diferentes nunca se
misturam e reprocessar o mesmo vídeo reaproveita o que já foi baixado/transcrito.

## Pré-requisitos

- Python 3.10+ e Node.js 18+
- **ffmpeg** no PATH (`winget install Gyan.FFmpeg` no Windows) — usado pelo yt-dlp
- **Deno** no PATH (`winget install DenoLand.Deno`) — runtime JS exigido por versões
  recentes do yt-dlp para o YouTube
- (Opcional) GPU NVIDIA com CUDA 12 e cuDNN 9 para acelerar a transcrição
- Uma chave da OpenRouter (https://openrouter.ai/keys)

## Como rodar

### Opção rápida (Windows)

Dê dois cliques em `iniciar.bat`. Ele sobe o backend e o frontend em janelas
separadas e abre o navegador. (Configure o `.env` antes — ver abaixo.)

### Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows  (source .venv/bin/activate no Linux/Mac)
python -m pip install -r requirements.txt

copy .env.example .env           # cp no Linux/Mac
# edite o .env e preencha OPENROUTER_API_KEY

python -m uvicorn main:app --reload --port 8000
```

### Frontend (em outro terminal)

```bash
cd frontend
npm install
npm run dev
```

Abra `http://localhost:5173`, cole o link do YouTube e clique em **Analisar**.

## Configuração (backend/.env)

| Variável             | Função                                                                 |
|----------------------|------------------------------------------------------------------------|
| `OPENROUTER_API_KEY` | Chave da OpenRouter (obrigatória).                                     |
| `OPENROUTER_MODELOS` | Modelos da IA, separados por vírgula; se um falhar, tenta o próximo.   |
| `FORCAR_DEVICE`      | `cuda` ou `cpu` para forçar; vazio = automático.                      |
| `FORCAR_MODELO`      | Força o modelo Whisper (ex.: `medium`); vazio = automático.           |
| `MODO_VELOCIDADE`    | `rapido` (padrão), `equilibrado` ou `preciso`.                        |

> **Modelos:** o catálogo gratuito do OpenRouter muda com frequência. Se aparecer um erro
> indicando que um modelo está indisponível/fora do ar, ajuste `OPENROUTER_MODELOS`
> (veja a lista atual em https://openrouter.ai/models). O roteador `openrouter/free`
> escolhe automaticamente um modelo gratuito ativo e serve como reserva.

## Observações

- A chave da API fica no `.env`, que é ignorado pelo controle de versão.
- O processamento é feito uma partida por vez (fila); abrir uma segunda análise apenas
  a enfileira.
- A qualidade depende da clareza da narração; em CPU sem legenda do YouTube, a
  transcrição é mais lenta e pode conter pequenos erros em nomes de atletas.
