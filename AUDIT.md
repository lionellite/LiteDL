# Audit et amélioration de LiteDL

**Dépôt audité :** [`lionellite/LiteDL`](https://github.com/lionellite/LiteDL)  
**Périmètre :** application Django, intégration de téléchargement, sécurité, routes, templates, dépendances, données locales et tests.  
**Auteur :** Manus AI  
**Date :** 23 août 2026

## Synthèse

Le dépôt était une base Django incomplète dont le flux réellement routé ne correspondait pas aux templates présents. Le code utilisait `pytube` alors que le projet était décrit comme un téléchargeur yt-dlp, comportait au moins deux erreurs d’exécution immédiates dans le téléchargement (`os` et `slugify` non importés), ne possédait aucun test automatisé et versionnait des artefacts locaux sensibles ou volumineux, notamment `.env`, `db.sqlite3`, des journaux, des caches Python et des environnements virtuels.

La correction livrée remplace le flux de récupération et de téléchargement par l’API Python de yt-dlp, valide strictement les URL YouTube individuelles, limite les formats affichés et les fichiers produits, sécurise les chemins locaux, rend les quotas atomiques et réversibles, aligne le routage avec les templates, ajoute les parcours d’authentification et d’historique, propose un worker DB-backed pour les téléchargements asynchrones, documente le déploiement et ajoute douze tests ciblés. Les recommandations de production de Django insistent notamment sur la protection de `SECRET_KEY`, la désactivation de `DEBUG`, l’usage d’un serveur adapté et la vérification `check --deploy` [1]. La documentation officielle de yt-dlp confirme son API d’intégration Python et recommande FFmpeg/FFprobe pour la fusion et le post-traitement [2].

## Constats priorisés

| Priorité | Constat | Impact | État |
|---|---|---|---|
| Critique | Une clé secrète et `DEBUG=True` étaient codés dans `settings.py`; `.env` était également suivi par Git. | Exposition potentielle de sessions, d’informations de configuration et de traces détaillées. | Corrigé dans le code; rotation de la clé à effectuer côté hébergeur si la clé historique a été utilisée. |
| Critique | Le dépôt suivait `.env`, la base SQLite, les logs, des caches et des environnements virtuels. | Fuite de données locales, dépôts surdimensionnés et risque de publier des secrets ou données utilisateurs. | Retiré de l’index Git local et bloqué par `.gitignore`. |
| Critique | Le téléchargement appelait `os` et `slugify` sans les importer. | Le flux de téléchargement échouait au moment de produire le fichier. | Corrigé. |
| Élevée | Le code effectif utilisait `pytube`, tandis que `requirements.txt` et la description du produit ne fournissaient pas un flux yt-dlp cohérent. | Fragilité face aux changements de plateforme et comportement différent de la promesse du projet. | Remplacé par yt-dlp avec `noplaylist`, sélection de formats et limite de taille. |
| Élevée | La suppression utilisait directement le chemin stocké en base, sans le borner à `MEDIA_ROOT`. | Un chemin altéré pouvait viser un fichier extérieur au répertoire de médias. | Corrigé par stockage relatif et résolution confinée à `MEDIA_ROOT`. |
| Élevée | La vérification et l’incrément des quotas n’étaient pas atomiques. | Des requêtes concurrentes pouvaient dépasser les limites. | Corrigé avec transaction et verrouillage de ligne. |
| Élevée | Le template réellement rendu, les champs POST et les routes ne correspondaient pas entre eux; plusieurs templates référencés manquaient. | Interface inutilisable ou erreurs de résolution d’URL et de template. | Corrigé avec un template unique aligné, routes d’historique et templates d’authentification. |
| Moyenne | Aucun test n’existait. | Régressions non détectées sur l’URL, les quotas et la gestion des fichiers. | Douze tests ajoutés. |

## Modifications appliquées

### Téléchargement et validation

`LiteDL/views.py` utilise désormais `yt_dlp.YoutubeDL`. L’URL est analysée avec `urlparse`, limitée aux hôtes YouTube autorisés et vérifiée avec un identifiant de onze caractères au format YouTube. Les playlists, domaines tiers, schémas non HTTP(S), chemins ambigus et paramètres invalides sont refusés avant l’appel réseau.

Les métadonnées sont normalisées en un petit objet destiné au template. Les identifiants de format soumis par le client sont comparés aux formats effectivement annoncés pour le type demandé. Les sorties sont créées sous `MEDIA_ROOT/downloads`, avec un nom dérivé du titre et de l’identifiant vidéo, `restrictfilenames=True`, `noplaylist=True` et une limite de 100 Mo. La conversion MP3 conserve une dépendance explicite à FFmpeg/FFprobe, qui doit être installée sur l’hôte de production.

### Sécurité des fichiers et des données

Les chemins enregistrés dans `Download.file_path` sont désormais relatifs à `MEDIA_ROOT`. La suppression résout le chemin puis vérifie que son parent est bien le répertoire de médias avant toute opération. Le fichier n’est jamais servi à partir d’un chemin fourni directement par le navigateur.

Les réglages lisent `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL` et les paramètres HTTPS depuis l’environnement. Une clé de développement n’est tolérée qu’avec `DEBUG=True`; une clé de production doit être longue, aléatoire et renouvelée si elle a déjà été exposée. Les paramètres de cookies, de politique de référent, de type de contenu et de redirection HTTPS sont explicités.

### Quotas et historique

La réservation d’un quota utilise `transaction.atomic()` et `select_for_update()` afin de sérialiser les compteurs par utilisateur. La réservation ne survient qu’après validation de l’URL et du format. L’historique enregistre un chemin relatif, la taille du fichier et un user-agent borné à 1000 caractères; des index facilitent les requêtes par utilisateur et par vidéo.

### Interface et routage

Le template d’accueil affiche les métadonnées, les formats vidéo et audio, et poste explicitement `action`, `url`, `format_id` et `download_type`. Les pages d’historique, de détail, de connexion et d’inscription ont été ajoutées. Les routes `history/`, `history/<uuid>/` et `history/<uuid>/delete/` sont protégées par authentification; la suppression est en POST et bénéficie de la protection CSRF du formulaire.

### Dépendances et hygiène du dépôt

`pytube` et la dépendance inutilisée `python-decouple` ont été retirés au profit de `yt-dlp`, de `django-crispy-forms` réellement importé, de `crispy-bootstrap5` et de `gunicorn`. `.gitignore`, `.env.example`, `pyproject.toml` et une migration de schéma ont été ajoutés. Les fichiers locaux déjà suivis ont été retirés de l’index local; cette opération doit être poussée dans une branche ou une pull request avant d’être visible sur GitHub.

## Vérifications exécutées

| Vérification | Résultat |
|---|---|
| `manage.py check` | Réussi, aucune erreur. |
| `manage.py check --deploy` avec paramètres de production de test | Réussi, aucune alerte. |
| `manage.py makemigrations --check --dry-run` | Réussi, aucune migration implicite. |
| `manage.py test --noinput` | Réussi, **12 tests** exécutés. |
| Black sur les fichiers modifiés | Réussi. |
| isort sur les fichiers modifiés | Réussi avec le profil Black. |
| Compilation Python de `LiteDL` et `downloader` | Réussie. |
| `git diff --check` | Réussi, aucune erreur d’espaces blancs. |

Le contrôle de déploiement lancé avec une clé courte et `SECURE_SSL_REDIRECT=False` produit naturellement les avertissements de sécurité correspondants; le même contrôle avec une clé longue, HTTPS activé et des hôtes configurés ne produit aucune alerte.

## Points restant à traiter avant production

Le mode asynchrone DB-backed réserve le quota à la création du job, le libère si le worker échoue et le marque comme consommé seulement lorsqu’un `Download` final est créé. Le mode synchrone conserve le même comportement de compensation en cas d’échec.

Pour plusieurs instances applicatives ou un trafic important, il faudra encore remplacer la file basée sur la base relationnelle par une file dédiée et déplacer les fichiers vers un stockage objet avec URL temporaire. Le serveur frontal doit servir les médias comme données non fiables et ne jamais tenter d’exécuter leur contenu, conformément aux recommandations de déploiement Django [1].

Enfin, toute clé secrète ayant pu exister dans l’historique Git doit être considérée comme compromise et tournée côté fournisseur. Le retrait de `.env` du dernier état local n’efface pas automatiquement les anciennes valeurs des commits déjà publiés; un nettoyage d’historique avec l’outil de gestion de secrets du fournisseur peut être nécessaire.

## Références

[1]: https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/ — Django, « Deployment checklist ».

[2]: https://github.com/yt-dlp/yt-dlp — yt-dlp, documentation officielle et intégration Python.
