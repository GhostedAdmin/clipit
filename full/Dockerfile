FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core libglib2.0-0 curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py editor.html ./
COPY assets ./assets
RUN mkdir -p uploads outputs cache assets/models/piper && useradd -m clipit && chown -R clipit /app
USER clipit
ENV PORT=7860 HF_HOME=/app/.cache
EXPOSE 7860
HEALTHCHECK CMD curl -f http://localhost:${PORT}/health || exit 1
CMD ["sh","-c","gunicorn -w 1 --threads 8 --timeout 1800 -b 0.0.0.0:${PORT} app:app"]
