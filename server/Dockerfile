FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY src ./src
COPY public ./public
COPY shared ./shared
COPY index.html index.web.jsx index.js app.json vite.config.js ./
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TAVOMI_FILES_DIR=/data/uploads
RUN apt-get update && apt-get install -y --no-install-recommends antiword tesseract-ocr tesseract-ocr-hin tesseract-ocr-tam && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt
COPY server ./server
COPY shared ./shared
COPY --from=web /web/dist ./dist
RUN useradd -u 10001 -m tavomi && mkdir -p /data/uploads && chown -R tavomi:tavomi /data
USER tavomi
EXPOSE 8765
CMD ["uvicorn","server.app:app","--host","0.0.0.0","--port","8765"]
