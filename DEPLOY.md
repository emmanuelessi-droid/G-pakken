# Maison Pakken - Deploiement

## Acces Local (Windows)

### Methode 1: Double-clic
```
run.bat
```

### Methode 2: Manuel
```cmd
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

L'application est accessible sur: **http://127.0.0.1:8000**

### Methode 3: Docker
```cmd
docker compose up -d
```

---

## Acces Local (Linux/Mac)

```bash
chmod +x deploy.sh
./deploy.sh
```

Ou avec Docker:
```bash
docker compose up -d
```

---

## Rendu Accessible sur le Reseau Local

Pour que d'autres appareils sur votre WiFi/reseau local accedent a l'application:

### 1. Trouver votre IP locale
**Windows:**
```cmd
ipconfig
```
Cherchez l'adresse IPv4 (ex: `192.168.1.100`)

**Linux/Mac:**
```bash
ip addr    # ou: ifconfig
```

### 2. Lancer l'application
L'application ecoute deja sur `0.0.0.0`, donc elle est accessible depuis le reseau:
```
http://192.168.1.100:8000
```

### 3. Autoriser le port dans le pare-feu (Windows)
```cmd
netsh advfirewall firewall add rule name="Maison Pakken" dir=in action=allow protocol=TCP localport=8000
```

---

## Deploiement en Ligne (Cloud)

### Option 1: Render (Gratuit)

1. Creez un compte sur [render.com](https://render.com)
2. Poussez votre code sur GitHub
3. Sur Render, creez un **Web Service**
4. Connectez votre repo GitHub
5. Configuration:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python app.py`
   - **Environment Variable:** `APP_SECRET` (valeur aleatoire longue)
6. Deployez

### Option 2: Railway (Gratuit avec credit)

1. Creez un compte sur [railway.app](https://railway.app)
2. Connectez votre repo GitHub
3. Railway detecte automatiquement Python
4. Ajoutez la variable `APP_SECRET`
5. Deployez

### Option 3: Docker sur n'importe quel serveur

```bash
docker build -t maison-pakken .
docker run -d -p 8000:8000 \
  -e APP_SECRET=votre-clef-secrete \
  -v /data:/app/data \
  -v /uploads:/app/static/uploads \
  maison-pakken
```

### Option 4: Heroku

```bash
heroku create maison-pakken
heroku config:set APP_SECRET=votre-clef-secrete
git push heroku main
```

### Option 5: VPS (Ubuntu)

```bash
# Sur votre VPS
sudo apt update
sudo apt install -y docker.io docker-compose
git clone https://github.com/votre-repo/maison-pakken.git
cd maison-pakken

# Configurer
cp .env.example .env
nano .env  # Modifiez APP_SECRET

# Lancer
docker compose up -d

# Reverse proxy avec Nginx (optionnel)
sudo apt install -y nginx
# Configurez /etc/nginx/sites-available/maison-pakken
```

---

## Configuration de l'Application

### Variables d'environnement

| Variable | Description | Defaut |
|----------|-------------|--------|
| `APP_HOST` | Adresse d'ecoute | `0.0.0.0` |
| `APP_PORT` | Port d'ecoute | `8000` |
| `APP_SECRET` | Clef de session | `maison-pakken-secret-dev` |

### IMPORTANT: Production

En production, **changez toujours** `APP_SECRET` avec une valeur aleatoire:

```python
import secrets
print(secrets.token_urlsafe(32))
```

---

## Identifiants par defaut

- **Admin:** `admin` / `admin123`
- **Parents:** Crees par l'administration

---

## Backup de la Base de Donnees

```bash
# Copier la base
cp data/maison_pakken.db backup_$(date +%Y%m%d).db

# Ou avec Docker
docker cp maison-pakken-app-1:/app/data/maison_pakken.db ./backup.db
```
