# Suivi des candidatures

Tableau de bord privé et API de suivi. Un seul stockage SQLite est partagé entre l'interface et l'API : les modifications visibles sur l'un le deviennent sur l'autre. Le suivi existant est importable via le bouton **Importer JSON**. Il n'est jamais inclus dans Git ni dans l'image Docker.

## Démarrer

Python 3.11+ sans dépendance (ou Docker). Définir hors dépôt :
- `TRACKER_USER` (par défaut `owner`) et `TRACKER_PASSWORD` (mot de passe indépendant, 16 caractères minimum).
- `TRACKER_API_TOKEN` (clé distincte, 32 caractères minimum).
- `TRACKER_DB` (fichier sur un volume persistant ; `/data/tracker.sqlite3` dans le Dockerfile).
- `TRACKER_ORIGIN` (URL HTTPS exacte de l'application en production, sans chemin ni barre finale, par exemple `https://suivi.example.com`).
- `PORT` (Railway le fournit ; 8080 par défaut).

Lancer `python server.py`, ouvrir `http://localhost:8080`, s’authentifier avec l’identifiant et le mot de passe de l’app. N'utilise HTTP que sur localhost ; Railway doit servir l'app en HTTPS. Ne réutilise jamais le mot de passe Google. Un seul service / une seule instance doit utiliser ce volume.

Sur Railway : créer un service depuis le dépôt privé, attacher un volume à `/data`, ajouter les variables, générer un domaine et mettre ce domaine dans `TRACKER_ORIGIN`. Vérifier `/healthz`, puis l'accès authentifié et un redéploiement sans perte des données. Faire des exports JSON réguliers.

## API

Toutes les routes `/api/v1` exigent `Authorization: Bearer $TRACKER_API_TOKEN`. L'identifiant de l'interface ne fonctionne pas sur l'API ; le jeton ne donne pas accès à l'interface. Aucune route n'envoie des candidatures ou des emails.

- `GET /api/v1/tracker` : exporter le suivi complet.
- `PUT /api/v1/tracker` : importer/remplacer le suivi. L'historique généré par l'application est préservé.
- `GET /api/v1/{offres,contacts,messages,documents,journal}` : lister.
- `GET /api/v1/{collection}/{id}` : consulter un élément.
- `POST /api/v1/{collection}` : créer un élément (fournir un `id` stable pour détecter les doublons).
- `PATCH /api/v1/{collection}/{id}` : modifier seulement les champs fournis.

Pour chaque écriture, fournir `Content-Type: application/json` et le dernier `If-Match` (ETag d'une lecture). Si l'API renvoie 409, relire avant de refaire l'action. Chaque changement accepté est attribué au Dot ou à Hamza selon le canal d'écriture. L'historique des candidatures et les preuves restent dans le champ `journal` : pour un dépôt, consigner le canal, la date, la confirmation, le message exact et la version du CV. Un brouillon n'est pas un dépôt.

Les raisons d'une recommandation sont des résumés factuels (`pertinence`, `prochaine_etape`), pas des notes privées. N'ajouter ni mot de passe, ni jeton, ni CV confidentiel interne à ces champs.

## Bibliothèque de CV

Les versions sont regroupées par famille et les PDF identiques (SHA-256) ne sont stockés qu’une fois. Un CV préparé pour une offre n’est pas considéré comme envoyé. Un envoi confirmé pointe vers l’identifiant du PDF exact, avec un canal, une date et une confirmation facultative.

- `GET /api/v1/cvs` : métadonnées des versions. `GET /api/v1/cvs/{id}/pdf` : PDF authentifié.
- `POST /api/v1/cvs` : fournir `famille`, `titre`, `description`, `nom_fichier`, `pdf_base64` et, facultativement, `version` (par exemple pour enregistrer une V9 existante). Limite de 3 Mio par PDF et 64 Mio par bibliothèque.
- `PATCH /api/v1/cvs/{id}` : modifier le titre ou la description, jamais les octets ni le numéro d’une version.
- `PATCH /api/v1/offres/{id}` avec `cv_prepare_id` : sélectionner une version existante sans déclarer d’envoi.
- `POST /api/v1/envois_cv` : consigner un envoi réellement effectué en renseignant `offre_id`, `cv_id`, `canal`, `date` (AAAA-MM-JJ) et, si disponible, `preuve`. `GET /api/v1/envois_cv` les liste.
- Les PDF sont sauvegardés dans SQLite sur le volume privé. L’export JSON contient seulement leurs métadonnées et les liens logiques ; il ne remplace pas une sauvegarde du volume. Importer un JSON de suivi ne remplace pas les CV ni leurs envois.

## Fiche pour l’appel

Chaque offre peut contenir un objet `fiche_appel` : `resume`, `missions`, `profil`, `pitch`, `questions`, `source_url` et, si une source a été vérifiée, `verifie_le`. La fiche est éditable dans le dossier et par `PATCH /api/v1/offres/{id}`.
