# DeepWatch

**Sistema distribuido de monitorización de red con inteligencia artificial local**

Trabajo Fin de Ciclo (TFC) de ASIR — Euroformac 2026.

## Descripción

DeepWatch es un sistema de monitorización de red en tiempo real que combina:
- Sondas activas con métricas detalladas (ping, jitter, DNS, ancho de banda)
- Monitor de hardware del servidor (CPU, RAM, GPU, conexiones TCP)
- Inteligencia artificial local con Llama 3 y RAG sobre ChromaDB
- Dashboard web con diagnósticos en lenguaje natural
- API REST autenticada con batería de tests integrada
- Exposición pública segura vía Cloudflare Tunnel

## Arquitectura

10 contenedores Docker orquestados con docker-compose:
- InfluxDB (series temporales)
- Grafana (visualización)
- Ollama (Llama 3 8B en GPU)
- ChromaDB (memoria vectorial para RAG)
- nginx (proxy reverso)
- Cloudflare Tunnel
- ai_brain_v2 (cerebro de IA)
- monitor_hw (monitor de hardware)
- test_runner (API Flask con paramiko SSH)
- iperf3 (servidor de tests de saturación)

Módulo opcional: [`lg_tv/`](lg_tv/README.md) — detección y control de la TV LG,
DNS antipublicidad e interfaz Matrix para webOS.

## Requisitos

### Servidor central
- Docker 24+ con Docker Compose v2
- GPU NVIDIA con 8+ GB VRAM
- 16+ GB de RAM
- Ubuntu 22.04+ o Windows 11 con WSL2

### Cliente / sonda
- Debian 12 o Ubuntu 22.04+
- Python 3.10+
- nmap, iperf3, ping, dig, tc

## Despliegue rápido

```bash
# 1. Clonar el repositorio
git clone https://github.com/tu-usuario/deepwatch.git
cd deepwatch

# 2. Copiar y rellenar el archivo de variables
cp .env.example .env
nano .env

# 3. Levantar el stack
docker compose up -d

# 4. Descargar modelos de IA
docker exec -it ollama ollama pull llama3
docker exec -it ollama ollama pull nomic-embed-text
```

## Documentación completa

Ver la memoria del TFC para detalles de arquitectura, seguridad, 
pruebas realizadas y resultados.

## Autor

Jackson Didier Romero Salinas — ASIR Euroformac 2026
