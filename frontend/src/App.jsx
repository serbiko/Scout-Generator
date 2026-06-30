import { useEffect, useRef, useState } from "react";
import {
  getSystemInfo, criarJob, abrirStream, obterAnalise, finalizarAnalise,
} from "./api.js";
import Relatorio from "./Relatorio.jsx";
import Galeria from "./Galeria.jsx";
import EditorEscalacao from "./EditorEscalacao.jsx";

const ETAPAS = [
  { id: "info", rotulo: "Vídeo", stages: ["start", "info"] },
  { id: "download", rotulo: "Áudio", stages: ["download"] },
  { id: "transcribe", rotulo: "Transcrição", stages: ["transcribe"] },
  { id: "analyze", rotulo: "Análise IA", stages: ["analyze"] },
];

function indiceDaStage(stage) {
  const i = ETAPAS.findIndex((e) => e.stages.includes(stage));
  if (i !== -1) return i;
  if (stage === "done") return ETAPAS.length;
  return 0;
}

export default function App() {
  const [sistema, setSistema] = useState(null);
  const [aba, setAba] = useState("nova"); // "nova" | "salvas"
  const [url, setUrl] = useState("");
  const [rodando, setRodando] = useState(false);
  const [stage, setStage] = useState(null);
  const [progresso, setProgresso] = useState(0);
  const [mensagem, setMensagem] = useState("");
  const [info, setInfo] = useState(null);
  const [videoId, setVideoId] = useState(null);
  const [plano, setPlano] = useState(null);
  const [relatorio, setRelatorio] = useState(null);
  const [erro, setErro] = useState(null);
  const [escalacaoData, setEscalacaoData] = useState(null); // fase 1 -> editor
  const [editandoEscalacao, setEditandoEscalacao] = useState(false);
  const [visualizandoSalva, setVisualizandoSalva] = useState(false);
  const [recarregarGaleria, setRecarregarGaleria] = useState(0);
  const esRef = useRef(null);

  useEffect(() => {
    getSystemInfo().then(setSistema).catch(() => {});
    return () => esRef.current?.close();
  }, []);

  function resetar() {
    setStage(null);
    setProgresso(0);
    setMensagem("");
    setInfo(null);
    setVideoId(null);
    setPlano(null);
    setRelatorio(null);
    setErro(null);
    setEscalacaoData(null);
    setEditandoEscalacao(false);
    setVisualizandoSalva(false);
  }

  // Handler de eventos compartilhado pelas duas fases.
  function tratarEvento(ev, es) {
    if (ev.stage) setStage(ev.stage);
    if (typeof ev.progress === "number") setProgresso(ev.progress);
    if (ev.message) setMensagem(ev.message);

    const d = ev.data || {};
    if (d.info) setInfo(d.info);
    if (d.video_id) setVideoId(d.video_id);
    if (d.plano) setPlano(d.plano);

    if (ev.stage === "escalacao_pronta") {
      // Fim da fase 1: abre o editor de escalação.
      if (d.plano_hardware) setPlano(d.plano_hardware);
      setEscalacaoData(d.escalacao);
      setEditandoEscalacao(true);
      setRodando(false);
      es.close();
    }
    if (ev.stage === "done") {
      setRelatorio(d.relatorio);
      if (d.plano_hardware) setPlano(d.plano_hardware);
      setRodando(false);
      setEditandoEscalacao(false);
      setRecarregarGaleria((n) => n + 1);
      es.close();
    }
    if (ev.stage === "error") {
      setErro(ev.message || "Erro desconhecido.");
      setRodando(false);
      es.close();
    }
  }

  async function iniciar(e) {
    e.preventDefault();
    if (!url.trim() || rodando) return;
    resetar();
    setRodando(true);
    try {
      // A revisão de escalação é sempre obrigatória (fluxo em duas fases).
      const { job_id } = await criarJob(url.trim(), true);
      const es = abrirStream(job_id, (ev) => tratarEvento(ev, es));
      esRef.current = es;
    } catch (err) {
      setErro(err.message);
      setRodando(false);
    }
  }

  // Fase 2: usuário confirmou a escalação revisada.
  async function confirmarEscalacao(escalacoes, inicioSegundos) {
    if (rodando) return;
    setRodando(true);
    setErro(null);
    try {
      const { job_id } = await finalizarAnalise(videoId, escalacoes, inicioSegundos);
      const es = abrirStream(job_id, (ev) => tratarEvento(ev, es));
      esRef.current = es;
    } catch (err) {
      setErro(err.message);
      setRodando(false);
    }
  }

  async function abrirSalva(vid) {
    resetar();
    setAba("nova");
    try {
      const dados = await obterAnalise(vid);
      setInfo(dados.info);
      setVideoId(dados.video_id);
      setRelatorio(dados.relatorio);
      setVisualizandoSalva(true);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setErro(err.message);
    }
  }

  const idxAtual = indiceDaStage(stage);
  const naFila = stage === "queued";
  const capaSrc =
    info?.capa_local && videoId
      ? `/data/${videoId}/${info.capa_local}`
      : info?.thumbnail_url || null;

  return (
    <div className="page">
      <header className="topo">
        <h1>⚽ Scout Generator</h1>
        <p className="sub">
          Cole o link de um vídeo do YouTube e gere o scout da partida — placar,
          estatísticas, gols e principais lances, com análise por IA.
        </p>
        {sistema && (
          <div className={`badge ${sistema.tem_cuda ? "gpu" : "cpu"}`}>
            {sistema.tem_cuda ? (
              <>
                GPU (CUDA) · modelo <strong>{sistema.modelo}</strong> · modo{" "}
                <strong>{sistema.modo}</strong>
              </>
            ) : (
              <>
                CPU · transcrição preferencial pela{" "}
                <strong>legenda do YouTube</strong> (Whisper como reserva)
              </>
            )}
            <span className="badge-desc">{sistema.descricao}</span>
          </div>
        )}
      </header>

      <nav className="abas">
        <button className={aba === "nova" ? "ativa" : ""} onClick={() => setAba("nova")}>
          Nova análise
        </button>
        <button
          className={aba === "salvas" ? "ativa" : ""}
          onClick={() => setAba("salvas")}
        >
          Análises salvas
        </button>
      </nav>

      {aba === "salvas" && (
        <section>
          <Galeria onAbrir={abrirSalva} recarregar={recarregarGaleria} />
        </section>
      )}

      {aba === "nova" && (
        <>
          <form className="form" onSubmit={iniciar}>
            <input
              type="text"
              placeholder="https://www.youtube.com/watch?v=..."
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              disabled={rodando}
            />
            <button type="submit" disabled={rodando || !url.trim()}>
              {rodando ? "Processando..." : "Analisar"}
            </button>
          </form>

          <p className="nota-escalacao">
            ℹ️ A análise tem uma etapa de revisão da escalação: a IA extrai os
            jogadores e você confirma (ou apenas segue adiante) antes da partida
            ser analisada.
          </p>

          {erro && <div className="erro">⚠️ {erro}</div>}

          {visualizandoSalva && (
            <div className="aviso-salva">📁 Exibindo uma análise salva.</div>
          )}

          {(info || rodando) && !visualizandoSalva && (
            <section className="card-video">
              {capaSrc && <img className="capa" src={capaSrc} alt="Capa do vídeo" />}
              <div className="card-video-info">
                <h2>{info?.titulo || "Carregando informações..."}</h2>
                {info?.autor && <p className="autor">{info.autor}</p>}
                {info?.duracao_segundos && (
                  <p className="dur">Duração: {fmtDur(info.duracao_segundos)}</p>
                )}
              </div>
            </section>
          )}

          {rodando && (
            <section className="progresso-bloco">
              {naFila ? (
                <div className="fila-aviso">
                  ⏳ {mensagem || "Na fila..."}
                  <p>
                    O processamento é feito um de cada vez para não sobrecarregar
                    o computador. Assim que o anterior terminar, este começa.
                  </p>
                </div>
              ) : (
                <>
                  <div className="passos">
                    {ETAPAS.map((etapa, i) => {
                      const estado =
                        i < idxAtual ? "ok" : i === idxAtual ? "ativo" : "espera";
                      return (
                        <div key={etapa.id} className={`passo ${estado}`}>
                          <span className="bolinha">
                            {i < idxAtual ? "✓" : i + 1}
                          </span>
                          <span className="rotulo">{etapa.rotulo}</span>
                        </div>
                      );
                    })}
                  </div>
                  <div className="barra">
                    <div
                      className="barra-fill"
                      style={{ width: `${Math.max(2, progresso)}%` }}
                    />
                  </div>
                  <div className="barra-legenda">
                    <span>{mensagem}</span>
                    <span>{Math.round(progresso)}%</span>
                  </div>
                  {plano && stage !== "done" && (
                    <p className="plano-hw">🖥️ {plano.descricao}</p>
                  )}
                </>
              )}
            </section>
          )}

          {editandoEscalacao && !relatorio && (
            <EditorEscalacao
              escalacao={escalacaoData}
              onConfirmar={confirmarEscalacao}
              ocupado={rodando}
            />
          )}

          {relatorio && <Relatorio relatorio={relatorio} info={info} />}
        </>
      )}

      <footer className="rodape">
        Scout Generator · transcrição com faster-whisper / legenda do YouTube ·
        análise via OpenRouter
      </footer>
    </div>
  );
}

function fmtDur(seg) {
  const m = Math.floor(seg / 60);
  const s = Math.round(seg % 60);
  return `${m}min ${String(s).padStart(2, "0")}s`;
}
