// Camada de comunicação com o backend FastAPI.

export async function getSystemInfo() {
  const r = await fetch("/api/system");
  if (!r.ok) throw new Error("Falha ao consultar o sistema.");
  return r.json();
}

export async function criarJob(url, incluirEscalacao = false) {
  const r = await fetch("/api/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, incluir_escalacao: incluirEscalacao }),
  });
  if (!r.ok) {
    const erro = await r.json().catch(() => ({}));
    throw new Error(erro.detail || "Falha ao criar o job.");
  }
  return r.json(); // { job_id, posicao }
}

export async function finalizarAnalise(videoId, escalacoes, inicioSegundos) {
  const r = await fetch("/api/finalizar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      video_id: videoId,
      escalacoes,
      inicio_segundos: inicioSegundos,
    }),
  });
  if (!r.ok) {
    const erro = await r.json().catch(() => ({}));
    throw new Error(erro.detail || "Falha ao finalizar a análise.");
  }
  return r.json(); // { job_id }
}

export async function listarAnalises() {
  const r = await fetch("/api/analises");
  if (!r.ok) throw new Error("Falha ao listar análises salvas.");
  return r.json();
}

export async function obterAnalise(videoId) {
  const r = await fetch(`/api/analises/${videoId}`);
  if (!r.ok) throw new Error("Análise não encontrada.");
  return r.json();
}

// Abre o stream SSE de progresso. onEvent recebe cada evento do pipeline.
export function abrirStream(jobId, onEvent) {
  const es = new EventSource(`/api/jobs/${jobId}/stream`);
  es.onmessage = (e) => {
    try {
      onEvent(JSON.parse(e.data));
    } catch {
      /* ignora keep-alives */
    }
  };
  return es; // chame es.close() ao terminar
}
