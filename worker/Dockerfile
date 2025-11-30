FROM python:3.12-slim

RUN useradd -m workeruser

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

USER workeruser

CMD ["python", "worker.py"]
