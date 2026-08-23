# LiteDL — Téléchargeur de vidéos

LiteDL est une application web Django qui récupère les métadonnées d’une vidéo YouTube avec **yt-dlp**, propose des formats compatibles, puis sert le fichier téléchargé depuis le serveur. Le projet est destiné à des contenus que l’utilisateur est autorisé à télécharger.

## Fonctionnalités

LiteDL accepte les URL YouTube individuelles (`watch`, `youtu.be`, `shorts`, `embed` et `v`), rejette les autres domaines et les playlists, affiche les métadonnées disponibles, permet de choisir un format vidéo ou audio, conserve l’historique des utilisateurs authentifiés et applique des limites quotidiennes et mensuelles. Les fichiers enregistrés sont conservés sous `MEDIA_ROOT/downloads`, tandis que les chemins stockés en base restent relatifs à `MEDIA_ROOT`.

## Prérequis

Le projet nécessite **Python 3.10 ou supérieur**, `pip`, un navigateur moderne et **FFmpeg/FFprobe** si la conversion audio MP3 ou la fusion d’un flux vidéo et audio est utilisée. yt-dlp recommande également un moteur JavaScript compatible pour la prise en charge complète de YouTube ; consultez sa documentation officielle selon l’environnement de déploiement.

## Installation locale

```bash
git clone https://github.com/lionellite/LiteDL.git
cd LiteDL
python -m venv .venv
source .venv/bin/activate       # Linux/macOS
# .venv\Scripts\activate      # Windows
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

Ouvrez ensuite <http://127.0.0.1:8000/>. Pour activer les comptes, utilisez le formulaire d’inscription fourni ou créez un compte d’administration avec `python manage.py createsuperuser`.

## Configuration

Les valeurs sensibles et dépendantes de l’environnement ne doivent pas être écrites dans le code. Copiez `.env.example`, générez une clé secrète aléatoire en production et définissez au minimum `SECRET_KEY`, `DEBUG=False`, `ALLOWED_HOSTS` et, si nécessaire, `DATABASE_URL` et `CSRF_TRUSTED_ORIGINS`.

```dotenv
SECRET_KEY=une-valeur-longue-et-aleatoire
DEBUG=False
ALLOWED_HOSTS=example.com,www.example.com
CSRF_TRUSTED_ORIGINS=https://example.com
DATABASE_URL=postgres://user:password@host:5432/litedl
SITE_URL=https://example.com
SECURE_SSL_REDIRECT=True
ASYNC_DOWNLOADS=True
DOWNLOAD_WORKER_POLL_INTERVAL=5
```

En développement, l’absence de `SECRET_KEY` reste tolérée uniquement lorsque `DEBUG=True`, avec une clé locale explicitement non destinée à la production. Le fichier `.env`, la base SQLite locale, les logs, les médias et les environnements virtuels sont exclus de Git.

## Tests et contrôles

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
black --check LiteDL downloader
isort --check-only LiteDL downloader
```

Les tests couvrent la validation des URL, la normalisation des métadonnées yt-dlp, les quotas et la protection contre la suppression d’un fichier situé hors de `MEDIA_ROOT`.

## Téléchargements asynchrones

Pour éviter de bloquer une requête HTTP pendant un téléchargement volumineux, activez `ASYNC_DOWNLOADS=True`. Le formulaire crée alors un job en base et redirige vers une page de suivi. Un processus séparé doit exécuter le worker :

```bash
python manage.py process_downloads
```

Pour une exécution périodique supervisée, utilisez `python manage.py process_downloads --once` avec cron, systemd ou un ordonnanceur équivalent. Le worker reprend les jobs restés en cours depuis plus d’une heure et libère la réservation de quota lorsqu’un job échoue. Ce mécanisme est volontairement sans broker externe; pour plusieurs instances applicatives, un stockage objet et une file dédiée sont recommandés.

## Déploiement

Avant un déploiement, installez les dépendances dans un environnement de production, rendez disponibles `ffmpeg` et `ffprobe`, appliquez les migrations et collectez les fichiers statiques :

```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
gunicorn LiteDL.wsgi:application
# Dans un second processus lorsque ASYNC_DOWNLOADS=True :
python manage.py process_downloads
```

Utilisez PostgreSQL ou une base managée en production, un serveur HTTPS et un service de stockage adapté aux fichiers téléchargés. Les fichiers de `MEDIA_ROOT` sont des données non fiables : le serveur frontal ne doit jamais tenter d’exécuter leur contenu.

## Structure principale

```text
LiteDL/
├── LiteDL/                         # Configuration Django et vues principales
├── downloader/                     # Modèles, routes, migrations et templates
│   ├── migrations/
│   ├── templates/downloader/
│   ├── models.py
│   ├── tests.py
│   └── urls.py
├── static/                         # CSS et JavaScript
├── templates/                      # Gabarit commun et pages statiques
├── .env.example                    # Configuration non sensible de référence
├── manage.py
└── requirements.txt
```

## Licence et responsabilité

Vérifiez la licence et les conditions d’utilisation applicables à chaque contenu avant tout téléchargement. Le projet ne doit pas être utilisé pour contourner des restrictions d’accès ou redistribuer du contenu protégé sans autorisation. La licence du dépôt doit être ajoutée ou confirmée explicitement avant une distribution publique.
