const INTERVALO_MS  = 5000;
const MAX_HISTORIAL = 4;
const historial = [];

// ─── Umbrales para clasificación numérica ───────────────────────────────────
const UMBRALES = {
  ping_warn:    300, ping_danger:  800,
  dns_warn:     200, dns_danger:   1000,
  loss_warn:    5,   loss_danger:  15
};

function clasificarTexto(texto) {
  if (!texto) return "ok";
  const t = texto.toLowerCase();
  const regexCritico = /\b(crítico|critico|caída|caida|fallo|fallos|ataque|ataques|flooding|saturación|saturacion|escaneo|exfiltración|exfiltracion|port scan|ddos)\b/;
  if (regexCritico.test(t)) return "danger";
  const regexPositivo = /\b(red estable|red en buen estado|estado normal|estado óptimo|estado optimo|sin problemas|sin incidencias|sin anomalías|sin anomalias|no hay problema|no hay anomalía|no hay anomalia|conexión estable|conexion estable|ping bajo|latencia baja)\b/;
  if (regexPositivo.test(t)) return "ok";
  const regexAviso = /\b(latencia elevada|latencia alta|ping elevado|ping alto|jitter alto|jitter elevado|conexión inestable|conexion inestable|congestión|congestion|pérdida de paquetes|perdida de paquetes|dns lento|resolución lenta|resolucion lenta|anomalía detectada|anomalia detectada|tráfico inusual|trafico inusual)\b/;
  if (regexAviso.test(t)) return "warn";
  return "ok";
}

function clasificarNumeros(data) {
  const pings = [data.ping_google_ms, data.ping_cloudflare_ms, data.ping_gateway_ms]
    .filter(v => v !== null && v !== undefined && v > 0);
  const pingMax = pings.length > 0 ? Math.max(...pings) : 0;
  const dnsValues = [data.dns_cloudflare_ms, data.dns_google_ms]
    .filter(v => v !== null && v !== undefined && v > 0);
  const dnsMax = dnsValues.length > 0 ? Math.max(...dnsValues) : 0;
  const loss = data.packet_loss_google ?? 0;
  if (pingMax > UMBRALES.ping_danger || dnsMax > UMBRALES.dns_danger || loss > UMBRALES.loss_danger) return "danger";
  if (pingMax > UMBRALES.ping_warn || dnsMax > UMBRALES.dns_warn || loss > UMBRALES.loss_warn) return "warn";
  return "ok";
}

function peorNivel(n1, n2) {
  const orden = { ok: 0, warn: 1, danger: 2 };
  return orden[n1] >= orden[n2] ? n1 : n2;
}

function actualizarEstado(nivel) {
  const badge = document.getElementById("status-badge");
  const dot   = document.getElementById("status-dot");
  badge.className = "status-badge";
  dot.className   = "status-dot";
  if (nivel === "danger") {
    badge.textContent = "CRITICO";
    badge.classList.add("danger"); dot.classList.add("danger");
  } else if (nivel === "warn") {
    badge.textContent = "AVISO";
    badge.classList.add("warn"); dot.classList.add("warn");
  } else {
    badge.textContent = "OPTIMO";
  }
}

function actualizarHistorial(texto, timestamp) {
  historial.unshift({ texto, hora: timestamp });
  if (historial.length > MAX_HISTORIAL) historial.pop();
  document.getElementById("ai-history").innerHTML = historial.map(h =>
    '<div class="history-item"><span class="hi-text">' + h.texto + '</span><span class="hi-time">' + h.hora + '</span></div>'
  ).join("");
}

function setPill(id, valor, sufijo) {
  const el = document.getElementById(id);
  if (!el) return;
  if (valor !== null && valor !== undefined) {
    el.textContent = valor + sufijo;
  } else {
    el.textContent = "-- " + sufijo.trim();
  }
}

async function updateAI() {
  try {
    const response = await fetch("ai_status.txt?nocache=" + new Date().getTime());
    const text = await response.text();
    let data;
    try { data = JSON.parse(text); }
    catch (e) { document.getElementById("ai-response").textContent = text.trim(); return; }

    document.getElementById("ai-response").textContent = data.diagnostico || "Sin diagnostico";

    const pingGoogle  = data.ping_google_ms     ?? data.ping_ms;
    const pingGateway = data.ping_gateway_ms    ?? null;
    const dns         = data.dns_cloudflare_ms  ?? data.dns_ms;
    const loss        = data.packet_loss_google ?? null;
    const memoriaTot  = data.memoria_total      ?? null;
    const memoriaUsada= data.memoria_usada      ?? 0;

    setPill("metric-ping-google",  pingGoogle,  " ms");
    setPill("metric-ping-gateway", pingGateway, " ms");
    setPill("metric-dns",          (dns > 0 ? dns : null), " ms");
    setPill("metric-loss",         loss,        " %");

    const memoriaEl = document.getElementById("metric-memoria");
    if (memoriaEl) {
      if (memoriaTot !== null && memoriaTot !== undefined) {
        let txt = memoriaTot.toLocaleString("es-ES") + " eventos";
        if (memoriaUsada > 0) txt += " · " + memoriaUsada + " ctx";
        memoriaEl.textContent = txt;
      } else {
        memoriaEl.textContent = "-- eventos";
      }
    }

    const tiempoEl = document.getElementById("metric-tiempo");
    if (tiempoEl) tiempoEl.textContent = data.timestamp || "--";

    const nivelTexto   = clasificarTexto(data.diagnostico || "");
    const nivelNumeros = clasificarNumeros(data);
    const nivelFinal   = peorNivel(nivelTexto, nivelNumeros);
    actualizarEstado(nivelFinal);

    actualizarHistorial(data.diagnostico || "", data.timestamp || "--");

  } catch (e) {
    document.getElementById("ai-response").textContent = "Esperando datos del cerebro...";
  }
}

setInterval(updateAI, INTERVALO_MS);
updateAI();


// ═════════════════════════════════════════════════════════════════════════════
// ═══════════════════════ CENTRO DE PRUEBAS ═══════════════════════════════════
// ═════════════════════════════════════════════════════════════════════════════

const API_BASE = "/api";
const TOKEN_STORAGE_KEY = "deepwatch_api_token";

const DEMO_SEQUENCE = [
  { test_id: "latency",     params: ["300", "15"],  label: "Latencia 300ms" },
  { test_id: "packetloss",  params: ["10", "15"],   label: "Packet loss 10%" },
  { test_id: "jitter",      params: ["100", "50", "15"], label: "Jitter 100±50ms" },
  { test_id: "portscan",    params: ["192.168.1.21", "1-1000", "stealth"], label: "Port scan" },
];
const DEMO_PAUSA_MS = 8000;

function obtenerToken() { return localStorage.getItem(TOKEN_STORAGE_KEY); }
function guardarToken(token) { localStorage.setItem(TOKEN_STORAGE_KEY, token); }
function borrarToken() { localStorage.removeItem(TOKEN_STORAGE_KEY); }

function mostrarPanelTests() {
  document.getElementById("token-setup").style.display = "none";
  document.getElementById("test-panel").style.display  = "block";
  document.getElementById("btn-cambiar-token").style.display = "inline-block";
}

function mostrarSetupToken() {
  document.getElementById("token-setup").style.display = "block";
  document.getElementById("test-panel").style.display  = "none";
  document.getElementById("btn-cambiar-token").style.display = "none";
  document.getElementById("token-input").value = "";
}

async function apiFetch(endpoint, options = {}) {
  const token = obtenerToken();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (token) headers["X-API-Token"] = token;
  return fetch(API_BASE + endpoint, { ...options, headers });
}

// Lanzar test devuelve el objeto completo de respuesta para tener acceso al status HTTP
async function lanzarTestRaw(test_id, params = null) {
  const body = { test_id };
  if (params) body.params = params;
  try {
    const res = await apiFetch("/run-test", {
      method: "POST",
      body: JSON.stringify(body)
    });
    const data = await res.json();
    return { status: res.status, data };
  } catch (e) {
    return { status: 0, data: { ok: false, error: "Error de red: " + e.message } };
  }
}

async function lanzarTest(test_id, params = null) {
  const { data } = await lanzarTestRaw(test_id, params);
  return data;
}

async function consultarStatus() {
  try {
    const res = await apiFetch("/status");
    return await res.json();
  } catch (e) {
    return null;
  }
}

let estadoTimer = null;
let progresoTimer = null;

function setStatusText(texto, css = "") {
  const el = document.getElementById("test-status-text");
  el.textContent = texto;
  el.className = "ts-value " + css;
}

function setProgreso(pct) {
  document.getElementById("progress-fill").style.width = pct + "%";
}

function deshabilitarBotones(deshabilitar) {
  document.querySelectorAll(".btn-test, .btn-demo").forEach(b => {
    b.disabled = deshabilitar;
  });
}

function pulsarBoton(test_id, activo) {
  document.querySelectorAll(".btn-test").forEach(b => {
    if (b.dataset.test === test_id) {
      b.classList.toggle("running", activo);
    }
  });
}

async function iniciarSeguimiento(test_id, duracionAprox, labelExtra = "") {
  deshabilitarBotones(true);
  pulsarBoton(test_id, true);
  const inicio = Date.now();
  const finPrevisto = inicio + duracionAprox * 1000;

  if (progresoTimer) clearInterval(progresoTimer);
  progresoTimer = setInterval(() => {
    const ahora = Date.now();
    const transcurrido = Math.min(ahora - inicio, duracionAprox * 1000);
    const pct = (transcurrido / (duracionAprox * 1000)) * 100;
    setProgreso(pct);
    const segRestante = Math.max(0, Math.ceil((finPrevisto - ahora) / 1000));
    setStatusText(`⏳ ${labelExtra || test_id} corriendo · ${segRestante}s restantes`, "running");
  }, 200);

  if (estadoTimer) clearInterval(estadoTimer);
  estadoTimer = setInterval(async () => {
    const st = await consultarStatus();
    if (st && !st.corriendo) {
      clearInterval(estadoTimer);   estadoTimer = null;
      clearInterval(progresoTimer); progresoTimer = null;
      setProgreso(100);
      setTimeout(() => {
        setProgreso(0);
        setStatusText("Inactivo");
        pulsarBoton(test_id, false);
        deshabilitarBotones(false);
      }, 600);
    }
  }, 2000);
}

document.querySelectorAll(".btn-test").forEach(btn => {
  btn.addEventListener("click", async () => {
    const test_id = btn.dataset.test;
    setStatusText("Lanzando " + test_id + "...");
    const { status, data } = await lanzarTestRaw(test_id);
    if (!data.ok) {
      setStatusText("Error: " + (data.error || "fallo desconocido"), "error");
      if (status === 401) {
        borrarToken();
        setTimeout(() => mostrarSetupToken(), 2000);
      }
      return;
    }
    iniciarSeguimiento(test_id, data.duracion_estimada || 30);
  });
});

document.getElementById("btn-demo").addEventListener("click", async () => {
  if (!confirm("Esto lanzará una secuencia de " + DEMO_SEQUENCE.length +
               " tests con pausas. Tardará varios minutos. ¿Continuar?")) return;

  document.getElementById("btn-demo").disabled = true;
  deshabilitarBotones(true);

  for (let i = 0; i < DEMO_SEQUENCE.length; i++) {
    const paso = DEMO_SEQUENCE[i];
    setStatusText(`🎬 DEMO ${i+1}/${DEMO_SEQUENCE.length}: ${paso.label}`, "running");
    const { data } = await lanzarTestRaw(paso.test_id, paso.params);
    if (!data.ok) {
      setStatusText("❌ Demo abortada: " + (data.error || ""), "error");
      deshabilitarBotones(false);
      document.getElementById("btn-demo").disabled = false;
      return;
    }
    const duracion = (data.duracion_estimada || 30) * 1000;
    await new Promise(r => setTimeout(r, duracion + 2000));
    if (i < DEMO_SEQUENCE.length - 1) {
      for (let s = DEMO_PAUSA_MS / 1000; s > 0; s--) {
        setStatusText(`💤 Pausa entre tests · siguiente en ${s}s`, "");
        await new Promise(r => setTimeout(r, 1000));
      }
    }
  }

  setStatusText("✅ Demo completa finalizada");
  setTimeout(() => setStatusText("Inactivo"), 4000);
  deshabilitarBotones(false);
  document.getElementById("btn-demo").disabled = false;
});

// ─── Gestión del token ──────────────────────────────────────────────────────
document.getElementById("btn-guardar-token").addEventListener("click", async () => {
  const token = document.getElementById("token-input").value.trim();
  if (!token) {
    alert("Introduce un token válido.");
    return;
  }
  guardarToken(token);

  // Validar token: hacemos una petición con un test_id falso.
  // - HTTP 401 = token inválido (lo que NO queremos)
  // - HTTP 400 = token válido pero test no existe (lo que SÍ queremos)
  const { status } = await lanzarTestRaw("__check__");
  if (status === 401) {
    borrarToken();
    alert("Token inválido. Revisa el valor.");
    return;
  }
  if (status === 0) {
    alert("No se pudo contactar con la API. Comprueba que está corriendo.");
    return;
  }
  // Cualquier otro código (400, 200, 409) significa que el token es correcto
  mostrarPanelTests();
});

document.getElementById("btn-cambiar-token").addEventListener("click", () => {
  if (confirm("¿Quieres introducir un nuevo token?")) {
    borrarToken();
    mostrarSetupToken();
  }
});

if (obtenerToken()) {
  mostrarPanelTests();
} else {
  mostrarSetupToken();
}
