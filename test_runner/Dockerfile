FROM python:3.12-slim

WORKDIR /app

# Instalar dependencias del sistema (paramiko necesita libffi)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libffi-dev openssh-client \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

CMD ["python3", "-u", "app.py"]
