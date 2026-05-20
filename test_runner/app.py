"""
test_runner/app.py — API Flask que lanza los tests del TFC en el i3.
"""

import os
import logging
import threading
import time
from flask import Flask, request, jsonify
from flask_cors import CORS
import paramiko

# ─── Configuración ───────────────────────────────────────────────────────────
SSH_HOST       = os.getenv("SSH_HOST", "192.168.1.51")
SSH_USER       = os.getenv("SSH_USER", "jacktfg")
SSH_KEY_PATH   = os.getenv("SSH_KEY_PATH", "/keys/deepwatch_key")
SSH_PORT       = int(os.getenv("SSH_PORT", "22"))
API_TOKEN      = os.getenv("API_TOKEN", "deepwatch-cambiar-este-token")
TESTS_DIR      = os.getenv("TESTS_DIR", "/home/jacktfg/tfg_sonda/tests")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
log = logging.getLogger("test_runner")

# ─── Catálogo de tests ───────────────────────────────────────────────────────
# Duraciones aumentadas para dar tiempo a la sonda+IA a captar el evento.
# Mínimo recomendado: 45s para que se detecten al menos 2-3 ciclos completos.
TESTS = {
    "latency": {
        "nombre": "Latencia alta",
        "script": "test_01_latency.sh",
        "categoria": "red",
        "params_default": ["500", "60"],   # 500ms · 60s
        "params_desc": "delay_ms duracion_s",
        "duracion_aprox": 60,
        "descripcion": "Inyecta 500ms de latencia con tc/netem"
    },
    "packetloss": {
        "nombre": "Pérdida de paquetes",
        "script": "test_02_packetloss.sh",
        "categoria": "red",
        "params_default": ["20", "60"],    # 20% loss · 60s
        "params_desc": "porcentaje duracion_s",
        "duracion_aprox": 60,
        "descripcion": "Simula 20% pérdida de paquetes"
    },
    "jitter": {
        "nombre": "Jitter alto",
        "script": "test_03_jitter.sh",
        "categoria": "red",
        "params_default": ["200", "100", "60"],  # 200ms ±100ms · 60s
        "params_desc": "base_ms variacion_ms duracion_s",
        "duracion_aprox": 60,
        "descripcion": "Inestabilidad fuerte de latencia"
    },
    "dnsdown": {
        "nombre": "DNS caído",
        "script": "test_04_dnsdown.sh",
        "categoria": "red",
        "params_default": ["9.9.9.99", "45"],
        "params_desc": "dns_falso duracion_s",
        "duracion_aprox": 45,
        "descripcion": "Apunta a un DNS inexistente"
    },
    "portscan": {
        "nombre": "Port scan",
        "script": "test_05_portscan.sh",
        "categoria": "seguridad",
        "params_default": ["192.168.1.21", "1-10000", "stealth"],
        "params_desc": "ip rango_puertos tipo",
        "duracion_aprox": 45,
        "descripcion": "Reconocimiento de puertos con nmap"
    },
    "pingflood": {
        "nombre": "Ping flood",
        "script": "test_06_pingflood.sh",
        "categoria": "seguridad",
        "params_default": ["192.168.1.21", "45", "1000", "0.005"],
        "params_desc": "ip duracion_s tam_bytes intervalo_s",
        "duracion_aprox": 50,
        "descripcion": "Inundación ICMP intensa al i9"
    },
    "saturation": {
        "nombre": "Saturación de banda",
        "script": "test_07_saturation.sh",
        "categoria": "seguridad",
        "params_default": ["192.168.1.21", "45", "0", "4", "up"],
        "params_desc": "ip duracion_s ancho_banda streams direccion",
        "duracion_aprox": 50,
        "descripcion": "Saturación de ancho de banda con iperf3"
    },
}

# ─── Estado global ───────────────────────────────────────────────────────────
estado = {
    "corriendo": False,
    "test_actual": None,
    "inicio": None,
    "fin_estimado": None,
    "ultimo_resultado": None
}
estado_lock = threading.Lock()


app = Flask(__name__)
CORS(app)


def autenticar():
    token = request.headers.get("X-API-Token", "")
    return token == API_TOKEN


def ejecutar_test_en_i3(test_id: str, params: list) -> dict:
    test = TESTS[test_id]
    comando = f"sudo {TESTS_DIR}/{test['script']} {' '.join(params)}"
    
    log.info(f"Conectando a {SSH_USER}@{SSH_HOST}:{SSH_PORT}...")
    
    try:
        cliente = paramiko.SSHClient()
        cliente.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        key = paramiko.Ed25519Key.from_private_key_file(SSH_KEY_PATH)
        
        cliente.connect(
            hostname=SSH_HOST,
            port=SSH_PORT,
            username=SSH_USER,
            pkey=key,
            timeout=10,
            banner_timeout=10,
            auth_timeout=10
        )
        
        log.info(f"Ejecutando: {comando}")
        # Timeout amplio porque ahora los tests pueden durar hasta 60s
        stdin, stdout, stderr = cliente.exec_command(comando, timeout=180, get_pty=True)
        
        exit_status = stdout.channel.recv_exit_status()
        salida = stdout.read().decode("utf-8", errors="replace")
        error = stderr.read().decode("utf-8", errors="replace")
        
        cliente.close()
        
        log.info(f"Test {test_id} terminado con exit={exit_status}")
        
        return {
            "ok": exit_status == 0,
            "exit_code": exit_status,
            "salida": salida[-2000:],
            "error": error[-1000:] if error else None
        }
    
    except paramiko.AuthenticationException:
        log.error("Autenticación SSH fallida")
        return {"ok": False, "error": "Autenticación SSH fallida. Revisa la clave."}
    except paramiko.SSHException as e:
        log.error(f"Error SSH: {e}")
        return {"ok": False, "error": f"Error SSH: {e}"}
    except Exception as e:
        log.error(f"Error inesperado: {e}")
        return {"ok": False, "error": f"Error: {e}"}


def lanzar_test_en_background(test_id: str, params: list):
    with estado_lock:
        estado["corriendo"] = True
        estado["test_actual"] = test_id
        estado["inicio"] = time.time()
        estado["fin_estimado"] = time.time() + TESTS[test_id]["duracion_aprox"]
    
    resultado = ejecutar_test_en_i3(test_id, params)
    
    with estado_lock:
        estado["corriendo"] = False
        estado["test_actual"] = None
        estado["inicio"] = None
        estado["fin_estimado"] = None
        estado["ultimo_resultado"] = {
            "test_id": test_id,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            **resultado
        }


# ─── Endpoints ───────────────────────────────────────────────────────────────

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "test_runner"})


@app.route("/api/tests", methods=["GET"])
def listar_tests():
    return jsonify({
        "tests": [
            {
                "id": tid,
                "nombre": t["nombre"],
                "categoria": t["categoria"],
                "descripcion": t["descripcion"],
                "duracion_aprox": t["duracion_aprox"],
                "params_desc": t["params_desc"]
            }
            for tid, t in TESTS.items()
        ]
    })


@app.route("/api/status", methods=["GET"])
def status():
    with estado_lock:
        return jsonify(estado.copy())


@app.route("/api/run-test", methods=["POST"])
def run_test():
    if not autenticar():
        return jsonify({"ok": False, "error": "Token inválido"}), 401
    
    data = request.get_json(silent=True) or {}
    test_id = data.get("test_id")
    params = data.get("params")
    
    if test_id not in TESTS:
        return jsonify({"ok": False, "error": f"Test '{test_id}' no existe"}), 400
    
    with estado_lock:
        if estado["corriendo"]:
            return jsonify({
                "ok": False,
                "error": "Ya hay un test corriendo",
                "test_actual": estado["test_actual"]
            }), 409
    
    if not params:
        params = TESTS[test_id]["params_default"]
    
    threading.Thread(
        target=lanzar_test_en_background,
        args=(test_id, params),
        daemon=True
    ).start()
    
    return jsonify({
        "ok": True,
        "mensaje": f"Test '{TESTS[test_id]['nombre']}' lanzado",
        "test_id": test_id,
        "duracion_estimada": TESTS[test_id]["duracion_aprox"],
        "params": params
    })


if __name__ == "__main__":
    log.info("Iniciando test_runner API en puerto 5000...")
    log.info(f"SSH: {SSH_USER}@{SSH_HOST}:{SSH_PORT} (key: {SSH_KEY_PATH})")
    log.info(f"Tests disponibles: {list(TESTS.keys())}")
    app.run(host="0.0.0.0", port=5000, threaded=True)
