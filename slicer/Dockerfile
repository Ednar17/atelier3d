# Service de tranchage : PrusaSlicer en ligne de commande + une enveloppe HTTP (service.py).
# Image distincte de celle du site, joignable du seul backend (jamais publiée sur l'hôte).
#
# Version épinglée, téléchargée depuis la source officielle et vérifiée par somme de contrôle.
# L'adresse et l'empreinte SHA-256 de l'AppImage se prennent sur la page des versions officielles
# (https://github.com/prusa3d/PrusaSlicer/releases) : voir « Mettre à jour le moteur de tranchage »
# dans docs/DEVELOPPEMENT.md. La construction échoue tant qu'elles ne sont pas fournies : aucune
# empreinte n'est inventée ici.
#
#   docker build slicer -t atelier3d-tranchage \
#     --build-arg PRUSASLICER_URL=https://github.com/prusa3d/PrusaSlicer/releases/download/... \
#     --build-arg PRUSASLICER_SHA256=<empreinte publiée ou calculée sur le fichier officiel>
#
# Licence du moteur : PrusaSlicer est sous AGPL-3.0. Il reste un programme séparé, appelé par sa ligne
# de commande ; aucun de ses fichiers n'est copié dans le dépôt ni lié au code du site.

# ── Étape 1 : téléchargement vérifié et extraction ─────────────────────────
FROM debian:bookworm-slim AS moteur
ARG PRUSASLICER_URL
ARG PRUSASLICER_SHA256
RUN test -n "$PRUSASLICER_URL" && test -n "$PRUSASLICER_SHA256" \
 || { echo "Renseignez PRUSASLICER_URL et PRUSASLICER_SHA256 (docs/DEVELOPPEMENT.md)." >&2; exit 1; }
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL --proto '=https' "$PRUSASLICER_URL" -o /tmp/PrusaSlicer.AppImage \
 && echo "$PRUSASLICER_SHA256  /tmp/PrusaSlicer.AppImage" | sha256sum -c - \
 && chmod +x /tmp/PrusaSlicer.AppImage \
 && cd /opt && /tmp/PrusaSlicer.AppImage --appimage-extract > /dev/null \
 && mv squashfs-root prusa-slicer && rm /tmp/PrusaSlicer.AppImage

# ── Étape 2 : exécution, sans outil de construction ni de téléchargement ───
FROM debian:bookworm-slim
# Bibliothèques demandées par le binaire de PrusaSlicer même en mode console (il est lié à GTK et
# OpenGL). La variante « older-distros » de l'AppImage 2.8.1 est liée à WebKitGTK 4.0
# (libwebkit2gtk-4.0.so.37, constaté en CI le 1er décembre 2026) : paquet libwebkit2gtk-4.0-37.
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 libgtk-3-0 libgl1 libegl1 libglu1-mesa libdbus-1-3 libwebkit2gtk-4.0-37 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --system --no-create-home --uid 10002 tranchage
COPY --from=moteur /opt/prusa-slicer /opt/prusa-slicer
COPY service.py /app/service.py
USER tranchage
ENV PORT=8200 SLICER_BIN=/opt/prusa-slicer/AppRun SLICER_CONCURRENCY=1 SLICER_TIMEOUT=300 \
    SLICER_MEMORY_MB=1500 SLICER_CPU_SECONDS=600 MAX_FILE_MB=100 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8200
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8200/healthz',timeout=2)"
CMD ["python3", "/app/service.py"]
