# Cardia API — no secrets baked in; supply via environment at runtime.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    CARDIA_ENV=production CARDIA_DB=/data/cardia.db
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && useradd --create-home --uid 10001 cardia && mkdir -p /data && chown cardia:cardia /data
COPY agent ./agent
COPY engine2.py ecg.py ./
COPY data/model_v2_afib.onnx data/model_v2_quality.onnx data/model_v2_meta.json data/second_opinion_v1.json ./data/
USER cardia
EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8790/health', timeout=4)"
# CARDIA_API_KEYS (or CARDIA_API_KEY) and CARDIA_PHI_KEY must be injected;
# production mode fails closed without API keys or a valid PHI key.
CMD ["uvicorn", "agent.api:app", "--host", "0.0.0.0", "--port", "8790"]
