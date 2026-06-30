import { useEffect, useState } from "react";
import { listarAnalises } from "./api.js";

// Lista as análises já salvas no computador. Ao clicar, chama onAbrir(video_id).
export default function Galeria({ onAbrir, recarregar }) {
  const [itens, setItens] = useState(null);
  const [erro, setErro] = useState(null);

  useEffect(() => {
    listarAnalises().then(setItens).catch((e) => setErro(e.message));
  }, [recarregar]);

  if (erro) return <p className="vazio">Não foi possível carregar as análises.</p>;
  if (itens === null) return <p className="vazio">Carregando análises salvas...</p>;
  if (itens.length === 0)
    return <p className="vazio">Nenhuma análise salva ainda. Faça a primeira acima!</p>;

  return (
    <div className="galeria">
      {itens.map((a) => (
        <button key={a.video_id} className="galeria-card" onClick={() => onAbrir(a.video_id)}>
          {a.capa && <img src={a.capa} alt="" className="galeria-capa" />}
          <div className="galeria-corpo">
            <span className="galeria-titulo">{a.titulo}</span>
            <div className="galeria-meta">
              {a.resultado_final && (
                <span className="galeria-placar">{a.resultado_final}</span>
              )}
              {a.incluiu_escalacao && <span className="galeria-tag">escalação</span>}
            </div>
            {a.analisado_em && (
              <span className="galeria-data">{fmtData(a.analisado_em)}</span>
            )}
          </div>
        </button>
      ))}
    </div>
  );
}

function fmtData(iso) {
  try {
    const d = new Date(iso);
    return d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
  } catch {
    return "";
  }
}
