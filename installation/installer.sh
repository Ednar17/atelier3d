#!/bin/sh
# Atelier 3D — installation sous Linux et macOS.
#
#   sh installer.sh
#
# Le script vérifie Docker, crée vos mots de passe, démarre le site et affiche son adresse.
# Il peut être relancé sans risque : il ne remplace jamais un réglage existant sans demander.
set -eu
cd "$(dirname "$0")"

arret() {
  printf '\nInstallation interrompue : %s\n' "$1" >&2
  exit 1
}

valeur() { [ -f .env ] && sed -n "s/^$1=//p" .env | head -n 1 || true; }

echo "=== Installation d'Atelier 3D ==="

# 1. Docker est-il installé et démarré ?
command -v docker >/dev/null 2>&1 || arret "Docker n'est pas installé. Installez-le (https://docs.docker.com/get-docker/), puis relancez ce script."
docker info >/dev/null 2>&1 || arret "Docker est installé mais pas démarré (ou votre compte n'a pas le droit de l'utiliser)."
docker compose version >/dev/null 2>&1 || arret "Le greffon « docker compose » manque. Installez une version récente de Docker."

# 2. Réglages déjà présents ?
IMAGE="${ATELIER3D_IMAGE:-$(valeur ATELIER3D_IMAGE)}"
IMAGE="${IMAGE:-ghcr.io/ednar17/atelier3d:latest}"
BASE="$(valeur POSTGRES_PASSWORD)"
ADMIN="$(valeur ADMIN_PASSWORD_HASH)"
IDENTIFIANT="${ATELIER3D_ADMIN_USERNAME:-$(valeur ADMIN_USERNAME)}"
IDENTIFIANT="${IDENTIFIANT:-admin}"

# 3. Récupération du logiciel
echo "Téléchargement du logiciel (quelques minutes la première fois)..."
case "$IMAGE" in
  *:local) ;;
  *) docker pull "$IMAGE" || arret "Le logiciel n'a pas pu être téléchargé ($IMAGE). Vérifiez votre connexion Internet." ;;
esac

# 4. Mot de passe de la base de données : créé au hasard, vous n'aurez jamais à le taper.
[ -n "$BASE" ] || BASE="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"

# 5. Mot de passe de l'administration : choisi par vous, jamais enregistré en clair.
# Installation automatisée (sans personne devant l'écran) : la variable d'environnement
# ATELIER3D_ADMIN_PASSWORD fournit le mot de passe ; aucune question n'est alors posée.
demander=oui
remise_a_zero=non
if [ -n "${ATELIER3D_ADMIN_PASSWORD:-}" ]; then
  [ "${#ATELIER3D_ADMIN_PASSWORD}" -ge 12 ] || arret "ATELIER3D_ADMIN_PASSWORD doit faire 12 caractères minimum."
elif [ -n "$ADMIN" ]; then
  printf "Un mot de passe d'administration existe déjà. Le changer ? (o/N) "
  read -r reponse
  case "$reponse" in o|O|y|Y) ;; *) demander=non ;; esac
fi
while [ "$demander" = oui ]; do
  if [ -n "${ATELIER3D_ADMIN_PASSWORD:-}" ]; then
    premier="$ATELIER3D_ADMIN_PASSWORD"
  else
  printf "Identifiant de l'administrateur (Entrée pour « %s ») : " "$IDENTIFIANT"
  read -r saisi
  if [ -n "$saisi" ]; then
    case "$saisi" in
      *[!A-Za-z0-9._@-]*|?|??) echo "Identifiant invalide : 3 à 64 lettres, chiffres, point, tiret ou arobase."; continue ;;
    esac
    IDENTIFIANT="$saisi"
  fi
  printf "Choisissez le mot de passe d'administration (12 caractères minimum, rien ne s'affiche) : "
  stty -echo; read -r premier; stty echo; echo
  if [ "${#premier}" -lt 12 ]; then echo "Trop court : 12 caractères minimum."; continue; fi
  printf "Confirmez-le : "
  stty -echo; read -r second; stty echo; echo
  if [ "$premier" != "$second" ]; then echo "Les deux saisies diffèrent."; continue; fi
  fi
  # Le mot de passe est transmis au logiciel par l'entrée standard, jamais sur la ligne de commande.
  ADMIN="$(printf '%s\n' "$premier" | docker run --rm -i -w /app/backend "$IMAGE" python -c "import sys;from app.admin_auth import hash_password;print(hash_password(sys.stdin.buffer.readline().decode('utf-8-sig').rstrip('\r\n')))")" \
    || arret "Le mot de passe n'a pas pu être enregistré."
  premier=; second=
  remise_a_zero=oui
  demander=non
done

# 6. Nom de domaine (facultatif) : s'il est donné, un proxy HTTPS (Caddy) obtient seul le certificat
# et le site n'est plus joignable que par lui. Sans réponse, le site reste local, comme avant.
# Installation automatisée : ATELIER3D_DOMAIN (vide = site local), aucune question.
DOMAINE="$(valeur DOMAIN)"
if [ -n "${ATELIER3D_DOMAIN+x}" ]; then
  DOMAINE="$ATELIER3D_DOMAIN"
elif [ -z "${ATELIER3D_ADMIN_PASSWORD:-}" ]; then
  while true; do
    printf "Nom de domaine pour ouvrir le site sur Internet en HTTPS (Entrée pour « %s », « aucun » pour un site local) : " "${DOMAINE:-aucun}"
    read -r saisi
    case "$saisi" in
      "") break ;;
      aucun) DOMAINE=""; break ;;
      *.*) case "$saisi" in *[!A-Za-z0-9.-]*) echo "Nom de domaine invalide (ex. : atelier.mondomaine.fr)." ;; *) DOMAINE="$saisi"; break ;; esac ;;
      *) echo "Nom de domaine invalide (ex. : atelier.mondomaine.fr)." ;;
    esac
  done
fi
mkdir -p sauvegardes                     # sauvegardes automatiques de chaque nuit (voir LISEZMOI.md)

# 7. Écriture des réglages (fichier .env, à ne jamais partager)
filtre='^POSTGRES_PASSWORD=\|^ADMIN_PASSWORD_HASH=\|^ADMIN_USERNAME=\|^DOMAIN=\|^COMPOSE_FILE=\|^COMPOSE_PATH_SEPARATOR='
[ -z "$DOMAINE" ] || filtre="$filtre\\|^PUBLIC_URL="
autres="$( [ -f .env ] && grep -v '^#' .env | grep -v "$filtre" || true )"
umask 077
{
  echo "# Réglages d'Atelier 3D, créés par installer.sh. Ne partagez jamais ce fichier."
  echo "ADMIN_PASSWORD_HASH=$ADMIN"
  echo "ADMIN_USERNAME=$IDENTIFIANT"
  echo "POSTGRES_PASSWORD=$BASE"
  if [ -n "$DOMAINE" ]; then
    echo "DOMAIN=$DOMAINE"
    echo "PUBLIC_URL=https://$DOMAINE"
    echo "COMPOSE_PATH_SEPARATOR=:"
    echo "COMPOSE_FILE=docker-compose.yml:docker-compose.https.yml"
  fi
  [ -z "$autres" ] || printf '%s\n' "$autres"
} > .env

# 8. Démarrage
echo "Démarrage du site..."
docker compose up -d --wait || arret "Le site n'a pas démarré. Lancez « docker compose logs web » dans ce dossier pour voir pourquoi."

# Identifiants (re)choisis ici : ils remplacent ceux qui auraient été changés depuis l'écran « Compte ».
# C'est aussi la réponse à un mot de passe oublié.
[ "$remise_a_zero" = non ] || docker compose exec -T db psql -q -U atelier3d -d atelier3d -c "DELETE FROM admin_account" >/dev/null 2>&1 || true

PORT="$(valeur PORT)"; PORT="${PORT:-8000}"
ADRESSE="http://localhost:$PORT"
[ -z "$DOMAINE" ] || ADRESSE="https://$DOMAINE"
cat <<FIN

Atelier 3D est installé et démarré.
  Le site           : $ADRESSE
  L'administration  : $ADRESSE/admin
  Sauvegardes       : chaque nuit dans le dossier « sauvegardes » (7 quotidiennes, 4 hebdomadaires)
  Identifiant       : $IDENTIFIANT (modifiable ensuite dans l'onglet Compte)

Il redémarre tout seul avec la machine (tant que Docker se lance au démarrage).
Pour l'arrêter : docker compose down     Pour le mettre à jour : relancez ce script.
FIN
