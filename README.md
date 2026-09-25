# Maison Pakken

Application web de gestion scolaire pour `Maison Pakken` avec:

- authentification `admin` et `parent`
- acces local via navigateur
- structure simple a deployer en ligne
- espace galerie
- espace parents
- gestion des parents, des enfants et du personnel
- gestion des presences
- gestion des notes
- gestion des paiements
- export Excel `.xlsx`
- generation de facture PDF
- page de parametres

## Lancer l'application

Utiliser le Python embarque disponible dans l'environnement:

```powershell
& "C:\Users\test\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" app.py
```

Ensuite ouvrir:

- `http://127.0.0.1:8000`
- ou `http://localhost:8000`

Pour exposer l'application sur le reseau local ou preparer un serveur en ligne:

```powershell
$env:APP_HOST="0.0.0.0"
$env:APP_PORT="8000"
& "C:\Users\test\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" app.py
```

## Comptes de demonstration

Les identifiants ci-dessous n'existent qu'en developpement local. Au premier
demarrage, si `APP_ENV` n'est pas `production`, l'application cree :

- Admin: `admin` / `admin123`
- Superadmin: `superadmin` / `super123`
- Parent: `parent1` / `parent123`

### En production, ces identifiants ne sont jamais utilises

Quand `APP_ENV=production`, deux protections s'appliquent :

- si `ADMIN_PASSWORD`, `SUPERADMIN_PASSWORD` et `PARENT_PASSWORD` sont
  definis, ce sont ces valeurs qui sont utilisees ;
- sinon l'application genere des mots de passe aleatoires uniques et les
  affiche dans les logs du serveur au premier demarrage. Il faut les relever
  immediatement, car ils ne sont pas recuperables.

Ne reutilisez jamais les identifiants de demonstration en production.

## Fonctions disponibles

- ajouter des parents
- ajouter des enfants rattaches a un parent
- ajouter le personnel
- enregistrer les presences
- saisir les notes par eleve et par matiere
- enregistrer les paiements et generer une facture PDF
- mettre a jour les parametres de l'ecole
- alimenter la galerie avec des images via URL
- consulter un espace parents
- exporter les listes en fichiers Excel

## Modules admin

- `/dashboard` : tableau de bord principal
- `/parents` : base parents et comptes parent
- `/students` : inscriptions et liste des eleves
- `/staff` : gestion du personnel
- `/attendance` : registre des presences
- `/grades` : notes et evaluations
- `/payments` : paiements, factures et PDF
- `/gallery` : galerie et communication
- `/settings` : parametres de l'etablissement

## Mise en ligne simple

Cette version est prete pour un acces local immediat. Pour une mise en ligne simple:

- utiliser un serveur Windows ou Linux avec Python
- definir `APP_HOST=0.0.0.0`
- ouvrir le port `8000` ou placer l'application derriere Nginx/Apache
- ajouter un nom de domaine et HTTPS si besoin

Pour un deploiement professionnel, la prochaine etape ideale est:

- migration vers PostgreSQL
- separation frontend/backend
- gestion multi-utilisateurs avancee
- sauvegardes automatiques
- journal d'activite

## Fichiers principaux

- `app.py`: serveur web, authentification, base SQLite, exports Excel
- `static/style.css`: interface utilisateur
- `data/maison_pakken.db`: base creee automatiquement au premier lancement
