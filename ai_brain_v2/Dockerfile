FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ai_brain_v2.py .

CMD ["python3", "-u", "ai_brain_v2.py"]
