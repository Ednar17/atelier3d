#!/bin/sh
# Atelier 3D — restauration d'une sauvegarde (base + fichiers). À lancer depuis le dossier
# d'installation, site arrêté :
#
#   docker compose stop web
#   docker compose exec sauvegarde sh /scripts/restaurer.sh quotidiennes/2026-12-01_0300 --oui
#   docker compose start web
#
# La base est remplacée par celle de la sauvegarde, le dossier des fichiers aussi. Sans « --oui »,
# le script dit ce qu'il ferait et s'arrête.
set -eu
DEST=${BACKUP_DEST:-/sauvegardes}
SOURCE=${FILES_DIR:-/donnees/fichiers}

[ $# -ge 1 ] || { echo "Indiquez la sauvegarde, par exemple : quotidiennes/2026-12-01_0300" >&2; exit 2; }
dossier="$DEST/$1"
[ -f "$dossier/base.dump" ] && [ -f "$dossier/fichiers.tar.gz" ] || { echo "Sauvegarde incomplète ou introuvable : $dossier" >&2; exit 2; }

if [ "${2:-}" != --oui ]; then
  echo "La base et les fichiers actuels seront REMPLACÉS par ceux de $1."
  echo "Arrêtez d'abord le site (docker compose stop web), puis relancez avec --oui."
  exit 1
fi

pg_restore --clean --if-exists --no-owner --single-transaction -d "$PGDATABASE" "$dossier/base.dump"
rm -rf "${SOURCE:?}"/*
tar -C "$(dirname "$SOURCE")" -xzf "$dossier/fichiers.tar.gz"
echo "Restauration terminée : relancez le site (docker compose start web)."
