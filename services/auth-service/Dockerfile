FROM python:3.12-slim

# Parches de seguridad del sistema operativo publicados después de la imagen base
# (p. ej. libzstd1, CVE-2026-124851): la CI falla con CRITICAL/HIGH que tengan parche
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Sin privilegios de root. En Linux, keys/private.pem (montado desde el equipo)
# debe ser legible por el uid 10001: ver scripts/generar_llaves.sh
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER app

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/api/health', timeout=4)"

CMD ["uvicorn", "src.app:app", "--host", "0.0.0.0", "--port", "8001"]
