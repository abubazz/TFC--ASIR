#!/usr/bin/env python3
"""
lg_control.py — Control de una TV LG webOS por la API SSAP (puerto 3001, WebSocket).

La primera vez ejecuta `pair`: la TV mostrará un aviso para aceptar la conexión
y la clave se guarda en ~/.lgtv_key.json (fuera del repositorio).

Comandos:
    pair                      Empareja y guarda la client-key
    info                      Modelo, versión de webOS, etc.
    apps                      Lista las apps instaladas (id y nombre)
    launch <app_id>           Abre una app (p.ej. youtube.leanback.v4, netflix)
    matrix <url>              Abre la interfaz Matrix en el navegador de la TV
                              (p.ej. http://192.168.1.50/tv/)
    toast <texto>             Muestra una notificación en pantalla
    off                       Apaga la TV
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from aiowebostv import WebOsClient

KEY_FILE = Path(os.environ.get("LGTV_KEY_FILE", Path.home() / ".lgtv_key.json"))


def load_key(host):
    if KEY_FILE.exists():
        return json.loads(KEY_FILE.read_text()).get(host)
    return None


def save_key(host, key):
    data = json.loads(KEY_FILE.read_text()) if KEY_FILE.exists() else {}
    data[host] = key
    KEY_FILE.write_text(json.dumps(data, indent=2))
    KEY_FILE.chmod(0o600)


async def run(args):
    client = WebOsClient(args.host, load_key(args.host), connect_timeout=30)
    if args.cmd == "pair":
        print("[*] Acepta la petición que aparece en la pantalla de la TV...")
    await client.connect()
    try:
        if client.client_key and client.client_key != load_key(args.host):
            save_key(args.host, client.client_key)
            print(f"[+] Emparejado. Clave guardada en {KEY_FILE}")

        if args.cmd == "info":
            info = {
                "system": await client.get_system_info(),
                "software": await client.get_software_info(),
            }
            print(json.dumps(info, indent=2, ensure_ascii=False))
        elif args.cmd == "apps":
            apps = await client.get_apps_all()
            for a in sorted(apps or [], key=lambda a: a.get("title", "")):
                print(f"{a.get('id'):45} {a.get('title')}")
        elif args.cmd == "launch":
            print(await client.launch_app(args.arg))
        elif args.cmd == "matrix":
            print(await client.launch_app_with_params("com.webos.app.browser", {"target": args.arg}))
        elif args.cmd == "toast":
            await client.send_message(args.arg)
        elif args.cmd == "off":
            await client.power_off()
    finally:
        await client.disconnect()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", required=True, help="IP de la TV (ver discover_lg.py)")
    ap.add_argument("cmd", choices=["pair", "info", "apps", "launch", "matrix", "toast", "off"])
    ap.add_argument("arg", nargs="?")
    args = ap.parse_args()
    if args.cmd in ("launch", "matrix", "toast") and not args.arg:
        ap.error(f"'{args.cmd}' necesita un argumento")
    asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
