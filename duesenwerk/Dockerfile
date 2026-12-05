# syntax=docker/dockerfile:1
# Düsenwerk – Slicen mit Bambu Studio und OrcaSlicer (Kommandozeile), Drucken über LAN
FROM ubuntu:24.04

ARG ORCA_VERSION=v2.5.3
ARG BAMBU_VERSION=v02.08.02.61
# Falls GitHub den Dateinamen nicht liefert: direkte Adresse der Bambu-Studio-AppImage
ARG BAMBU_URL=""
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git jq python3 python3-venv xvfb xauth \
      libgtk-3-0t64 libwebkit2gtk-4.1-0 libgl1 libegl1 libglu1-mesa libosmesa6 libopengl0 \
      libgstreamer1.0-0 libgstreamer-plugins-base1.0-0 libsecret-1-0 libnotify4 libsm6 \
      locales fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# ---------- OrcaSlicer ----------
RUN set -eux; ver="${ORCA_VERSION#v}"; \
    curl -fsSL --retry 3 "https://github.com/OrcaSlicer/OrcaSlicer/releases/download/${ORCA_VERSION}/OrcaSlicer_Linux_AppImage_Ubuntu2404_V${ver}.AppImage" -o /tmp/o.AppImage; \
    chmod +x /tmp/o.AppImage; cd /opt && /tmp/o.AppImage --appimage-extract >/dev/null; mv /opt/squashfs-root /opt/orca; rm /tmp/o.AppImage
# Orca liefert die Profile im Programm nur gepackt – deshalb die JSON-Dateien aus dem Quellcode derselben Version
RUN set -eux; git clone -q --depth 1 --branch "${ORCA_VERSION}" --filter=blob:none --sparse https://github.com/OrcaSlicer/OrcaSlicer /tmp/s; \
    cd /tmp/s; git sparse-checkout set --no-cone '/resources/profiles/BBL.json' '/resources/profiles/BBL/**/*.json'; \
    mkdir -p /opt/profile/orca; cp -r resources/profiles/BBL /opt/profile/orca/BBL; rm -rf /tmp/s; \
    test -f "/opt/profile/orca/BBL/machine/Bambu Lab H2S 0.4 nozzle.json"

# ---------- Bambu Studio ----------
RUN --mount=type=secret,id=github_token set -eux; url="${BAMBU_URL}"; \
    set +x; auth=""; [ -s /run/secrets/github_token ] && auth="Authorization: Bearer $(cat /run/secrets/github_token)"; \
    if [ -z "$url" ]; then \
      curl -fsSL --retry 3 ${auth:+-H "$auth"} "https://api.github.com/repos/bambulab/BambuStudio/releases/tags/${BAMBU_VERSION}" -o /tmp/rel.json; unset auth; set -x; \
      jq -r '.assets[].name' /tmp/rel.json; \
      url=$(jq -r '[.assets[] | select(.name | test("(?i)ubuntu.*24\\.04.*\\.AppImage$"))][0].browser_download_url // empty' /tmp/rel.json); \
      [ -n "$url" ] || url=$(jq -r '[.assets[] | select(.name | test("(?i)(linux|ubuntu).*\\.AppImage$"))][0].browser_download_url // empty' /tmp/rel.json); \
    fi; \
    test -n "$url"; echo "Bambu Studio: $url"; \
    curl -fsSL --retry 3 "$url" -o /tmp/b.AppImage; chmod +x /tmp/b.AppImage; \
    cd /opt && /tmp/b.AppImage --appimage-extract >/dev/null; mv /opt/squashfs-root /opt/bambu; rm -f /tmp/b.AppImage /tmp/rel.json
RUN set -eux; mkdir -p /opt/profile/bambu; \
    if [ -d "/opt/bambu/resources/profiles/BBL/machine" ]; then cp -r /opt/bambu/resources/profiles/BBL /opt/profile/bambu/BBL; \
    else git clone -q --depth 1 --branch "${BAMBU_VERSION}" --filter=blob:none --sparse https://github.com/bambulab/BambuStudio /tmp/s; \
      cd /tmp/s; git sparse-checkout set --no-cone '/resources/profiles/BBL.json' '/resources/profiles/BBL/**/*.json'; \
      cp -r resources/profiles/BBL /opt/profile/bambu/BBL; rm -rf /tmp/s; fi; \
    test -f "/opt/profile/bambu/BBL/machine/Bambu Lab H2S 0.4 nozzle.json"

# Kommandozeilen ohne Bildschirm (virtueller X-Server)
RUN printf '#!/bin/sh\nexport LIBGL_ALWAYS_SOFTWARE=1 HOME="${HOME:-/root}"\nexec xvfb-run -a -s "-screen 0 1280x1024x24" /opt/orca/AppRun "$@"\n' > /usr/local/bin/orca-cli \
 && printf '#!/bin/sh\nexport LIBGL_ALWAYS_SOFTWARE=1 HOME="${HOME:-/root}"\nexec xvfb-run -a -s "-screen 0 1280x1024x24" /opt/bambu/AppRun "$@"\n' > /usr/local/bin/bambu-cli \
 && chmod +x /usr/local/bin/orca-cli /usr/local/bin/bambu-cli

RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir "paho-mqtt>=2.0"

COPY . /srv
WORKDIR /srv
ENV PORT=8102 DATEN=/daten PYTHONUNBUFFERED=1
EXPOSE 8102
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s CMD python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8102/gesund',timeout=3)"
CMD ["/opt/venv/bin/python", "server.py"]
