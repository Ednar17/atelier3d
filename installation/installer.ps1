# Atelier 3D — installation sous Windows.
#
#   Clic droit sur ce fichier > « Exécuter avec PowerShell »
#   ou, dans un terminal ouvert dans ce dossier :   powershell -ExecutionPolicy Bypass -File installer.ps1
#
# Le script vérifie Docker, crée vos mots de passe, démarre le site et affiche son adresse.
# Il peut être relancé sans risque : il ne remplace jamais un réglage existant sans demander.
$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

function Stop-Install([string]$message) {
    Write-Host ''
    Write-Host "Installation interrompue : $message" -ForegroundColor Red
    if ($Host.Name -eq 'ConsoleHost' -and -not $env:ATELIER3D_ADMIN_PASSWORD) { Read-Host 'Appuyez sur Entrée pour fermer' | Out-Null }
    exit 1
}

function Read-Secret([string]$prompt) {
    $secure = Read-Host -Prompt $prompt -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}

Write-Host '=== Installation d''Atelier 3D ===' -ForegroundColor Cyan

# 1. Docker est-il installé et démarré ?
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Stop-Install 'Docker n''est pas installé. Installez Docker Desktop (https://www.docker.com/products/docker-desktop/), démarrez-le, puis relancez ce script.'
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { Stop-Install 'Docker est installé mais pas démarré. Ouvrez Docker Desktop, attendez qu''il soit prêt, puis relancez ce script.' }

# 2. Réglages déjà présents ?
$settings = @{}
if (Test-Path .env) {
    Get-Content .env | Where-Object { $_ -match '^\s*([A-Z0-9_]+)=(.*)$' } | ForEach-Object { $settings[$Matches[1]] = $Matches[2] }
}
$image = if ($env:ATELIER3D_IMAGE) { $env:ATELIER3D_IMAGE } elseif ($settings['ATELIER3D_IMAGE']) { $settings['ATELIER3D_IMAGE'] } else { 'ghcr.io/ednar17/atelier3d:latest' }

# 3. Récupération du logiciel
Write-Host 'Téléchargement du logiciel (quelques minutes la première fois)...'
if ($image -notmatch ':local$') {
    docker pull $image
    if ($LASTEXITCODE -ne 0) { Stop-Install "Le logiciel n'a pas pu être téléchargé ($image). Vérifiez votre connexion Internet." }
}

# 4. Mot de passe de la base de données : créé au hasard, vous n'aurez jamais à le taper.
if (-not $settings['POSTGRES_PASSWORD']) {
    $bytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $settings['POSTGRES_PASSWORD'] = -join ($bytes | ForEach-Object { $_.ToString('x2') })
}

# 5. Mot de passe de l'administration : choisi par vous, jamais enregistré en clair.
# Installation automatisée (sans personne devant l'écran) : la variable d'environnement
# ATELIER3D_ADMIN_PASSWORD fournit le mot de passe ; aucune question n'est alors posée.
$unattended = [bool]$env:ATELIER3D_ADMIN_PASSWORD
$reset = $false
$ask = $unattended -or -not $settings['ADMIN_PASSWORD_HASH']
if (-not $ask) {
    $ask = (Read-Host 'Un mot de passe d''administration existe déjà. Le changer ? (o/N)') -match '^[oOyY]'
}
while ($ask) {
    if ($unattended) {
        if ($env:ATELIER3D_ADMIN_USERNAME) { $settings['ADMIN_USERNAME'] = $env:ATELIER3D_ADMIN_USERNAME }
        $first = $env:ATELIER3D_ADMIN_PASSWORD
        if ($first.Length -lt 12) { Stop-Install 'ATELIER3D_ADMIN_PASSWORD doit faire 12 caractères minimum.' }
    } else {
        $proposed = if ($settings['ADMIN_USERNAME']) { $settings['ADMIN_USERNAME'] } else { 'admin' }
        $typed = (Read-Host "Identifiant de l'administrateur (Entrée pour « $proposed »)").Trim()
        if ($typed -and $typed -notmatch '^[A-Za-z0-9._@-]{3,64}$') { Write-Host 'Identifiant invalide : 3 à 64 lettres, chiffres, point, tiret ou arobase.' -ForegroundColor Yellow; continue }
        $settings['ADMIN_USERNAME'] = if ($typed) { $typed } else { $proposed }
        $first = Read-Secret 'Choisissez le mot de passe d''administration (12 caractères minimum, rien ne s''affiche)'
        if ($first.Length -lt 12) { Write-Host 'Trop court : 12 caractères minimum.' -ForegroundColor Yellow; continue }
        if ($first -cne (Read-Secret 'Confirmez-le')) { Write-Host 'Les deux saisies diffèrent.' -ForegroundColor Yellow; continue }
    }
    # Le mot de passe est transmis au logiciel par l'entrée standard, jamais sur la ligne de commande.
    # Encodage sans marque d'ordre d'octets : sinon PowerShell en glisse une devant le mot de passe.
    $OutputEncoding = New-Object Text.UTF8Encoding $false
    $hash = $first | docker run --rm -i -w /app/backend $image python -c "import sys;from app.admin_auth import hash_password;print(hash_password(sys.stdin.buffer.readline().decode('utf-8-sig').rstrip('\r\n')))"
    $first = $null
    if ($LASTEXITCODE -ne 0 -or "$hash" -notmatch '^scrypt:') { Stop-Install 'Le mot de passe n''a pas pu être enregistré.' }
    $settings['ADMIN_PASSWORD_HASH'] = "$hash".Trim()
    $reset = $true
    $ask = $false
}

# 6. Nom de domaine (facultatif) : s'il est donné, un proxy HTTPS (Caddy) obtient seul le certificat
# et le site n'est plus joignable que par lui. Sans réponse, le site reste local, comme avant.
# Installation automatisée : ATELIER3D_DOMAIN (vide = site local), aucune question.
$domain = $settings['DOMAIN']
if (Test-Path Env:ATELIER3D_DOMAIN) {
    $domain = $env:ATELIER3D_DOMAIN
} elseif (-not $unattended) {
    while ($true) {
        $shown = if ($domain) { $domain } else { 'aucun' }
        $typed = (Read-Host "Nom de domaine pour ouvrir le site sur Internet en HTTPS (Entrée pour « $shown », « aucun » pour un site local)").Trim()
        if (-not $typed) { break }
        if ($typed -eq 'aucun') { $domain = ''; break }
        if ($typed -match '^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$') { $domain = $typed; break }
        Write-Host 'Nom de domaine invalide (ex. : atelier.mondomaine.fr).' -ForegroundColor Yellow
    }
}
foreach ($key in 'DOMAIN', 'COMPOSE_FILE', 'COMPOSE_PATH_SEPARATOR') { $settings.Remove($key) }
if ($domain) {
    $settings['DOMAIN'] = $domain
    $settings['PUBLIC_URL'] = "https://$domain"
    $settings['COMPOSE_PATH_SEPARATOR'] = ':'
    $settings['COMPOSE_FILE'] = 'docker-compose.yml:docker-compose.https.yml'
}
New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'sauvegardes') | Out-Null   # sauvegardes de chaque nuit

# 7. Écriture des réglages (fichier .env, à ne jamais partager)
$lines = @('# Réglages d''Atelier 3D, créés par installer.ps1. Ne partagez jamais ce fichier.')
foreach ($key in ($settings.Keys | Sort-Object)) { $lines += "$key=$($settings[$key])" }
[IO.File]::WriteAllLines((Join-Path $PSScriptRoot '.env'), $lines, (New-Object Text.UTF8Encoding $false))

# 8. Démarrage
Write-Host 'Démarrage du site...'
docker compose up -d --wait
if ($LASTEXITCODE -ne 0) { Stop-Install 'Le site n''a pas démarré. Lancez « docker compose logs web » dans ce dossier pour voir pourquoi.' }

# Identifiants (re)choisis ici : ils remplacent ceux qui auraient été changés depuis l'écran « Compte ».
# C'est aussi la réponse à un mot de passe oublié.
if ($reset) { docker compose exec -T db psql -q -U atelier3d -d atelier3d -c "DELETE FROM admin_account" *> $null }

$port = if ($settings['PORT']) { $settings['PORT'] } else { '8000' }
$address = if ($domain) { "https://$domain" } else { "http://localhost:$port" }
Write-Host ''
Write-Host 'Atelier 3D est installé et démarré.' -ForegroundColor Green
Write-Host "  Le site           : $address"
Write-Host "  L'administration  : $address/admin"
Write-Host '  Sauvegardes       : chaque nuit dans le dossier « sauvegardes » (7 quotidiennes, 4 hebdomadaires)'
$login = if ($settings['ADMIN_USERNAME']) { $settings['ADMIN_USERNAME'] } else { 'admin' }
Write-Host "  Identifiant       : $login (modifiable ensuite dans l'onglet Compte)"
Write-Host ''
Write-Host 'Il redémarre tout seul avec l''ordinateur (tant que Docker Desktop se lance au démarrage).'
Write-Host 'Pour l''arrêter : docker compose down     Pour le mettre à jour : relancez ce script.'
if ($Host.Name -eq 'ConsoleHost' -and -not $unattended) { Read-Host 'Appuyez sur Entrée pour fermer' | Out-Null }
