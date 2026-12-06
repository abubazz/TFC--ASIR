# TV LG: limpia, sin anuncios y con interfaz Matrix

Módulo de DeepWatch para gestionar la TV LG (webOS) de la red local.
Se ejecuta **desde el servidor DeepWatch** (o cualquier equipo de la misma red).

## 1. Encontrar la TV

```bash
pip install -r lg_tv/requirements.txt
python3 lg_tv/discover_lg.py                  # SSDP + barrido de puertos 3000/3001
python3 lg_tv/lg_control.py --host 192.168.1.X pair   # aceptar el aviso en la TV
python3 lg_tv/lg_control.py --host 192.168.1.X info
```
En la TV debe estar activado *Ajustes > General > Dispositivos > LG Connect Apps*.
La clave de emparejamiento se guarda en `~/.lgtv_key.json` (fuera del repo).

## 2. Quitar anuncios

### 2a. Ajustes en la propia TV (obligatorio, 5 min)
Rutas de webOS 6–24 (pueden variar ligeramente según el modelo):

| Dónde | Qué hacer |
|---|---|
| Ajustes > General > Sistema > Info. adicional > Acuerdos de usuario | **Desmarcar** "Información de visualización", "Anuncios basados en intereses", "Reconocimiento de voz" y "Publicidad". |
| Ajustes > General > Sistema > Info. adicional > Ajustes de Home | **Desactivar** "Auto-ejecución del Home" y "Promoción del Home". |
| Ajustes > General > Sistema > Info. adicional | **Desactivar** "Live Plus" (ACR: reconoce lo que ves). |
| Ajustes > General > Sistema > Info. adicional > Publicidad | **Activar** "Limitar seguimiento de anuncios" / "No rastrear". |
| Ajustes > General > Servicio de recomendación de contenido | **Desactivar** todo. |

### 2b. DNS antipublicidad (bloqueo de red)
Contenedor `dnsmasq` que devuelve `0.0.0.0` para los dominios de
`adblock_dns/blocklist_lg.txt` (anuncios, ACR y telemetría de LG).

```bash
docker compose -f docker-compose.yml -f lg_tv/docker-compose.lgtv.yml up -d adblock_dns
docker logs -f lg-adblock-dns       # ver en directo qué dominios pide la TV
```
Después, en la TV: *Ajustes > General > Red > (Wi-Fi/Cable) > Ajustes avanzados >
DNS manual* = IP del servidor DeepWatch (o configúralo en el DHCP del router).

> En Ubuntu el puerto 53 lo ocupa `systemd-resolved`: pon `DNSStubListener=no`
> en `/etc/systemd/resolved.conf` y reinícialo.
> Si algo deja de funcionar (tienda, una app), comenta su línea en la lista y
> `docker restart lg-adblock-dns`. Los anuncios *dentro* de YouTube no se
> pueden quitar por DNS (se sirven desde los mismos dominios que el vídeo).

## 3. Interfaz Matrix

La interfaz está en `html/tv/` (lluvia digital, reloj, "Wake up, Neo…",
accesos directos navegables con el mando y estado de la IA de DeepWatch).
Los accesos directos se editan en `html/tv/config.js`.

**Opción A — sin instalar nada:** nginx ya la sirve en `http://<servidor>/tv/`.
```bash
python3 lg_tv/lg_control.py --host 192.168.1.X matrix http://<servidor>/tv/
```
(En el navegador de la TV los botones de apps solo muestran el id: el navegador
no tiene permiso para abrir otras apps.)

**Opción B — como app instalada (recomendada):** los botones abren de verdad
TV, YouTube, Netflix, HDMI…
1. Instala la app *Developer Mode* de la LG Content Store, inicia sesión con
   una cuenta de LG Developer y activa *Dev Mode Status* + *Key Server*.
2. En el PC: `npm i -g @webos-tools/cli`
3. ```bash
   ares-setup-device -a tv -i "host=192.168.1.X" -i "port=9922" -i "username=prisoner"
   ares-novacom --device tv --getkey     # pide la passphrase que muestra la TV
   ares-package html/tv                  # genera com.deepwatch.matrix_1.0.0_all.ipk
   ares-install --device tv com.deepwatch.matrix_1.0.0_all.ipk
   ares-launch  --device tv com.deepwatch.matrix
   ```
   Con la app instalada, pon `statusUrl` en `config.js` con la IP del servidor.
4. Mueve "Matrix" al primer puesto de la barra del Home para tenerla a un clic.

Limitaciones honestas: sin rootear la TV no se puede sustituir el Home de LG
por esta interfaz ni hacer que arranque sola; y el Dev Mode caduca cada ~50 h
salvo que se renueve (botón *Extend* en la app Developer Mode).
