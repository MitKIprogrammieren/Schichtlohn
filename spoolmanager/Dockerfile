# Spoolmanager 3.7.2 als Container für den Proxmox-NUC (Stack „spoolmanager“).
# Nur Python-Standardbibliothek; tesseract für „Spule per Foto“, curl als Fallback für die Bambu-Cloud.
FROM python:3.13-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng curl tzdata \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . /app
RUN rm -f /app/*.command && python -m compileall -q /app
# Alle Daten (~/.anywatch_*, ~/.filahub_*, ~/.kobra_dashboard.json) liegen im Volume /daten
ENV HOME=/daten TZ=Europe/Berlin PYTHONUNBUFFERED=1
VOLUME /daten
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/api/state',timeout=4)"
CMD ["python", "/app/anywatch.py", "--port", "8080"]
