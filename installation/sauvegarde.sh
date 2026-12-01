#!/bin/sh
# Atelier 3D — sauvegarde de la base et des fichiers (fichiers 3D des clients, G-code, photos).
#
# Tourne dans le conteneur « sauvegarde » (image PostgreSQL : pg_dump y est). Chaque nuit à
# BACKUP_HOUR heures (heure du conteneur, UTC par défaut) :
#   /sauvegardes/quotidiennes/AAAA-MM-JJ_HHMM/{base.dump, fichiers.tar.gz}
#   le dimanche, une copie dans /sauvegardes/hebdomadaires/
# On garde KEEP_DAILY quotidiennes (7) et KEEP_WEEKLY hebdomadaires (4). Le résultat (réussite ou
# échec) est écrit dans la table backup_status : l'administration l'affiche (onglet Mise en ligne).
#
#   sh sauvegarde.sh            boucle nocturne (commande du conteneur)
#   sh sauvegarde.sh maintenant une sauvegarde tout de suite
set -u
DEST=${BACKUP_DEST:-/sauvegardes}
SOURCE=${FILES_DIR:-/donnees/fichiers}
KEEP_DAILY=${KEEP_DAILY:-7}
KEEP_WEEKLY=${KEEP_WEEKLY:-4}
HOUR=${BACKUP_HOUR:-3}

# Note le résultat en base. Le message d'erreur passe par une variable psql : jamais assemblé dans le SQL.
noter() {
  printf '%s\n' "INSERT INTO backup_status (id, last_attempt, last_success, last_error) VALUES (1, now(), $1, :'erreur')
    ON CONFLICT (id) DO UPDATE SET last_attempt = EXCLUDED.last_attempt,
      last_success = COALESCE(EXCLUDED.last_success, backup_status.last_success), last_error = EXCLUDED.last_error;" \
    | psql -q -v ON_ERROR_STOP=1 -v erreur="$2" >/dev/null 2>&1 || echo "sauvegarde : état non enregistré en base" >&2
}

# Garde les N plus récentes sauvegardes d'un dossier (les noms sont des dates : l'ordre alphabétique suffit).
elaguer() {
  [ -d "$1" ] || return 0
  ls -1 "$1" | grep -v '\.tmp$' | sort -r | tail -n +"$(($2 + 1))" | while read -r ancienne; do rm -rf "${1:?}/$ancienne"; done
}

une_sauvegarde() {
  horodatage=$(date +%Y-%m-%d_%H%M)
  cible="$DEST/quotidiennes/$horodatage"
  mkdir -p "$cible.tmp" || { noter NULL "dossier de destination inaccessible"; return 1; }
  if ! erreur=$(pg_dump -Fc -f "$cible.tmp/base.dump" 2>&1); then
    rm -rf "$cible.tmp"; noter NULL "base : $(printf '%s' "$erreur" | tail -n 1 | cut -c1-300)"; return 1
  fi
  if ! erreur=$(tar -C "$(dirname "$SOURCE")" -czf "$cible.tmp/fichiers.tar.gz" "$(basename "$SOURCE")" 2>&1); then
    rm -rf "$cible.tmp"; noter NULL "fichiers : $(printf '%s' "$erreur" | tail -n 1 | cut -c1-300)"; return 1
  fi
  mv "$cible.tmp" "$cible"                                  # complète, ou absente : jamais à moitié
  if [ "$(date +%u)" = 7 ]; then
    mkdir -p "$DEST/hebdomadaires" && cp -r "$cible" "$DEST/hebdomadaires/$horodatage"
  fi
  elaguer "$DEST/quotidiennes" "$KEEP_DAILY"
  elaguer "$DEST/hebdomadaires" "$KEEP_WEEKLY"
  noter "now()" ""
  echo "sauvegarde : $cible"
}

if [ "${1:-}" = maintenant ]; then
  une_sauvegarde
  exit $?
fi

while true; do
  maintenant=$(date +%s)
  prochaine=$(date -d "$(date +%Y-%m-%d) $HOUR:00" +%s)
  [ "$prochaine" -gt "$maintenant" ] || prochaine=$((prochaine + 86400))
  sleep $((prochaine - maintenant))
  une_sauvegarde || true
done
