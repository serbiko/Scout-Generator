import { useState } from "react";

// Editor da escalação entre a fase 1 (extração) e a fase 2 (análise da partida).
// Permite corrigir nomes dos times, adicionar/remover/editar jogadores e ajustar
// o instante em que a escalação termina (a partir do qual a partida será analisada).
export default function EditorEscalacao({ escalacao, onConfirmar, ocupado }) {
  const esc = escalacao?.escalacoes || {};
  const [man, setMan] = useState(normaliza(esc.time_mandante));
  const [vis, setVis] = useState(normaliza(esc.time_visitante));
  const [fim, setFim] = useState(
    segParaMMSS(escalacao?.fim_escalacao_segundos || 0)
  );

  // Nenhuma escalação foi encontrada na narração desta partida.
  const naoEncontrada =
    (man.jogadores.length === 0) && (vis.jogadores.length === 0);

  function confirmar() {
    const inicio = mmssParaSeg(fim);
    onConfirmar(
      {
        time_mandante: { nome: man.nome.trim(), jogadores: limpa(man.jogadores) },
        time_visitante: { nome: vis.nome.trim(), jogadores: limpa(vis.jogadores) },
      },
      inicio
    );
  }

  return (
    <section className="editor-escalacao">
      <h2>👥 Revise as escalações</h2>
      {naoEncontrada ? (
        <p className="editor-aviso">
          ⚠️ Não foi encontrada escalação para esta partida (o narrador pode não
          tê-la anunciado). Você pode preencher os jogadores manualmente abaixo ou
          apenas seguir adiante — nesse caso, a análise não ficará restrita a uma
          lista de jogadores.
        </p>
      ) : (
        <p className="editor-ajuda">
          A IA leu o início do jogo e montou as escalações abaixo. Corrija nomes
          errados, adicione quem faltou e remova quem não joga. Na próxima etapa, a
          análise só atribuirá lances a estes jogadores.
        </p>
      )}

      <div className="editor-times">
        <TimeEditor titulo="Mandante" time={man} setTime={setMan} />
        <TimeEditor titulo="Visitante" time={vis} setTime={setVis} />
      </div>

      <div className="editor-fim">
        <label>
          Fim da escalação (a análise começa a partir daqui):{" "}
          <input
            type="text"
            value={fim}
            onChange={(e) => setFim(e.target.value)}
            placeholder="MM:SS"
            className="input-mmss"
          />
        </label>
        <span className="editor-ajuda-inline">
          Formato MM:SS. Ajuste se a IA errou o momento do início do jogo.
        </span>
      </div>

      <button className="btn-confirmar" onClick={confirmar} disabled={ocupado}>
        {ocupado ? "Analisando partida..." : "Confirmar e analisar a partida"}
      </button>
    </section>
  );
}

function TimeEditor({ titulo, time, setTime }) {
  function setNome(nome) {
    setTime({ ...time, nome });
  }
  function setJogador(i, valor) {
    const j = [...time.jogadores];
    j[i] = valor;
    setTime({ ...time, jogadores: j });
  }
  function remover(i) {
    setTime({ ...time, jogadores: time.jogadores.filter((_, idx) => idx !== i) });
  }
  function adicionar() {
    setTime({ ...time, jogadores: [...time.jogadores, ""] });
  }

  return (
    <div className="editor-time">
      <span className="editor-rotulo">{titulo}</span>
      <input
        className="input-time"
        value={time.nome}
        onChange={(e) => setNome(e.target.value)}
        placeholder="Nome do time"
      />
      <ul className="editor-jogadores">
        {time.jogadores.map((j, i) => (
          <li key={i}>
            <input
              value={j}
              onChange={(e) => setJogador(i, e.target.value)}
              placeholder={`Jogador ${i + 1}`}
            />
            <button className="btn-remover" onClick={() => remover(i)} title="Remover">
              ✕
            </button>
          </li>
        ))}
      </ul>
      <button className="btn-add" onClick={adicionar}>
        + Adicionar jogador
      </button>
    </div>
  );
}

// ---------- helpers ----------
function normaliza(t) {
  return {
    nome: (t && t.nome) || "",
    jogadores: (t && Array.isArray(t.jogadores) ? t.jogadores : []).slice(),
  };
}
function limpa(arr) {
  return arr.map((s) => s.trim()).filter(Boolean);
}
function segParaMMSS(seg) {
  seg = Math.max(0, Math.round(Number(seg) || 0));
  const m = Math.floor(seg / 60);
  const s = seg % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}
function mmssParaSeg(mmss) {
  const m = String(mmss).match(/^(\d+):(\d{1,2})$/);
  if (m) return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
  const n = Number(mmss);
  return Number.isFinite(n) ? n : 0;
}
