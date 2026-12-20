# Stufe 1 läuft immer nativ auf dem Build-Rechner: Bildmodell holen und Merkmalsschicht freilegen
FROM --platform=$BUILDPLATFORM python:3.12-slim AS modell
RUN pip install --no-cache-dir onnx==1.19.1
COPY modell.py .
RUN python modell.py /modelle/mnv2_merkmale.onnx
COPY web.py .
RUN python web.py /modelle

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8093 DB=/daten/schichtlohn.db
WORKDIR /app
# ffmpeg für den Kamerastrom der X1/H2-Drucker (RTSPS)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && pip install --no-cache-dir --no-deps rapidocr_onnxruntime==1.2.3 \
 && python -c "from rapidocr_onnxruntime import RapidOCR; RapidOCR()"
COPY --from=modell /modelle /app/modelle
COPY pruefen.py .
RUN python pruefen.py && rm pruefen.py
COPY app.py kern.py zugang.py drucke.py druckwerte.py rechnungen.py waagen.py preisvergleich.py etikett.py einstellungen.py meldungen.py drucker.py snapmaker.py repetier.py web.py preise.py produktbilder.py mcp.py bambu_fm.py kamera.py platte.py schichtfotos.py live3d.py einmessen.py aktualisieren.py bambushop.py sicherungen.py spoolbruecke.py bambuchip.py bambufarben.py fehlercodes.py fehlercodes_de.json.gz ./
VOLUME /daten
EXPOSE 8093
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8093/')" || exit 1
CMD ["python", "app.py"]
