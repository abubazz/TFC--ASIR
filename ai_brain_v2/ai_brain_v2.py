"""
ai_brain_v2.py — DeepWatch con RAG + detección automática de ataques
Versión que detecta patrones de ataque ANTES de pasarle el prompt a la IA.

Pipeline:
1. Lee métricas completas de InfluxDB (red + hardware + seguridad TCP/NET)
2. Detecta automáticamente patrones de ataque por umbrales numéricos
3. Construye prompt con ALERTAS si hay patrones detectados
4. Llama 3 razona con el contexto enriquecido
5. Guarda evento en ChromaDB
"""

import os
import time
import json
import logging
import logging.handlers
import requests
import chromadb
from influxdb_client import InfluxDBClient

# ─── Configuración ───────────────────────────────────────────────────────────
TOKEN          = os.getenv("INFLUXDB_TOKEN",   "evP94VQY3yRohxEWLHk_sdblUkdN-uFkRAIRynh74xRYlF-Av_WIKuHuqS_YRc-LiwV3vcpBcjQcbipj3oqQZg==")
ORG            = os.getenv("INFLUXDB_ORG",     "deepwatch_org")
BUCKET         = os.getenv("INFLUXDB_BUCKET",  "network_telemetry")
URL_INFLUX     = os.getenv("INFLUXDB_URL",     "http://influxdb:8086")
URL_OLLAMA     = os.getenv("OLLAMA_URL",       "http://ollama:11434")
OLLAMA_MODEL   = os.getenv("OLLAMA_MODEL",     "llama3")
EMBED_MODEL    = os.getenv("EMBED_MODEL",      "nomic-embed-text")
CHROMA_HOST    = os.getenv("CHROMA_HOST",      "chromadb")
CHROMA_PORT    = int(os.getenv("CHROMA_PORT",  "8000"))
AI_STATUS_FILE = os.getenv("AI_STATUS_FILE",   "/data/html/ai_status.txt")
LOG_DIR        = os.getenv("LOG_DIR",          "/data/logs")
INTERVALO_SEG  = int(os.getenv("IA_INTERVALO", "5"))
TOP_K          = int(os.getenv("RAG_TOP_K",    "3"))

# ─── Umbrales para detección automática de ataques ───────────────────────────
# Calibrados con valores reales observados durante los tests.
# Tráfico SALIENTE desde la sonda (i3 → exterior/i9)
UMBRAL_BW_SENT_PING_FLOOD   = 100_000      # 100 KB/s salientes = ping flood (medido: 208 KB/s)
UMBRAL_BW_SENT_SATURACION   = 1_000_000    # 1 MB/s = saturación moderada
UMBRAL_BW_SENT_CRITICO      = 10_000_000   # 10 MB/s = ataque severo (saturación medida: 56 MB/s)

# Tráfico ENTRANTE al servidor (i9) - bajado porque WSL2 oculta tráfico real
UMBRAL_BW_RECV_ANOMALO      = 50_000       # 50 KB/s entrantes anómalos (port scan medido: 62 KB/s)
UMBRAL_BW_RECV_FLOOD        = 500_000      # 500 KB/s = flood claro

# Conexiones TCP
UMBRAL_TCP_SYN_RECV         = 10           # > 10 SYN_RECV (es difícil capturar el pico)
UMBRAL_TCP_TOTAL_SALTO      = 80           # > 80 TCP totales (normal ~15)

# Paquetes (port scan envía muchos paquetes pequeños)
UMBRAL_PACKETS_RECV_ANOMALO = 100          # > 100 pkts/s entrantes (port scan medido: 134)
UMBRAL_PACKETS_RECV_FLOOD   = 500          # > 500 pkts/s = flood

# ─── Logging ─────────────────────────────────────────────────────────────────
LOG_FILE = os.path.join(LOG_DIR, "ai_brain_v2.log")
os.makedirs(LOG_DIR, exist_ok=True)

formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
file_handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
file_handler.setFormatter(formatter)
console_handler = logging.StreamHandler()
console_handler.setFormatter(formatter)

log = logging.getLogger("ai_brain_v2")
log.setLevel(logging.INFO)
log.addHandler(file_handler)
log.addHandler(console_handler)

# ─── Clientes ────────────────────────────────────────────────────────────────
influx = InfluxDBClient(url=URL_INFLUX, token=TOKEN, org=ORG)
chroma = None
collection = None


def conectar_chromadb():
    global chroma, collection
    try:
        chroma = chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)
        collection = chroma.get_or_create_collection(
            name="diagnosticos_red",
            metadata={"description": "Memoria de diagnósticos pasados de DeepWatch"}
        )
        log.info(f"Conectado a ChromaDB. Eventos almacenados: {collection.count()}")
        return True
    except Exception as e:
        log.error(f"No se pudo conectar a ChromaDB: {e}")
        return False


# ─── Métricas ────────────────────────────────────────────────────────────────

def obtener_metricas_completas() -> dict:
    """Lee TODAS las métricas relevantes de los últimos 30 segundos."""
    metricas = {
        "ping_google": None, "ping_cloudflare": None, "ping_gateway": None,
        "jitter_google": None, "jitter_cloudflare": None, "jitter_gateway": None,
        "packet_loss_google": None, "packet_loss_cloudflare": None, "packet_loss_gateway": None,
        "dns_cloudflare": None, "dns_google": None,
        "bw_recv": None, "bw_sent": None,
        "cpu": None, "ram": None, "gpu": None,
        "tcp_total": None, "tcp_established": None, "tcp_listen": None,
        "tcp_syn_recv": None, "tcp_time_wait": None,
        "net_bytes_recv_per_sec": None, "net_bytes_sent_per_sec": None,
        "net_packets_recv_per_sec": None, "net_packets_sent_per_sec": None,
    }
    
    query_red = f'''
        from(bucket: "{BUCKET}")
          |> range(start: -30s)
          |> filter(fn: (r) => r["_measurement"] == "network_metrics_v2")
          |> last()
    '''
    query_hw = f'''
        from(bucket: "{BUCKET}")
          |> range(start: -30s)
          |> filter(fn: (r) => r["_measurement"] == "hardware_status")
          |> last()
    '''
    
    mapeo_red = {
        "ping_google_ms": "ping_google", "ping_cloudflare_ms": "ping_cloudflare",
        "ping_gateway_ms": "ping_gateway",
        "jitter_google_ms": "jitter_google", "jitter_cloudflare_ms": "jitter_cloudflare",
        "jitter_gateway_ms": "jitter_gateway",
        "packet_loss_google_pct": "packet_loss_google",
        "packet_loss_cloudflare_pct": "packet_loss_cloudflare",
        "packet_loss_gateway_pct": "packet_loss_gateway",
        "cloudflare_dns_ms": "dns_cloudflare", "google_dns_ms": "dns_google",
        "bytes_recv_per_sec": "bw_recv", "bytes_sent_per_sec": "bw_sent",
    }
    mapeo_hw = {
        "cpu_usage": "cpu", "ram_usage": "ram", "gpu_usage": "gpu",
        "tcp_total": "tcp_total", "tcp_established": "tcp_established",
        "tcp_listen": "tcp_listen", "tcp_syn_recv": "tcp_syn_recv",
        "tcp_time_wait": "tcp_time_wait",
        "net_bytes_recv_per_sec": "net_bytes_recv_per_sec",
        "net_bytes_sent_per_sec": "net_bytes_sent_per_sec",
        "net_packets_recv_per_sec": "net_packets_recv_per_sec",
        "net_packets_sent_per_sec": "net_packets_sent_per_sec",
    }
    
    try:
        for table in influx.query_api().query(query_red):
            for record in table.records:
                campo = record.get_field()
                if campo in mapeo_red:
                    metricas[mapeo_red[campo]] = record.get_value()
    except Exception as e:
        log.error(f"Error consultando network_metrics_v2: {e}")
    
    try:
        for table in influx.query_api().query(query_hw):
            for record in table.records:
                campo = record.get_field()
                if campo in mapeo_hw:
                    metricas[mapeo_hw[campo]] = record.get_value()
    except Exception as e:
        log.error(f"Error consultando hardware_status: {e}")
    
    return metricas


# ─── ✨ NUEVO: Detección automática de patrones de ataque ───────────────────

# Variable global para mantener el historial reciente entre llamadas
_historial_pkts_in = []  # últimos N valores de pkts_in
_historial_bw_sent = []
_HISTORIAL_LEN = 3       # 3 ciclos seguidos para confirmar

def detectar_patrones_ataque(m: dict) -> list:
    """
    Analiza las métricas y detecta automáticamente patrones de ataque.
    Usa correlación entre métricas del i3 (sonda) y del i9 (servidor)
    para reducir falsos positivos.
    """
    global _historial_pkts_in
    alertas = []
    
    bw_sent = m.get("bw_sent") or 0           # i3 → exterior
    bw_recv = m.get("bw_recv") or 0           # i3 ← exterior
    net_in = m.get("net_bytes_recv_per_sec") or 0       # i9 recibe
    pkts_in = m.get("net_packets_recv_per_sec") or 0    # i9 recibe paquetes
    syn_recv = m.get("tcp_syn_recv") or 0
    tcp_total = m.get("tcp_total") or 0
    
    # Mantener historial corto de los últimos pkts_in (para detección sostenida)
    _historial_pkts_in.append(pkts_in)
    if len(_historial_pkts_in) > _HISTORIAL_LEN:
        _historial_pkts_in.pop(0)
    
    # ─── Saturación de banda (test_07: iperf3) ────────────────────────
    if bw_sent > UMBRAL_BW_SENT_CRITICO:
        alertas.append(
            f"SATURACIÓN SEVERA: la sonda envía {bw_sent/1_000_000:.1f} MB/s, "
            f"muy por encima del rango normal"
        )
    elif bw_sent > UMBRAL_BW_SENT_SATURACION:
        alertas.append(
            f"SATURACIÓN: la sonda envía {bw_sent/1_000_000:.1f} MB/s "
            f"(umbral 1 MB/s)"
        )
    # ─── Ping flood (test_06) ─────────────────────────────────────────
    # Detectado por bw_sent moderado pero sostenido (tráfico ICMP simétrico)
    elif bw_sent > UMBRAL_BW_SENT_PING_FLOOD and bw_recv > UMBRAL_BW_SENT_PING_FLOOD:
        alertas.append(
            f"INUNDACIÓN ICMP (PING FLOOD): tráfico simétrico de "
            f"{bw_sent/1024:.0f} KB/s salientes y {bw_recv/1024:.0f} KB/s entrantes, "
            f"patrón típico de ping -f"
        )
    
    # ─── Port scan (test_05) ──────────────────────────────────────────
    # Detección con 3 condiciones combinadas para evitar falsos positivos:
    #   1. SYN_RECV alto (si el i9 captura el pico)
    #   2. O bien: el i3 está originando tráfico Y el i9 ve muchos paquetes pequeños
    #      sostenidos durante varios ciclos
    
    if syn_recv > UMBRAL_TCP_SYN_RECV:
        alertas.append(
            f"PORT SCAN: {int(syn_recv)} conexiones TCP en SYN_RECV "
            f"(reconocimiento activo)"
        )
    else:
        # Detección por correlación i3+i9 SOLO si:
        #  - El i3 está enviando algo (la sonda originó tráfico → es un ataque desde i3)
        #  - El i9 ve paquetes pequeños y frecuentes
        #  - El patrón es SOSTENIDO (al menos 3 ciclos consecutivos)
        i3_origina_trafico = bw_sent > 30_000   # > 30 KB/s salientes del i3
        # El i9 con paquetes anómalos (umbral bajado porque post-refuerzo
        # el servidor recibe muchos menos pkts: la mayoría se filtran)
        i9_recibe_pkts_anomalos = pkts_in > 20 and net_in < UMBRAL_BW_RECV_FLOOD
        # Historial de bw_sent sostenido en 3 ciclos
        global _historial_bw_sent
        try:
            _historial_bw_sent.append(bw_sent)
        except NameError:
            _historial_bw_sent = [bw_sent]
        if len(_historial_bw_sent) > _HISTORIAL_LEN:
            _historial_bw_sent.pop(0)
        sostenido_bw = (
            len(_historial_bw_sent) == _HISTORIAL_LEN and
            all(b > 30_000 for b in _historial_bw_sent)
        )
        
        if i3_origina_trafico and sostenido_bw and i9_recibe_pkts_anomalos:
            alertas.append(
                f"PORT SCAN DETECTADO: la sonda envía {bw_sent/1024:.0f} KB/s "
                f"de forma sostenida y el servidor recibe {int(pkts_in)} paquetes/s "
                f"con volumen bajo, patrón típico de escaneo de puertos"
            )
    
    # ─── Inundación entrante al servidor ──────────────────────────────
    if net_in > UMBRAL_BW_RECV_FLOOD:
        alertas.append(
            f"INUNDACIÓN ENTRANTE AL SERVIDOR: {net_in/1_000_000:.1f} MB/s "
            f"({int(pkts_in)} pkts/s)"
        )
    
    # ─── Salto anómalo en conexiones TCP ──────────────────────────────
    if tcp_total > UMBRAL_TCP_TOTAL_SALTO:
        alertas.append(
            f"CONEXIONES TCP ANÓMALAS: {int(tcp_total)} conexiones "
            f"(normal: <20)"
        )
    
    return alertas
# ─── Formatos ────────────────────────────────────────────────────────────────

def fmt(valor, decimales: int = 1, sufijo: str = "") -> str:
    if valor is None:
        return "N/A"
    try:
        return f"{round(float(valor), decimales)}{sufijo}"
    except (ValueError, TypeError):
        return "N/A"


def fmt_bytes(valor) -> str:
    if valor is None:
        return "N/A"
    try:
        v = float(valor)
        if v < 1024:           return f"{int(v)} B/s"
        elif v < 1024 * 1024:  return f"{v/1024:.1f} KB/s"
        else:                  return f"{v/(1024*1024):.2f} MB/s"
    except (ValueError, TypeError):
        return "N/A"


def fmt_int(valor) -> str:
    if valor is None:
        return "N/A"
    try:
        return str(int(valor))
    except (ValueError, TypeError):
        return "N/A"


# ─── Embeddings y RAG ────────────────────────────────────────────────────────

def generar_embedding(texto: str):
    try:
        res = requests.post(
            f"{URL_OLLAMA}/api/embeddings",
            json={"model": EMBED_MODEL, "prompt": texto},
            timeout=30
        )
        res.raise_for_status()
        return res.json().get("embedding")
    except Exception as e:
        log.error(f"Error generando embedding: {e}")
        return None


def describir_metricas(m: dict, alertas: list) -> str:
    """Descripción usada como query para el RAG. Incluye alertas para mejor matching."""
    base = (
        f"Red: ping_google={fmt(m['ping_google'])}ms, "
        f"loss_google={fmt(m['packet_loss_google'])}%, "
        f"dns_cf={fmt(m['dns_cloudflare'])}ms. "
        f"Seguridad: tcp_total={fmt_int(m['tcp_total'])}, "
        f"tcp_syn={fmt_int(m['tcp_syn_recv'])}, "
        f"bw_sent={fmt_bytes(m['bw_sent'])}, "
        f"net_in={fmt_bytes(m['net_bytes_recv_per_sec'])}."
    )
    if alertas:
        base = "ALERTAS: " + "; ".join(alertas) + ". " + base
    return base


def buscar_eventos_similares(descripcion: str, k: int = TOP_K) -> list:
    if collection is None or collection.count() == 0:
        return []
    embedding = generar_embedding(descripcion)
    if embedding is None:
        return []
    try:
        n = min(k, collection.count())
        resultado = collection.query(
            query_embeddings=[embedding],
            n_results=n,
            include=["documents", "metadatas", "distances"]
        )
        eventos = []
        for doc, meta, dist in zip(resultado["documents"][0], resultado["metadatas"][0], resultado["distances"][0]):
            eventos.append({
                "descripcion": doc,
                "diagnostico": meta.get("diagnostico", ""),
                "timestamp": meta.get("timestamp", ""),
                "distancia": dist
            })
        return eventos
    except Exception as e:
        log.error(f"Error buscando en ChromaDB: {e}")
        return []


def guardar_evento(descripcion: str, diagnostico: str, m: dict):
    if collection is None:
        return
    embedding = generar_embedding(descripcion)
    if embedding is None:
        return
    try:
        evento_id = f"evento_{int(time.time() * 1000)}"
        metadata = {
            "diagnostico": diagnostico,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ping_google":  str(m.get("ping_google", "")),
            "loss_google":  str(m.get("packet_loss_google", "")),
            "tcp_total":    str(m.get("tcp_total", "")),
            "tcp_syn_recv": str(m.get("tcp_syn_recv", "")),
            "bw_sent":      str(m.get("bw_sent", "")),
            "net_in":       str(m.get("net_bytes_recv_per_sec", "")),
        }
        collection.add(
            ids=[evento_id],
            embeddings=[embedding],
            documents=[descripcion],
            metadatas=[metadata]
        )
    except Exception as e:
        log.error(f"Error guardando evento en ChromaDB: {e}")


# ─── ✨ PROMPT REESTRUCTURADO ────────────────────────────────────────────────

def construir_prompt(m: dict, eventos_similares: list, alertas: list) -> str:
    """
    Prompt nuevo:
    - Si hay alertas detectadas → al inicio, en mayúsculas, imposible de ignorar
    - Métricas críticas (banda, TCP) → bloque visible
    - Métricas normales (ping, hw) → al final como referencia
    """
    
    # ═══ Bloque 1: ALERTAS (si las hay) — al PRINCIPIO ═══
    bloque_alertas = ""
    if alertas:
        bloque_alertas = "ALERTAS AUTOMÁTICAS DETECTADAS POR ANÁLISIS NUMÉRICO:\n"
        for i, alerta in enumerate(alertas, 1):
            bloque_alertas += f"  [{i}] {alerta}\n"
        bloque_alertas += "\n"
    
    # ═══ Bloque 2: Métricas de seguridad y banda (CRÍTICAS) ═══
    bloque_critico = f"""MÉTRICAS DE TRÁFICO Y SEGURIDAD:
  Tráfico desde la sonda (i3):
    - Enviado:  {fmt_bytes(m['bw_sent'])}   ← {'>>> ANÓMALO <<<' if (m.get('bw_sent') or 0) > UMBRAL_BW_SENT_SATURACION else 'normal'}
    - Recibido: {fmt_bytes(m['bw_recv'])}
  
  Tráfico en el servidor (i9):
    - Entrante:  {fmt_bytes(m['net_bytes_recv_per_sec'])} ({fmt_int(m['net_packets_recv_per_sec'])} pkts/s)
    - Saliente:  {fmt_bytes(m['net_bytes_sent_per_sec'])} ({fmt_int(m['net_packets_sent_per_sec'])} pkts/s)
  
  Conexiones TCP del servidor:
    - Totales:        {fmt_int(m['tcp_total'])}
    - Establecidas:   {fmt_int(m['tcp_established'])}
    - SYN_RECV:       {fmt_int(m['tcp_syn_recv'])}   ← {'>>> PORT SCAN <<<' if (m.get('tcp_syn_recv') or 0) > UMBRAL_TCP_SYN_RECV else 'normal'}
    - TIME_WAIT:      {fmt_int(m['tcp_time_wait'])}
"""

    # ═══ Bloque 3: Métricas de red (referencia normal) ═══
    bloque_red = f"""
MÉTRICAS DE LATENCIA (visión de la sonda):
  - Google (8.8.8.8):     {fmt(m['ping_google'])}ms, jitter {fmt(m['jitter_google'])}ms, loss {fmt(m['packet_loss_google'], 1, '%')}
  - Cloudflare (1.1.1.1): {fmt(m['ping_cloudflare'])}ms, jitter {fmt(m['jitter_cloudflare'])}ms, loss {fmt(m['packet_loss_cloudflare'], 1, '%')}
  - Gateway:              {fmt(m['ping_gateway'])}ms, jitter {fmt(m['jitter_gateway'])}ms

DNS:
  - Cloudflare: {fmt(m['dns_cloudflare'])}ms
  - Google:     {fmt(m['dns_google'])}ms

HARDWARE: CPU {fmt(m['cpu'], 0, '%')} · RAM {fmt(m['ram'], 0, '%')} · GPU {fmt(m['gpu'], 0, '%')}
"""

    # ═══ Bloque 4: Contexto histórico (RAG) ═══
    bloque_contexto = ""
    if eventos_similares:
        bloque_contexto = "\nEVENTOS SIMILARES PASADOS:\n"
        for i, ev in enumerate(eventos_similares, 1):
            bloque_contexto += f"  {i}. [{ev['timestamp']}] {ev['diagnostico']}\n"

    # ═══ Bloque 5: Instrucción ═══
    instruccion = """
INSTRUCCIONES:
Eres un experto en redes y ciberseguridad. Analiza la situación ACTUAL.

PRIORIDAD 1: Si arriba hay "ALERTAS AUTOMÁTICAS DETECTADAS":
  - Describe el ataque detectado de forma clara y técnica.
  - Identifica el TIPO (saturación de banda, port scan, ping flood, exfiltración).
  - Menciona la métrica numérica clave (los MB/s, el número de SYN_RECV, etc.).

PRIORIDAD 2: Si NO hay alertas:
  - Si las métricas de red son buenas, di "Red estable" + breve descripción.
  - No inventes problemas. No uses la palabra "anomalía" sin causa concreta.

RESPONDE EN UN SOLO PÁRRAFO, MÁXIMO 30 PALABRAS.
No saludes. No expliques tu razonamiento.
"""
    
    return bloque_alertas + bloque_critico + bloque_red + bloque_contexto + instruccion


def preguntar_ia(prompt: str) -> str:
    try:
        res = requests.post(
            f"{URL_OLLAMA}/api/generate",
            json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False},
            timeout=60
        )
        res.raise_for_status()
        return res.json().get("response", "IA en espera...").strip().strip('"').strip("'")
    except Exception as e:
        log.error(f"Error llamando a Ollama: {e}")
        return "Error al conectar con la GPU."


# ─── Salida web ──────────────────────────────────────────────────────────────

def _a_float_o_none(valor):
    if valor is None or valor == "Sin datos":
        return None
    try:
        return round(float(valor), 2)
    except (ValueError, TypeError):
        return None


def guardar_diagnostico_web(diagnostico: str, m: dict, num_contexto: int, alertas: list):
    datos = {
        "diagnostico": diagnostico,
        "ping_ms": _a_float_o_none(m.get("ping_google")),
        "dns_ms":  _a_float_o_none(m.get("dns_cloudflare")),
        "timestamp": time.strftime("%H:%M:%S"),
        "ping_google_ms":     _a_float_o_none(m.get("ping_google")),
        "ping_cloudflare_ms": _a_float_o_none(m.get("ping_cloudflare")),
        "ping_gateway_ms":    _a_float_o_none(m.get("ping_gateway")),
        "jitter_google_ms":   _a_float_o_none(m.get("jitter_google")),
        "packet_loss_google": _a_float_o_none(m.get("packet_loss_google")),
        "dns_cloudflare_ms":  _a_float_o_none(m.get("dns_cloudflare")),
        "dns_google_ms":      _a_float_o_none(m.get("dns_google")),
        "bw_recv_bps":        _a_float_o_none(m.get("bw_recv")),
        "bw_sent_bps":        _a_float_o_none(m.get("bw_sent")),
        "cpu_pct":            _a_float_o_none(m.get("cpu")),
        "ram_pct":            _a_float_o_none(m.get("ram")),
        "gpu_pct":            _a_float_o_none(m.get("gpu")),
        "tcp_total":           _a_float_o_none(m.get("tcp_total")),
        "tcp_established":     _a_float_o_none(m.get("tcp_established")),
        "tcp_syn_recv":        _a_float_o_none(m.get("tcp_syn_recv")),
        "net_bytes_recv_per_sec": _a_float_o_none(m.get("net_bytes_recv_per_sec")),
        "net_bytes_sent_per_sec": _a_float_o_none(m.get("net_bytes_sent_per_sec")),
        "net_pkts_recv_per_sec":  _a_float_o_none(m.get("net_packets_recv_per_sec")),
        # Nuevo: número de alertas detectadas (útil para el frontend)
        "alertas_detectadas":  len(alertas),
        "memoria_usada":  num_contexto,
        "memoria_total":  collection.count() if collection else 0,
        "version":        "v2-rag-security-v2"
    }
    try:
        with open(AI_STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False)
    except OSError as e:
        log.error(f"No se pudo escribir en {AI_STATUS_FILE}: {e}")


# ─── Bucle principal ─────────────────────────────────────────────────────────

def main():
    log.info("Iniciando DeepWatch AI v2 (RAG + detección automática de ataques)...")
    
    for intento in range(10):
        if conectar_chromadb():
            break
        log.warning(f"ChromaDB no responde aún. Reintento {intento+1}/10 en 5s...")
        time.sleep(5)
    else:
        log.error("ChromaDB no disponible. Saliendo.")
        return
    
    while True:
        try:
            m = obtener_metricas_completas()
            
            # ✨ Detección automática ANTES de la IA
            alertas = detectar_patrones_ataque(m)
            
            descripcion = describir_metricas(m, alertas)
            similares = buscar_eventos_similares(descripcion)
            prompt = construir_prompt(m, similares, alertas)
            diagnostico = preguntar_ia(prompt)
            guardar_diagnostico_web(diagnostico, m, len(similares), alertas)
            guardar_evento(descripcion, diagnostico, m)
            
            alertas_str = f" | ⚠️ {len(alertas)} alertas" if alertas else ""
            log.info(
                f"Diagnóstico v2 | "
                f"google={fmt(m['ping_google'])}ms loss={fmt(m['packet_loss_google'], 1, '%')} | "
                f"bw_sent={fmt_bytes(m['bw_sent'])} | "
                f"tcp_syn={fmt_int(m['tcp_syn_recv'])} | "
                f"net_in={fmt_bytes(m['net_bytes_recv_per_sec'])}"
                f"{alertas_str} | "
                f"ctx={len(similares)} | mem={collection.count()} | {diagnostico}"
            )
        
        except KeyboardInterrupt:
            log.info("Detenido por el usuario.")
            break
        except Exception as e:
            log.error(f"Error en el bucle principal: {e}")
        
        time.sleep(INTERVALO_SEG)


if __name__ == "__main__":
    main()
