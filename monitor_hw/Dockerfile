FROM nvidia/cuda:12.4.1-base-ubuntu22.04

# Python + nvidia-smi viene en la imagen base
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

COPY monitor_hw.py .

CMD ["python3", "-u", "monitor_hw.py"]
