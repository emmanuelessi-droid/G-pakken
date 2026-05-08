# Cahier des Charges — Application de Gestion Scolaire

## Maison Pakken

---

## 1. Présentation du Projet

### 1.1 Objectif
Application web de gestion scolaire complète pour l'établissement **Maison Pakken**. Elle permet la gestion des inscriptions, du personnel, des élèves, de la facturation, de la bibliothèque, des activités et de la communication avec les parents.

### 1.2 Architecture
| Élément | Technologie |
|---|---|
| Backend | Python 3.12 — module `http.server` (standard library) |
| Base de données | SQLite 3 |
| Frontend | HTML/CSS/JS vanilla, Lucide Icons (CDN), Chart.js (CDN) |
| Serveur | ThreadingHTTPServer (multithread) |
| Authentification | Sessions HMAC signé avec cookie `httponly` |
| Mots de passe | PBKDF2-HMAC-SHA256 (120 000 itérations, sel aléatoire) |
| PDF | ReportLab |
| Excel | openpyxl |
| Thème visuel | Orange `#F57C00` / Noir `#212121` / Blanc `#FFFFFF` |
| Responsive | Oui (mobile, tablette, desktop) |

### 1.3 Déploiement
- **Local** : `python app.py` sur `0.0.0.0:8000`
- **VPS** : Script `deploy.sh` pour Ubuntu (Nginx + Supervisor + HTTPS Let's Encrypt)
- **Tunnel** : cloudflared pour accès public temporaire

---

## 2. Utilisateurs et Rôles

### 2.1 Administrateur
- Accès complet à tous les modules
- Gestion des utilisateurs (créer, modifier, supprimer)
- Configuration de l'établissement
- Validation des inscriptions
- Encaissement des paiements
- Envoi de communications aux parents

### 2.2 Parent
- Accès à l'**Espace Parents**
- Consultation des informations de ses enfants
- Consultation du planning, des activités et de la galerie
- Réception des communications de l'école
- Envoi de suggestions à l'administration

---

## 3. Modules Fonctionnels

### 3.1 Tableau de Bord (`/dashboard`)
- **5 indicateurs statistiques** : Élèves, Parents, Personnel, Revenus, Demandes en attente
- **Graphiques Chart.js** :
  - Répartition des élèves par classe (barres)
  - Évolution des paiements mensuels (lignes)
  - Répartition des types de paiement (anneau)
  - Répartition du personnel par poste (barres horizontales)
  - Statut des inscriptions (anneau)
- **Derniers paiements** enregistrés
- **Dernières admissions** en attente

### 3.2 Inscriptions & Admissions (`/admissions`)
- **Formulaire d'inscription** avec photo de l'enfant
- **Tableau de suivi** : Enfant, Classe, Parent, Téléphone, Photo, Statut, Date
- **Statuts** : En attente → Acceptée / Refusée
- **Actions** :
  - Accepter → crée automatiquement le parent, l'élève et le compte parent (login/mdp)
  - Refuser → change le statut
  - Modifier → formulaire pré-rempli avec changement de photo possible
  - Supprimer → supprime l'admission et les données associées (cascade)
- **Statistiques** : Total, En attente, Acceptées, Refusées

### 3.3 Gestion des Parents (`/parents`)
- **Tableau** : Nom, Téléphone, Email, Adresse, Nb enfants, Compte, Actions
- **Actions** : Modifier, Supprimer (cascade : enfants + compte utilisateur)
- **Export Excel** : `export/parents.xlsx`
- **Recherche** par nom ou téléphone

### 3.4 Gestion des Enfants (`/students`)
- **Tableau** : Nom, Classe, Date de naissance, Parent
- **Ajout** avec sélection du parent
- **Export Excel** : `export/students.xlsx`

### 3.5 Gestion du Personnel (`/staff`)
- **Tableau** : Nom, Poste, Téléphone, Email, Photo, Actions
- **Ajout** avec photo
- **Modifier / Supprimer**
- **Export Excel** : `export/staff.xlsx`

### 3.6 Bibliothèque (`/library`)
- **Catalogue** : Titre, Auteur, Catégorie, Total exemplaires, Disponibles
- **Ajout de livre** avec couverture (image upload)
- **Recherche** par titre, auteur ou catégorie
- **Emprunt** : Nom emprunteur, téléphone, date de retour automatique (14 jours)
- **Retour** : Remet le livre en disponibilité
- **Suivi des emprunts en cours** avec indicateur de retard
- **Statistiques** : Total livres, Disponibles, Emprunts actifs, En retard
- **Export Excel** : `export/library.xlsx`

### 3.7 Planning (`/planning`)
- **Planning hebdomadaire** par classe
- Filtrage par classe
- **Ajout / Modification / Suppression** de créneaux
- Affichage en grille jour × heure
- **Export Excel** : `export/planning.xlsx`

### 3.8 Activités (`/activities`)
- **Galerie d'activités** avec images
- **Ajout** : Titre, Date, Type, Description, Image
- **Statuts** : À venir / En cours / Terminée
- **Modification / Suppression**
- Affichage en grille de cartes

### 3.9 Facturation & Paiements (`/billing`)
- **Formulaire de paiement** avec sélection multiple des types :
  - Scolarité, Transport, Cantine, Fournitures, Autre (champ libre)
  - Répartition équitable du montant entre les types sélectionnés
- **Tableau d'historique** : Date, Parent, Enfant, Type, Montant, Actions
- **Actions par paiement** : Modifier, Supprimer, Télécharger le reçu PDF
- **Statistiques financières** :
  - Total collecte
  - Total scolarités
  - Total transports
  - Autres
- **Reçu PDF** généré avec les informations de l'établissement
- **Export Excel** : `export/payments.xlsx`

### 3.10 Galerie (`/gallery`)
- **Galerie photos** en grille responsive
- **Ajout** : Titre, Description, Image
- **Suppression**

### 3.11 Communications (`/communications`)
- **Envoi de messages** aux parents :
  - Tous les parents ou parent spécifique
  - Titre, contenu
- **Historique** des communications envoyées
- **Suppression**
- Visible dans l'Espace Parents

### 3.12 Suggestions (`/suggestions`)
- **Formulaire** dans l'Espace Parents
- **Tableau admin** : Parent, Suggestion, Statut, Date
- **Statuts cycliques** : Nouveau → Lu → Résolu (bouton unique)
- Suppression possible

### 3.13 Paramètres (`/settings`)
- **Informations de l'école** : Nom, Slogan, Année scolaire, Email, Téléphone, Adresse
- **Gestion des utilisateurs** :
  - Tableau : Nom, Identifiant, Rôle, Parent lié, Actions
  - Ajouter (Admin ou Parent, avec liaison à un parent existant)
  - Modifier (nom, mot de passe, rôle)
  - Supprimer (sauf admin principal)

### 3.14 Espace Parents (`/parents-space`)
- **Profil parent** : Nom, Téléphone, Email, Adresse
- **Liste des enfants** : Nom, Classe, Date de naissance
- **Communications reçues** de l'école
- **Formulaire de suggestion**
- **Galerie récente** de l'école
- **Contact de l'école** : Téléphone, Email, Adresse

---

## 4. Structure de la Base de Données

| Table | Description |
|---|---|
| `parents` | Parents (nom, téléphone, email, adresse) |
| `users` | Utilisateurs (username, password_hash, rôle, lien parent) |
| `students` | Élèves (nom, classe, naissance, parent_id) |
| `staff` | Personnel (nom, poste, téléphone, email, photo) |
| `gallery` | Galerie photos (titre, image_url, description) |
| `settings` | Paramètres école (clé/valeur) |
| `admissions` | Demandes d'inscription (élève, parent, statut, photo) |
| `planning` | Emploi du temps (jour, heure, matière, classe, enseignant) |
| `activities` | Activités (titre, description, date, type, image) |
| `payments` | Paiements (parent, élève, type, montant, description) |
| `books` | Livres bibliothèque (titre, auteur, catégorie, exemplaires, image) |
| `book_loans` | Emprunts (book_id, emprunteur, date, retour, statut) |
| `communications` | Messages (titre, contenu, cible, parent_id, auteur) |
| `suggestions` | Suggestions (parent_id, contenu, statut) |

---

## 5. Sécurité

| Mesure | Détail |
|---|---|
| Sessions | Cookie signé HMAC avec expiration (10h) |
| Mots de passe | PBKDF2-HMAC-SHA256, 120 000 itérations, sel 16 octets |
| XSS | Échappement HTML systématique (`html.escape`) |
| SQL | Requêtes paramétrées (`?`) — injection SQL impossible |
| Cookies | `httponly=True` — inaccessible au JavaScript |
| Rôles | `require_admin()` sur toutes les routes sensibles |
| Uploads | Stockage dans `/static/uploads/`, nom UUID aléatoire |
| Clé secrète | Configurable via variable d'environnement `APP_SECRET` |

---

## 6. Fonctionnalités Transversales

| Fonctionnalité | Détail |
|---|---|
| Messages flash | Notifications temporaires après actions (succès, erreur) |
| Export Excel | Disponible pour Parents, Élèves, Personnel, Planning, Paiements, Bibliothèque |
| Upload d'images | Galerie, Activités, Personnel, Admissions, Bibliothèque |
| Navigation | Sidebar avec icônes Lucide, état actif, responsive |
| Logo | Affiché dans la sidebar, les reçus PDF et la page de login |
| Paramètres dynamiques | Nom, slogan, email, téléphone, année scolaire configurables |

---

## 7. Configuration

| Variable | Par défaut | Description |
|---|---|---|
| `APP_HOST` | `0.0.0.0` | Adresse d'écoute |
| `APP_PORT` | `8000` | Port d'écoute |
| `APP_SECRET` | `maison-pakken-secret-dev` | Clé de signature des sessions |

---

## 8. Compte par Défaut

| Rôle | Identifiant | Mot de passe |
|---|---|---|
| Admin | `admin` | `admin123` |

> ⚠️ À changer immédiatement après la première connexion via Paramètres.

---

## 9. Dépendances

| Dépendance | Usage |
|---|---|
| `reportlab` | Génération de reçus PDF |
| `openpyxl` | Export Excel |
| `chart.js` (CDN) | Graphiques du dashboard |
| `lucide` (CDN) | Icônes de l'interface |

Installation : `pip install reportlab openpyxl`

---

## 10. Limites et Perspectives

### Limites actuelles
- Serveur HTTP Python standard (non conçu pour très haute charge)
- Pas de système de notification en temps réel
- Un seul établissement géré (pas multi-écoles)
- Pas de gestion des notes/bulletins

### Évolutions possibles
- Module de notes et bulletins
- Notifications SMS / email
- Gestion des absences
- Module de cantine (menus, réservations)
- Multi-établissements
- API REST pour intégration tierce
- Application mobile parent
