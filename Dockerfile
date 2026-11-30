# Image unique : FastAPI sert l'API et le front Angular compilé.
#   docker build -t atelier3d .
#   docker run -p 8000:8000 -e DATABASE_URL=postgresql+psycopg://... -e ALLOWED_HOSTS=mondomaine.fr atelier3d

# ── Étape 1 : compilation du front ─────────────────────────────────────────
FROM node:22-slim AS front
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ── Étape 2 : exécution ────────────────────────────────────────────────────
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/app backend/app
COPY --from=front /src/frontend/dist/frontend/browser frontend/dist/frontend/browser

# Le processus ne tourne pas en root. Il n'écrit que dans /data/fichiers (fichiers 3D des
# commandes), à monter en volume : le reste du système de fichiers peut rester en lecture seule.
RUN useradd --system --no-create-home --uid 10001 atelier \
 && mkdir -p /data/fichiers && chown atelier /data/fichiers && chmod 700 /data/fichiers
USER atelier

ENV PORT=8000 TRUST_PROXY=1 UPLOAD_DIR=/data/fichiers
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz',timeout=2)"

# --proxy-headers : derrière le répartiteur de charge, l'adresse et le protocole du client sont transmis par en-têtes.
CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --app-dir backend --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
