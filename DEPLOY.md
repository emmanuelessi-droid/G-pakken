# Maison Pakken — Deploiement

## 1. Acces local (Windows)

```cmd
run.bat
```

ou manuellement :

```cmd
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

- API + web admin : **http://127.0.0.1:8080**
- App mobile (Expo) : `cd frontend` puis `npx expo start --web` (port 8081)
- Sur le reseau local (téléphone) : remplacer `LAN_HOST` dans
  `frontend/src/constants/config.js` par l'IP du PC (`ipconfig`).

Docker en local :

```cmd
docker compose up -d
```

---

## 2. Deploiement en ligne (Render + domaine)

L'application est deployed en **deux services** :

| Service | Type | Role |
|---|---|---|
| `maison-pakken-api` | Web Service (Docker ou Python) | API Flask + web admin. **Disque persistant obligatoire.** |
| `maison-pakken-app` | Static Site | App mobile compilee en web (React Native Web). Gratuit. |

Le disque est indispensable : la base est un fichier SQLite et les fichiers
envoyes par les utilisateurs sont stockes sur le meme volume. **Sur le plan
gratuit de Render, aucune donnee ne survit a un redemarrage.**

### Etape 1 — Pousser le backend sur GitHub

Le backend doit etre sur GitHub pour que Render puisse le construire.

```cmd
cd C:\Users\test\Desktop\Codex\2026-04-20-je-veux-une-application-de-gestion
git add -A
git commit -m "Prepare le deploiement Render"
git push origin main
```

### Etape 2 — Creer le service API sur Render

1. [render.com](https://render.com) -> **New** -> **Blueprint**
2. Connecter le depot GitHub du backend
3. Render lit `render.yaml` : le service `maison-pakken-api` est cree avec
   son disque de 1 Go sur `/app/data`
4. Renseigner les variables marquees `sync: false` :
   - `APP_SECRET` — generer avec
     `python -c "import secrets; print(secrets.token_hex(64))"`
   - `ADMIN_PASSWORD`, `SUPERADMIN_PASSWORD`, `PARENT_PASSWORD` — **sinon des
     mots de passe aleatoires sont generes** (il faut alors les lire dans les logs)
5. Leave `BASE_URL` et `ALLOWED_ORIGINS` vides pour l'instant, les remplir apres
   avoir branché le domaine (etape 4)
6. **Deploy**. Le premier build cree la base vierge automatiquement.

> Le plan gratuit de Render ne permet pas de disque : Render affichera une
> erreur sur le blueprint. Passer sur le plan **Starter** (environ 7 $/mois).

### Etape 3 — Pousser le frontend sur GitHub et creer le site statique

```cmd
cd C:\Users\LENOVO\Documents\Codex\2026-06-15\genere-moi-une-application-mobile-qui\frontend
git add -A
git commit -m "App mobile - build web"
git branch -M main
git remote add origin https://github.com/<votre-compte>/<nom-du-repo>.git
git push -u origin main
```

Puis sur Render : **New** -> **Static Site**

| Champ | Valeur |
|---|---|
| Repo | le repo du frontend ci-dessus |
| Branch | `main` |
| Build Command | `npm ci && EXPO_PUBLIC_API_URL=https://api.votre-domaine.ci npx expo export --platform web` |
| Publish Directory | `dist` |
| Environment | Production |

> `EXPO_PUBLIC_API_URL` est remplacee dans le bundle au moment du build.
> Sans elle, l'app chercherait `127.0.0.1:8080` et ne trouverait rien.

### Etape 4 — Brancher le domaine

1. Dans Render, pour chaque service : **Settings** -> **Custom Domains**
   -> ajouter `api.votredomaine.ci` et `app.votredomaine.ci`
2. Render affiche une valeur `CNAME`. Chez votre registrar, ajouter les
   enregistrements DNS :
   - `api` CNAME vers le nom fourni par Render
   - `app` CNAME vers le nom fourni par Render
3. Attendre la propagation (quelques minutes a quelques heures)
4. Retourner sur le service API et renseigner :
   - `BASE_URL=https://api.votredomaine.ci`
   - `ALLOWED_ORIGINS=https://app.votredomaine.ci`
   - `WEBHOOK_SECRET=<une valeur aleatoire>`
5. **Save & Redeploy**

### Etape 5 — Verifier

```cmd
# API
curl -X POST https://api.votredomaine.ci/api/mobile/login ^
  -H "Content-Type: application/json" ^
  -d "{\"username\":\"admin\",\"password\":\"<ADMIN_PASSWORD>}"

# Site web
curl -I https://app.votredomaine.ci
```

Puis ouvrir `https://app.votredomaine.ci` et se connecter.

---

## 3. Variables d'environnement

| Variable | Obligatoire | Role |
|---|---|---|
| `APP_ENV` | oui | `production` active cookies securises, HSTS, CORS strict |
| `APP_SECRET` | oui | Cle de session. Sans elle, sessions invalidees a chaque redemarrage |
| `ADMIN_PASSWORD` | oui | Mot de passe `admin`, cree au premier demarrage |
| `SUPERADMIN_PASSWORD` | oui | Mot de passe `superadmin` |
| `PARENT_PASSWORD` | oui | Mot de passe `parent1` |
| `BASE_URL` | oui | URL publique, utilisee dans les emails |
| `ALLOWED_ORIGINS` | oui | Origines CORS (le site web de l'app) |
| `WEBHOOK_SECRET` | paiements | Signature HMAC des webhooks, sinon refuses |
| `UPLOADS_DIR` | non | Defaut `/app/data/uploads` sur Render |
| `SMTP_*` | non | Envoi d'emails |
| `AI_PROVIDER`, `AI_API_KEY` | non | Fonctions IA |

---

## 4. Sauvegarde

Les donnees tiennent dans le disque `/app/data` :

- `maison_pakken.db` — base SQLite
- `uploads/` — fichiers envoyes

**Sauvegarde a chaud** (sans arreter le service), depuis le dashboard Render
-> *Shell* :

```bash
cp /app/data/maison_pakken.db /app/data/backup_$(date +%Y%m%d).db
```

Pour une sauvegarde automatique, planifier un snapshot du disque
(*Settings* -> *Disks* -> *Snapshot*, si disponible sur le plan choisi).

**Restauration** : arreter le service, remplacer le fichier
`/app/data/maison_pakken.db`, redemarrer.

> Ne pas deplacer la base sur un disque secondaire a chaud : SQLite se
> corrompre si le fichier est copie pendant une ecriture. Utiliser
> `sqlite3 .backup` ou arreter le service.

---

## 5. Notes

- `cloudflared.exe` (a la racine) sert au tunnel de test local, pas au deploiement.
- Le deploiement mobile (App Store / Play Store) n'est pas couvert ici :
  il faut un compte Expo, un bundle EAS et un compte Apple/Google Developer.
  `frontend/app.json` contient encore le bundle Android `com.anonymous.frontend`
  a remplacer avant toute publication.
