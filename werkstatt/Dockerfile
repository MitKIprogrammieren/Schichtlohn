# Werkstatt – Modelle am iPad teilen; gerechnet wird mit Blender (bpy) und dem Teilwerk-Kern
FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
      libgl1 libegl1 libx11-6 libxrender1 libxxf86vm1 libxfixes3 libxi6 libxkbcommon0 libsm6 libice6 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "bpy==5.3.1" numpy
COPY . /srv
WORKDIR /srv
ENV PORT=8104 WERKSTATT_DATEN=/daten PYTHONUNBUFFERED=1
VOLUME /daten
EXPOSE 8104
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s CMD python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8104/gesund',timeout=3)"
CMD ["python3", "server.py"]
