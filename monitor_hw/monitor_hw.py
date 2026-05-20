"""
monitor_hw.py — Monitor de hardware y red del servidor i9
Recoge CPU, RAM, GPU + métricas de red que permiten detectar ataques.
"""

import psutil
import subprocess
import logging
import logging.handlers
import time
import os
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

# ─── Configuración ───────────────────────────────────────────────────────────
TOKEN   = os.getenv("INFLUXDB_TOKEN",  "evP94VQY3yRohxEWLHk_sdblUkdN-uFkRAIRynh74xRYlF-Av_WIKuHuqS_YRc-LiwV3vcpBcjQcbipj3oqQZg==")
ORG     = os.getenv("INFLUXDB_ORG",    "deepwatch_org")
BUCKET  = os.getenv("INFLUXDB_BUCKET", "network_telemetry")
URL     = os.getenv("INFLUXDB_URL",    "http://influxdb:8086")
LOG_DIR = os.getenv("LOG_DIR",         "/data/logs")

# ─── Logging ─────────────────────────────────────────────────────────────────
os.makedirs(LOG_DIR, exist_ok=True)

handler = logging.handlers.RotatingFileHandler(
    os.path.join(LOG_DIR, "monitor_hw.log"),
    maxBytes=5_000_000,
    backupCount=5,
    encoding="utf-8"
)
handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))

log = logging.getLogger("monitor_hw")
log.setLevel(logging.INFO)
log.addHandler(handler)
log.addHandler(logging.StreamHandler())

# ─── Cliente InfluxDB ────────────────────────────────────────────────────────
client    = InfluxDBClient(url=URL, token=TOKEN, org=ORG)
write_api = client.write_api(write_options=SYNCHRONOUS)

log.info(f"Iniciando Monitor de Hardware v2 | InfluxDB: {URL} | Bucket: {BUCKET}")


# ─── Funciones ───────────────────────────────────────────────────────────────

def get_gpu_load() -> float:
    """Porcentaje de uso de la GPU vía nvidia-smi."""
    try:
        res = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"]
        )
        return float(res.decode("utf-8").strip())
    except Exception as e:
        log.error(f"Error al leer GPU con nvidia-smi: {e}")
        return 0.0


def get_tcp_connections() -> dict:
    """
    Cuenta conexiones TCP por estado.
    Detecta:
    - Port scans (muchas conexiones SYN_SENT/SYN_RECV)
    - Floods (muchas conexiones ESTABLISHED de golpe)
    """
    try:
        conexiones = psutil.net_connections(kind='tcp')
        return {
            "tcp_total":       len(conexiones),
            "tcp_established": sum(1 for c in conexiones if c.status == 'ESTABLISHED'),
            "tcp_listen":      sum(1 for c in conexiones if c.status == 'LISTEN'),
            "tcp_syn_recv":    sum(1 for c in conexiones if c.status == 'SYN_RECV'),
            "tcp_time_wait":   sum(1 for c in conexiones if c.status == 'TIME_WAIT'),
        }
    except (psutil.AccessDenied, PermissionError):
        log.warning("Sin permisos para psutil.net_connections, usando /proc/net/tcp")
        try:
            with open('/proc/net/tcp', 'r') as f:
                lines = f.readlines()
                return {"tcp_total": len(lines) - 1}
        except Exception as e:
            log.error(f"Error leyendo /proc/net/tcp: {e}")
            return {"tcp_total": 0}
    except Exception as e:
        log.error(f"Error contando conexiones TCP: {e}")
        return {"tcp_total": 0}


def get_network_io() -> dict:
    """
    Bytes/paquetes enviados y recibidos por segundo en todas las interfaces.
    Detecta saturación, floods, exfiltración.
    """
    try:
        net1 = psutil.net_io_counters()
        time.sleep(1)
        net2 = psutil.net_io_counters()
        return {
            "net_bytes_recv_per_sec":   net2.bytes_recv - net1.bytes_recv,
            "net_bytes_sent_per_sec":   net2.bytes_sent - net1.bytes_sent,
            "net_packets_recv_per_sec": net2.packets_recv - net1.packets_recv,
            "net_packets_sent_per_sec": net2.packets_sent - net1.packets_sent,
        }
    except Exception as e:
        log.error(f"Error midiendo I/O de red: {e}")
        return {
            "net_bytes_recv_per_sec":   0,
            "net_bytes_sent_per_sec":   0,
            "net_packets_recv_per_sec": 0,
            "net_packets_sent_per_sec": 0,
        }


# ─── Bucle principal ─────────────────────────────────────────────────────────

log.info("Iniciando bucle de monitorización...")

while True:
    try:
        cpu_pct = psutil.cpu_percent(interval=1)
        ram_pct = psutil.virtual_memory().percent
        gpu_pct = get_gpu_load()
        tcp = get_tcp_connections()
        netio = get_network_io()
        
        point = Point("hardware_status") \
            .field("cpu_usage", cpu_pct) \
            .field("ram_usage", ram_pct) \
            .field("gpu_usage", gpu_pct)
        
        for k, v in tcp.items():
            point.field(k, v)
        for k, v in netio.items():
            point.field(k, v)
        
        write_api.write(bucket=BUCKET, record=point)
        
        log.info(
            f"HW: CPU={cpu_pct}% RAM={ram_pct}% GPU={gpu_pct}% | "
            f"TCP={tcp.get('tcp_total', 0)} (est={tcp.get('tcp_established', 0)}) | "
            f"NET: recv={netio['net_bytes_recv_per_sec']/1024:.1f}KB/s, "
            f"sent={netio['net_bytes_sent_per_sec']/1024:.1f}KB/s"
        )
    
    except Exception as e:
        log.error(f"Error en el bucle principal: {e}")
    
    time.sleep(2)
