#!/usr/bin/env python3
"""
discover_lg.py — Localiza televisores LG webOS en la red local.

1) SSDP (multicast 239.255.255.250:1900) buscando el servicio
   urn:lge-com:service:webos-second-screen:1
2) Si no responde nada, barrido TCP de los puertos 3000/3001 (API SSAP)
   sobre la subred indicada (por defecto, la /24 de la IP local).

Uso:
    python3 discover_lg.py                 # SSDP + barrido automático
    python3 discover_lg.py --subnet 192.168.1.0/24
"""
import argparse
import concurrent.futures as cf
import ipaddress
import re
import socket
import urllib.request

SSDP_ADDR = ("239.255.255.250", 1900)
ST = "urn:lge-com:service:webos-second-screen:1"


def local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    finally:
        s.close()


def ssdp_search(timeout: float = 3.0) -> dict:
    msg = (
        "M-SEARCH * HTTP/1.1\r\n"
        f"HOST: {SSDP_ADDR[0]}:{SSDP_ADDR[1]}\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 2\r\n"
        f"ST: {ST}\r\n\r\n"
    ).encode()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    sock.settimeout(timeout)
    found = {}
    try:
        for _ in range(2):
            sock.sendto(msg, SSDP_ADDR)
        while True:
            data, (ip, _) = sock.recvfrom(65507)
            text = data.decode(errors="ignore")
            loc = re.search(r"(?im)^location:\s*(\S+)", text)
            found[ip] = {"location": loc.group(1) if loc else None}
    except socket.timeout:
        pass
    finally:
        sock.close()
    for ip, info in found.items():
        info["name"] = friendly_name(info["location"])
    return found


def friendly_name(location):
    if not location:
        return None
    try:
        with urllib.request.urlopen(location, timeout=2) as r:
            xml = r.read().decode(errors="ignore")
        m = re.search(r"<friendlyName>(.*?)</friendlyName>", xml)
        return m.group(1) if m else None
    except Exception:
        return None


def port_open(ip: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def sweep(subnet: str) -> dict:
    hosts = [str(h) for h in ipaddress.ip_network(subnet, strict=False).hosts()]

    def probe(ip):
        ports = [p for p in (3000, 3001) if port_open(ip, p)]
        return ip, ports

    found = {}
    with cf.ThreadPoolExecutor(max_workers=128) as ex:
        for ip, ports in ex.map(probe, hosts):
            if ports:
                found[ip] = {"ports": ports}
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--subnet", help="Subred a barrer, p.ej. 192.168.1.0/24")
    ap.add_argument("--no-sweep", action="store_true", help="Solo SSDP")
    args = ap.parse_args()

    print("[*] Buscando TVs LG webOS por SSDP...")
    tvs = ssdp_search()
    if not tvs and not args.no_sweep:
        subnet = args.subnet or str(ipaddress.ip_network(f"{local_ip()}/24", strict=False))
        print(f"[*] Sin respuesta SSDP. Barriendo {subnet} (puertos 3000/3001)...")
        tvs = sweep(subnet)

    if not tvs:
        print("[!] No se encontró ninguna TV LG. ¿Está encendida y en la misma red/VLAN?")
        print("    En la TV: Ajustes > General > Dispositivos > 'LG Connect Apps' debe estar ACTIVADO.")
        return 1
    for ip, info in tvs.items():
        print(f"[+] TV LG en {ip}  {info}")
    print("\nSiguiente paso:  python3 lg_control.py --host <IP> pair")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
