// Exibição final do relatório da partida gerado pela IA.
import { useState } from "react";

const ICONES_EVENTO = {
  Gol: "⚽",
  Defesa: "🧤",
  Falta: "🚩",
  "Chute Perigoso": "🎯",
  "Bola na Trave": "🥅",
  Pênalti: "⚠️",
  "Cartão Amarelo": "🟨",
  "Cartão Vermelho": "🟥",
};

// Rótulos das estatísticas e agrupamento estilo "scout".
const STAT_LABELS = {
  gols: "Gols",
  finalizacoes: "Finalizações",
  bolas_na_trave: "Bolas na trave",
  penaltis: "Pênaltis",
  defesas: "Defesas",
  faltas: "Faltas",
  cartoes_amarelos: "Cartões amarelos",
  cartoes_vermelhos: "Cartões vermelhos",
};
const GRUPO_ATAQUE = ["gols", "finalizacoes", "bolas_na_trave", "penaltis"];
const GRUPO_DEFESA = ["defesas", "faltas", "cartoes_amarelos", "cartoes_vermelhos"];

export default function Relatorio({ relatorio, info }) {
  if (!relatorio) return null;
  const gols = relatorio.gols || [];
  const eventos = relatorio.eventos_importantes || [];
  const crono = relatorio.cronologia || {};
  // Usa as estatísticas do modelo; se faltarem (análises antigas), tenta derivar.
  const estatisticas = relatorio.estatisticas || derivarEstatisticas(relatorio);
  const nomes = nomesDosTimes(relatorio);

  return (
    <section className="relatorio">
      <div className="placar-hero">
        <span className="placar-label">Resultado final</span>
        <span className="placar-valor">
          {relatorio.resultado_final || "—"}
        </span>
        {info?.titulo && <span className="placar-titulo">{info.titulo}</span>}
      </div>

      <div className="rel-toolbar">
        <button
          className="btn-export"
          onClick={() => baixarCSV(relatorio, nomes, estatisticas, info)}
        >
          ⬇️ Exportar CSV
        </button>
      </div>

      {relatorio.escalacoes && <Escalacoes esc={relatorio.escalacoes} />}

      {estatisticas && (
        <Estatisticas stats={estatisticas} escalacoes={relatorio.escalacoes} />
      )}

      <div className="grid-rel">
        <div className="bloco">
          <h3>⚽ Gols ({gols.length})</h3>
          {gols.length === 0 ? (
            <p className="vazio">Nenhum gol identificado.</p>
          ) : (
            <ul className="timeline">
              {gols.map((g, i) => (
                <li key={i}>
                  <span className="tempo">{g.tempo}</span>
                  <div className="timeline-corpo">
                    <strong>{g.jogador || "Jogador"}</strong>
                    {g.time && <span className="time-tag">{g.time}</span>}
                    {g.placar_momento && (
                      <span className="placar-momento">{g.placar_momento}</span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="bloco">
          <h3>🕒 Cronologia</h3>
          <table className="crono-tabela">
            <tbody>
              <LinhaCrono rotulo="Início 1º tempo" valor={crono.inicio_primeiro_tempo} />
              <LinhaCrono rotulo="Fim 1º tempo" valor={crono.fim_primeiro_tempo} />
              <LinhaCrono rotulo="Início 2º tempo" valor={crono.inicio_segundo_tempo} />
              <LinhaCrono rotulo="Fim 2º tempo" valor={crono.fim_segundo_tempo} />
              {crono.houve_prorrogacao && (
                <>
                  <LinhaCrono rotulo="Início 1ª prorrog." valor={crono.inicio_primeira_prorrogacao} />
                  <LinhaCrono rotulo="Fim 1ª prorrog." valor={crono.fim_primeira_prorrogacao} />
                  <LinhaCrono rotulo="Início 2ª prorrog." valor={crono.inicio_segunda_prorrogacao} />
                  <LinhaCrono rotulo="Fim 2ª prorrog." valor={crono.fim_segunda_prorrogacao} />
                </>
              )}
            </tbody>
          </table>
          {crono.houve_prorrogacao && (
            <p className="badge-prorrogacao">⏱️ Partida com prorrogação</p>
          )}
        </div>
      </div>

      <LancesImportantes eventos={eventos} gols={gols} nomes={nomes} info={info} />
    </section>
  );
}

function pctEfetividade(gols, finalizacoes) {
  const g = Number(gols || 0);
  const f = Number(finalizacoes || 0);
  return f > 0 ? Math.round((g / f) * 100) : 0;
}

// ---------- exportação CSV (formato "cru" e neutro) ----------
const CRONO_LABELS = {
  inicio_primeiro_tempo: "Início 1º tempo",
  fim_primeiro_tempo: "Fim 1º tempo",
  inicio_segundo_tempo: "Início 2º tempo",
  fim_segundo_tempo: "Fim 2º tempo",
  inicio_primeira_prorrogacao: "Início 1ª prorrogação",
  fim_primeira_prorrogacao: "Fim 1ª prorrogação",
  inicio_segunda_prorrogacao: "Início 2ª prorrogação",
  fim_segunda_prorrogacao: "Fim 2ª prorrogação",
};
const ORDEM_STATS = [
  "gols", "finalizacoes", "defesas", "bolas_na_trave",
  "faltas", "penaltis", "cartoes_amarelos", "cartoes_vermelhos",
];

function montarCSV(relatorio, nomes, estatisticas, info) {
  const linhas = [
    ["Seção", "Tempo", "Tipo", "Time", "Jogador", "Valor", "Descrição"],
  ];
  if (info?.titulo) linhas.push(["Partida", "", "", "", "", info.titulo, ""]);
  linhas.push(["Resultado", "", "", "", "", relatorio.resultado_final || "", ""]);

  const cr = relatorio.cronologia || {};
  Object.entries(CRONO_LABELS).forEach(([k, label]) => {
    if (cr[k]) linhas.push(["Cronologia", "", label, "", "", cr[k], ""]);
  });

  if (estatisticas) {
    const [nm, nv] = nomes || ["Mandante", "Visitante"];
    [
      [nm, estatisticas.time_mandante || {}],
      [nv, estatisticas.time_visitante || {}],
    ].forEach(([nome, st]) => {
      ORDEM_STATS.forEach((k) => {
        linhas.push(["Estatística", "", STAT_LABELS[k] || k, nome, "",
          String(st[k] ?? 0), ""]);
      });
    });
  }

  (relatorio.gols || []).forEach((g) => {
    linhas.push(["Gol", g.tempo || "", "Gol", g.time || "", g.jogador || "",
      g.placar_momento || "", ""]);
  });
  (relatorio.eventos_importantes || []).forEach((e) => {
    linhas.push(["Lance", e.tempo || "", e.tipo || "", e.time || "",
      e.jogador || "", "", e.descricao || ""]);
  });

  const esc = (v) => {
    const s = String(v ?? "");
    return /[;"\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  };
  return "﻿" + linhas.map((l) => l.map(esc).join(";")).join("\r\n");
}

function baixarCSV(relatorio, nomes, estatisticas, info) {
  const csv = montarCSV(relatorio, nomes, estatisticas, info);
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  const base =
    (info?.titulo || "scout")
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/[^a-zA-Z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 60) || "scout";
  a.href = url;
  a.download = `scout_${base}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function idYoutube(info) {
  if (info?.video_id) return info.video_id;
  const m = (info?.url || "").match(
    /(?:v=|\/shorts\/|\/embed\/|youtu\.be\/)([A-Za-z0-9_-]{11})/
  );
  return m ? m[1] : null;
}
function mmssParaSeg(t) {
  const m = String(t || "").match(/^(\d+):(\d{1,2})$/);
  return m ? parseInt(m[1], 10) * 60 + parseInt(m[2], 10) : null;
}
// Link do YouTube no momento do lance, recuado 10s (margem de erro).
function linkYoutube(info, tempo) {
  const id = idYoutube(info);
  const s = mmssParaSeg(tempo);
  if (!id || s == null) return null;
  return `https://www.youtube.com/watch?v=${id}&t=${Math.max(0, s - 10)}s`;
}

function LancesImportantes({ eventos, gols, nomes, info }) {
  const [nm, nv] = nomes || [null, null];
  const km = nm ? chaveTime(nm) : "";
  const kv = nv ? chaveTime(nv) : "";

  // Inclui os gols na lista de lances (clicáveis, com link do YouTube).
  const golsComoEventos = (gols || []).map((g) => ({
    tempo: g.tempo,
    tipo: "Gol",
    time: g.time,
    jogador: g.jogador,
    descricao:
      "Gol" +
      (g.jogador ? " de " + g.jogador : "") +
      (g.placar_momento ? " (" + g.placar_momento + ")" : ""),
  }));
  const todos = [...golsComoEventos, ...(eventos || [])].sort((a, b) => {
    const sa = mmssParaSeg(a.tempo);
    const sb = mmssParaSeg(b.tempo);
    return (sa == null ? 1e9 : sa) - (sb == null ? 1e9 : sb);
  });

  // Time de um lance: usa o campo "time"; senão, deduz pela descrição.
  const timeDoEvento = (e) => {
    if (e.time) return e.time;
    const d = normalizar(e.descricao);
    const im = km && d.includes(km) ? d.indexOf(km) : Infinity;
    const iv = kv && d.includes(kv) ? d.indexOf(kv) : Infinity;
    if (im === Infinity && iv === Infinity) return null;
    return im <= iv ? nm : nv;
  };

  const tiposPresentes = [...new Set(todos.map((e) => e.tipo))];
  const [filtroTime, setFiltroTime] = useState("todos");
  const [tiposAtivos, setTiposAtivos] = useState(() => new Set(tiposPresentes));

  const toggleTipo = (t) =>
    setTiposAtivos((prev) => {
      const s = new Set(prev);
      if (s.has(t)) s.delete(t);
      else s.add(t);
      return s;
    });

  const filtrados = todos.filter((e) => {
    if (!tiposAtivos.has(e.tipo)) return false;
    if (filtroTime !== "todos" && timeDoEvento(e) !== filtroTime) return false;
    return true;
  });

  const chipsTime = ["todos", nm, nv].filter(Boolean);

  return (
    <div className="bloco">
      <h3>📋 Lances importantes ({filtrados.length})</h3>

      {eventos.length > 0 && (
        <div className="filtros">
          <div className="filtro-grupo">
            <span className="filtro-label">Time</span>
            <div className="chips">
              {chipsTime.map((t) => (
                <button
                  key={t}
                  className={`chip ${filtroTime === t ? "on" : ""}`}
                  onClick={() => setFiltroTime(t)}
                >
                  {t === "todos" ? "Todos" : t}
                </button>
              ))}
            </div>
          </div>
          <div className="filtro-grupo">
            <span className="filtro-label">Tipo</span>
            <div className="chips">
              {tiposPresentes.map((t) => (
                <button
                  key={t}
                  className={`chip ${tiposAtivos.has(t) ? "on" : ""}`}
                  onClick={() => toggleTipo(t)}
                >
                  {ICONES_EVENTO[t] || "•"} {t}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {filtrados.length === 0 ? (
        <p className="vazio">Nenhum lance para os filtros selecionados.</p>
      ) : (
        <div className="eventos-lista">
          {filtrados.map((ev, i) => {
            const link = linkYoutube(info, ev.tempo);
            return (
              <div key={i} className="evento-card">
                <span className="evento-tempo">{ev.tempo}</span>
                <span className="evento-tipo">
                  {ICONES_EVENTO[ev.tipo] || "•"} {ev.tipo}
                </span>
                <span className="evento-desc">
                  {ev.time && <span className="evento-time">{ev.time}</span>}
                  {ev.descricao}
                </span>
                {link && (
                  <a
                    className="evento-yt"
                    href={link}
                    target="_blank"
                    rel="noopener noreferrer"
                    title="Abrir no YouTube 10s antes do lance"
                  >
                    ▶ YouTube
                  </a>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Estatisticas({ stats, escalacoes }) {
  const man = stats.time_mandante || {};
  const vis = stats.time_visitante || {};
  const nomeMan =
    (escalacoes && escalacoes.time_mandante && escalacoes.time_mandante.nome) ||
    "Mandante";
  const nomeVis =
    (escalacoes && escalacoes.time_visitante && escalacoes.time_visitante.nome) ||
    "Visitante";

  // "Domínio" aproximado pela parcela de finalizações de cada time.
  const finMan = Number(man.finalizacoes || 0);
  const finVis = Number(vis.finalizacoes || 0);
  const totalFin = finMan + finVis;
  const fracMan = totalFin > 0 ? finMan / totalFin : 0.5;
  const pctMan = Math.round(fracMan * 100);

  return (
    <div className="bloco estatisticas">
      <h3>📊 Estatísticas da partida</h3>

      <div className="stats-topo">
        <div className="stats-time-box">
          <span className="stats-time stats-azul">{nomeMan}</span>
          <span className="stats-pct stats-azul">{pctMan}%</span>
        </div>
        <Donut frac={fracMan} legenda="finalizações" />
        <div className="stats-time-box">
          <span className="stats-time stats-verde">{nomeVis}</span>
          <span className="stats-pct stats-verde">{100 - pctMan}%</span>
        </div>
      </div>

      <div className="stats-colunas">
        <div className="stats-coluna">
          <h4 className="stats-grupo">⚔️ Ataque</h4>
          {GRUPO_ATAQUE.map((k) => (
            <StatLinha key={k} label={STAT_LABELS[k]} a={man[k]} b={vis[k]} />
          ))}
          <StatLinha
            label="Efetividade"
            a={pctEfetividade(man.gols, man.finalizacoes)}
            b={pctEfetividade(vis.gols, vis.finalizacoes)}
            sufixo="%"
          />
        </div>
        <div className="stats-coluna">
          <h4 className="stats-grupo">🛡️ Defesa / Disciplina</h4>
          {GRUPO_DEFESA.map((k) => (
            <StatLinha key={k} label={STAT_LABELS[k]} a={man[k]} b={vis[k]} />
          ))}
        </div>
      </div>
    </div>
  );
}

function StatLinha({ label, a, b, sufixo = "" }) {
  const va = Number(a || 0);
  const vb = Number(b || 0);
  const total = va + vb;
  const pa = total > 0 ? (va / total) * 100 : 50;
  return (
    <div className="stat-linha">
      <span className={`stat-num ${va >= vb ? "destaque" : ""}`}>
        {va}
        {sufixo}
      </span>
      <div className="stat-centro">
        <span className="stat-rotulo">{label}</span>
        <div className="stat-barra">
          <div className="stat-barra-esq" style={{ width: `${pa}%` }} />
          <div className="stat-barra-dir" style={{ width: `${100 - pa}%` }} />
        </div>
      </div>
      <span className={`stat-num ${vb >= va ? "destaque" : ""}`}>
        {vb}
        {sufixo}
      </span>
    </div>
  );
}

function Donut({ frac, legenda }) {
  const dash = Math.max(0, Math.min(100, frac * 100));
  return (
    <div className="donut-wrap">
      <svg viewBox="0 0 36 36" className="donut">
        <circle className="donut-bg" cx="18" cy="18" r="15.915" />
        <circle
          className="donut-seg"
          cx="18"
          cy="18"
          r="15.915"
          strokeDasharray={`${dash} ${100 - dash}`}
          strokeDashoffset="25"
        />
      </svg>
      <span className="donut-cap">{legenda}</span>
    </div>
  );
}

function Escalacoes({ esc }) {
  const a = esc.time_mandante || {};
  const b = esc.time_visitante || {};
  const time = (t) => (
    <div className="time-escalacao">
      <h4>{t.nome || "Time"}</h4>
      {(t.jogadores || []).length === 0 ? (
        <p className="vazio">Não identificado.</p>
      ) : (
        <ul>
          {(t.jogadores || []).map((j, i) => (
            <li key={i}>{j}</li>
          ))}
        </ul>
      )}
    </div>
  );
  return (
    <div className="bloco">
      <h3>👥 Escalações</h3>
      <div className="escalacoes">
        {time(a)}
        {time(b)}
      </div>
    </div>
  );
}

function LinhaCrono({ rotulo, valor }) {
  return (
    <tr>
      <td>{rotulo}</td>
      <td className="crono-valor">{valor || "—"}</td>
    </tr>
  );
}

const RE_ACENTOS = new RegExp("[\\u0300-\\u036f]", "g");
function normalizar(s) {
  return (s || "")
    .normalize("NFD")
    .replace(RE_ACENTOS, "")
    .toLowerCase();
}

// "Chave" para casar um time dentro de um texto (1ª palavra significativa).
function chaveTime(nome) {
  const palavras = normalizar(nome).split(/\s+/).filter(Boolean);
  const sig = palavras.find((p) => p.replace(/[^a-z0-9]/g, "").length >= 3);
  return (sig || palavras[0] || "").replace(/[^a-z0-9]/g, "");
}

// Descobre os nomes dos dois times: escalações -> resultado_final -> gols.
function nomesDosTimes(rel) {
  const esc = rel.escalacoes;
  if (esc?.time_mandante?.nome && esc?.time_visitante?.nome) {
    return [esc.time_mandante.nome, esc.time_visitante.nome];
  }
  const m = (rel.resultado_final || "").match(/^(.+?)\s+\d+\s*[xX]\s*\d+\s+(.+)$/);
  if (m) return [m[1].trim(), m[2].trim()];
  const vistos = [];
  (rel.gols || []).forEach((g) => {
    if (g.time && !vistos.includes(g.time)) vistos.push(g.time);
  });
  if (vistos.length >= 2) return [vistos[0], vistos[1]];
  if (vistos.length === 1) return [vistos[0], "Adversário"];
  return null;
}

// Quando o relatório não traz "estatisticas", deriva dos gols + lances,
// identificando o time pelo campo "time" ou, na falta dele, pela descrição.
function derivarEstatisticas(rel) {
  const nomes = nomesDosTimes(rel);
  if (!nomes) return null;
  const [nm, nv] = nomes;
  const km = chaveTime(nm);
  const kv = chaveTime(nv);
  const base = () => ({
    gols: 0, finalizacoes: 0, defesas: 0, bolas_na_trave: 0, faltas: 0,
    penaltis: 0, cartoes_amarelos: 0, cartoes_vermelhos: 0,
  });
  const m = base();
  const v = base();
  const caixa = { [nm]: m, [nv]: v };

  // Decide o time de um lance: usa e.time se houver; senão acha na descrição.
  const timeDoLance = (ev) => {
    if (ev.time && caixa[ev.time]) return [ev.time];
    const d = normalizar(ev.descricao);
    const pos = [];
    if (km && d.includes(km)) pos.push([nm, d.indexOf(km)]);
    if (kv && d.includes(kv)) pos.push([nv, d.indexOf(kv)]);
    pos.sort((a, b) => a[1] - b[1]);
    return pos.map((p) => p[0]); // ordem de aparição (1º = autor do lance)
  };

  (rel.gols || []).forEach((g) => {
    const t = caixa[g.time] ? g.time : (timeDoLance(g)[0] || null);
    if (t && caixa[t]) {
      caixa[t].gols += 1;
      caixa[t].finalizacoes += 1;
    }
  });

  const mapa = {
    Falta: "faltas",
    Pênalti: "penaltis",
    "Cartão Amarelo": "cartoes_amarelos",
    "Cartão Vermelho": "cartoes_vermelhos",
    "Chute Perigoso": "finalizacoes",
  };
  (rel.eventos_importantes || []).forEach((e) => {
    const ordem = timeDoLance(e);
    if (ordem.length === 0) return;
    const ator = ordem[0];
    if (e.tipo === "Defesa") {
      // Defesa: o goleiro (1º citado) defende; conta defesa pra ele e
      // finalização para o adversário (quem chutou).
      caixa[ator].defesas += 1;
      const outro = ator === nm ? nv : nm;
      caixa[outro].finalizacoes += 1;
    } else if (e.tipo === "Bola na Trave") {
      // Bola na trave conta como finalização e como bola na trave.
      caixa[ator].bolas_na_trave += 1;
      caixa[ator].finalizacoes += 1;
    } else if (mapa[e.tipo]) {
      caixa[ator][mapa[e.tipo]] += 1;
    }
  });

  const total =
    Object.values(m).reduce((a, b) => a + b, 0) +
    Object.values(v).reduce((a, b) => a + b, 0);
  if (total === 0) return null;
  return { time_mandante: m, time_visitante: v };
}
