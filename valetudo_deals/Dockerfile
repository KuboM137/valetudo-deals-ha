FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OMP_THREAD_LIMIT=2
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir 'numpy>=1.26,<3' 'Pillow>=11,<13' 'onnxruntime>=1.20,<2'
COPY watcher.py daemon.py vision.py dashboard.py models.json references.json /app/
COPY web/ /app/web/
CMD ["python3", "/app/daemon.py"]
