# ⚽ FootGroup Manager

Application web full-stack de gestion sportive et financière conçue pour les groupes et clubs de football amateur. Elle centralise le suivi des effectifs, la composition des équipes, l'historique des matchs, les statistiques individuelles (buts, passes décisives, présences) et la comptabilité en **FCFA** par équipe et par joueur.

🌐 **Application en ligne :** [https://footgroup-manager.onrender.com](https://footgroup-manager.onrender.com)

---

## 📋 Table des matières

- [Fonctionnalités principales](#-fonctionnalités-principales)
- [Stack technique](#-stack-technique)
- [Architecture du projet](#-architecture-du-projet)
- [Modèle de données](#-modèle-de-données)
- [Historique de construction (Phases 1 à 8)](#-historique-de-construction-phases-1-à-8)
- [Installation et exécution en local](#-installation-et-exécution-en-local)
- [Déploiement en production](#-déploiement-en-production)
- [Évolutions prévues (Phase 9)](#-évolutions-prévues-phase-9)

---

## ✨ Fonctionnalités principales

* **Tableau de bord décisionnel :** Vue synthétique des indicateurs clés (effectif actif, bilan victoires/nuls/défaites, total des buts inscrits, solde de caisse global), situation financière détaillée par équipe, derniers matchs disputés, classement des meilleurs buteurs/passeurs et derniers mouvements financiers.
* **Gestion des joueurs :** Fiches individuelles complètes (nom, surnom, poste, pied fort, numéro de maillot, statut actif/archivé), recherche, filtrage et upload de photo de profil avec redimensionnement automatique (repli automatique sur les initiales en l'absence de photo).
* **Gestion des équipes :** Création d'équipes avec identité visuelle (couleurs/badges) et gestion dédiée des membres rattachés à chaque effectif.
* **Feuilles de match & statistiques :** Enregistrement des rencontres (équipe engagée, adversaire, score, date, lieu), saisie des joueurs présents, des buts et des passes décisives, avec calcul automatique des bilans collectifs et classements individuels.
* **Caisse & trésorerie en FCFA :** Suivi des entrées (cotisations, recettes) et des dépenses (location de terrain, équipement, frais divers) isolées par équipe, avec historique financier complet visible directement sur la fiche de chaque joueur.
* **Interface responsive (Desktop & Mobile) :** Barre latérale fixe sur ordinateur et barre de navigation inférieure tactile sur smartphone.
* **Sécurité & authentification :** Accès protégé par session signée côté serveur (`HttpOnly`), mots de passe hachés via **Argon2** et page d'erreur `404` personnalisée.

---

## 🛠 Stack technique

| Couche | Technologies |
| :--- | :--- |
| **Backend** | Python 3.12, FastAPI, Uvicorn |
| **ORM & Migrations** | SQLAlchemy 2.0, Alembic (support mode `batch` SQLite & PostgreSQL) |
| **Bases de données** | SQLite (développement local), PostgreSQL via `psycopg` v3 (Neon en production) |
| **Frontend (SSR)** | Jinja2, Bootstrap 5.3, Bootstrap Icons, CSS personnalisé |
| **Sécurité & Auth** | `SessionMiddleware` (`itsdangerous`), `pwdlib[argon2]` |
| **Traitement d'images** | Pillow (`PIL`) |
| **Déploiement** | Docker (`python:3.12-slim`), Render (Web Service), Neon (PostgreSQL Serverless) |

---

## 🏗 Architecture du projet

L'application suit une **architecture en couches (Layered Architecture)** rendue côté serveur (SSR), séparant clairement le routage HTTP, la logique métier, l'accès aux données et la présentation :

```text
Requête HTTP (Navigateur / Mobile)
       │
       ▼
┌─────────────────────────────────────────┐
│  Couche Présentation (app/templates/)   │  Templates Jinja2 + Bootstrap 5
└───────────────────▲─────────────────────┘
                    │ Contexte HTML
┌───────────────────┴─────────────────────┐
│  Couche Routage (app/routers/)          │  Validation formulaires, cookies, redirections
└───────────────────┬─────────────────────┘
                    │ Appels métier
┌───────────────────▼─────────────────────┐
│  Couche Services (app/services/)        │  Règles métier, agrégations stats & finance
└───────────────────┬─────────────────────┘
                    │ Requêtes ORM
┌───────────────────▼─────────────────────┐
│  Couche Modèles (app/models/)           │  Entités SQLAlchemy 2.0 + migrations Alembic
└───────────────────┬─────────────────────┘
                    │ SQL
                    ▼
        SQLite (Local) / PostgreSQL (Prod)
```

### Arborescence des fichiers

```text
footgroup-manager/
├── alembic/                    # Historique des migrations de schéma (SQLite & PostgreSQL)
│   ├── versions/               # Scripts de révision générés et nommés
│   └── env.py                  # Configuration Alembic reliée à settings.DATABASE_URL
├── app/
│   ├── models/                 # Modèles relationnels SQLAlchemy 2.0
│   │   ├── user.py             # Comptes d'accès et rôles
│   │   ├── player.py           # Profils sportifs des joueurs
│   │   ├── team.py             # Équipes et liaisons avec les joueurs
│   │   ├── match.py            # Rencontres et statistiques individuelles par match
│   │   └── finance.py          # Mouvements de caisse (entrées/dépenses en FCFA)
│   ├── routers/                # Contrôleurs FastAPI (routes HTML et actions POST)
│   │   ├── auth.py             # Connexion (/login) et déconnexion (/logout)
│   │   ├── players.py          # CRUD joueurs, recherche et upload photo
│   │   ├── teams.py            # CRUD équipes et gestion des effectifs
│   │   ├── matches.py          # Saisie des matchs, feuilles de match et classements
│   │   └── finance.py          # Journal de caisse, filtrage par équipe et opérations
│   ├── services/               # Logique métier et requêtes d'agrégation
│   │   ├── auth_service.py     # Vérification des identifiants et hachage Argon2
│   │   ├── player_service.py   # Gestion des joueurs et compteurs d'effectif
│   │   ├── team_service.py     # Gestion des équipes et appartenances
│   │   ├── match_service.py    # Enregistrement des matchs et participations
│   │   ├── stats_service.py    # Calcul des bilans (V/N/D) et classement buteurs/passeurs
│   │   ├── finance_service.py  # Calcul des soldes globaux, par équipe et par joueur
│   │   └── image_service.py    # Validation, recadrage et sauvegarde des avatars
│   ├── static/
│   │   ├── css/style.css       # Styles personnalisés, cartes et navigation mobile
│   │   └── uploads/players/    # Répertoire local des photos de profil
│   ├── templates/              # Vues HTML Jinja2 héritant de base.html
│   │   ├── auth/               # Écran de connexion
│   │   ├── players/            # Liste, formulaire et fiche détaillée joueur
│   │   ├── teams/              # Liste, formulaire et effectif équipe
│   │   ├── matches/            # Liste, saisie de match et feuille détaillée
│   │   ├── finance/            # Tableau de bord caisse et formulaire d'opération
│   │   ├── errors/404.html     # Page d'erreur 404 personnalisée
│   │   ├── base.html           # Gabarit maître (sidebar desktop + bottom bar mobile)
│   │   └── index.html          # Tableau de bord global
│   ├── config.py               # Chargement .env et normalisation automatique DATABASE_URL
│   ├── database.py             # Moteur SQLAlchemy et gestionnaire de session get_db
│   ├── dependencies.py         # Vérification de session utilisateur (get_current_user)
│   ├── seed_admin.py           # Initialisation idempotente du compte admin au démarrage
│   ├── templating.py           # Configuration Jinja2 et filtres personnalisés (ex. fcfa)
│   └── main.py                 # Point d'entrée FastAPI, middlewares, /health et accueil
├── Dockerfile                  # Image de production Python 3.12-slim
├── .dockerignore               # Exclusion des fichiers locaux sensibles (.env, .db, .venv)
├── render.yaml                 # Blueprint d'infrastructure pour déploiement Render
├── requirements.txt            # Dépendances Python verrouillées
└── .env.example                # Modèle des variables d'environnement requises
```

---

## 🗄 Modèle de données

* **`User` (`users`) :** Stocke les identifiants de connexion (`username`, `password_hash`, `role`, `is_active`).
* **`Player` (`players`) :** Représente chaque membre du groupe (identité, poste, pied fort, numéro, chemin photo, statut actif).
* **`Team` (`teams`) & table d'association :** Permet de structurer le groupe en plusieurs équipes (ex. équipes par catégorie ou par tournoi) et d'y affecter les joueurs.
* **`Match` (`matches`) & participations :** Relie une équipe (`team_id`) à un match contre un adversaire (`team_score`, `opponent_score`, `match_date`, `location`) et enregistre la présence, les buts et les passes décisives de chaque joueur convoqué.
* **`CashTransaction` (`cash_transactions`) :** Enregistre chaque flux financier en FCFA (`INCOME` ou `EXPENSE`), obligatoirement rattaché à une équipe (`team_id`) et optionnellement lié à un joueur (`player_id`) pour tracer les cotisations nominatives comme les dépenses collectives.

---

## 🚀 Historique de construction (Phases 1 à 8)

Le projet a été développé de manière incrémentale en **8 phases validées successivement** :

1. **Phase 1 — Socle technique & configuration :** Initialisation du projet FastAPI, configuration via `pydantic-settings`, connexion SQLAlchemy, mise en place d'Alembic et création du layout responsive de base (menu latéral sur ordinateur et barre inférieure fixe sur mobile).
2. **Phase 2 — Authentification & sessions :** Création du modèle `User`, implémentation du hachage Argon2 (`pwdlib`), mise en place du cookie de session signé (`SessionMiddleware`) et verrouillage de l'ensemble des routes applicatives derrière `get_current_user`.
3. **Phase 3 — Gestion des joueurs :** Développement du CRUD complet des joueurs, recherche multicritère, gestion du statut actif/archivé et pipeline de traitement d'images avec Pillow pour optimiser les photos de profil.
4. **Phase 4 — Gestion des équipes :** Création des équipes avec badges colorés personnalisés et interface d'affectation/retrait des joueurs dans chaque effectif.
5. **Phase 5 — Matchs, feuilles de match & statistiques :** Saisie complète des rencontres avec feuille de match dynamique (présences, buts, passes décisives) et service d'agrégation (`stats_service.py`) calculant automatiquement les victoires/nuls/défaites et le classement des buteurs et passeurs.
6. **Phase 6 — Trésorerie par équipe & historique joueur :** Mise en place de la comptabilité en FCFA, rattachement obligatoire des transactions à une équipe (`team_id` avec contrainte nommée pour compatibilité des migrations `batch` SQLite/PostgreSQL), calcul des soldes par équipe et intégration du bilan financier individuel sur chaque fiche joueur.
7. **Phase 7 — Tableau de bord global & finitions UX :** Conception de la vue d'accueil centralisée (4 cartes KPI, situation financière par équipe, derniers matchs, top buteurs/passeurs, journal de caisse récent, boutons d'action rapide), ajout de la page `404` personnalisée et de la sonde `/health`.
8. **Phase 8 — Conteneurisation Docker & déploiement en production :**
   * Adaptation double moteur **SQLite (local) / PostgreSQL (production)** avec normalisation automatique des URLs `postgres://` et `postgresql://` vers le pilote `postgresql+psycopg://`.
   * Création du script idempotent `app/seed_admin.py` exécuté automatiquement au démarrage du conteneur après `alembic upgrade head` pour créer ou synchroniser le compte administrateur depuis les variables d'environnement.
   * Conteneurisation via `Dockerfile` (`python:3.12-slim`), configuration `render.yaml` et mise en production sur **Render** reliée à une base **PostgreSQL Neon** (région Europe Central / Frankfurt).

---

## 💻 Installation et exécution en local

### 1. Prérequis
* Python 3.12+
* Git

### 2. Cloner et installer les dépendances

```bash
git clone [https://github.com/HamidouDjibo/footgroup-manager.git](https://github.com/HamidouDjibo/footgroup-manager.git)
cd footgroup-manager

python -m venv .venv
# Sous Windows PowerShell :
.venv\Scripts\Activate.ps1
# Sous Linux / macOS :
# source .venv/bin/activate

pip install -r requirements.txt
```

### 3. Configurer l'environnement local

```bash
cp .env.example .env
```

Vérifie les variables dans `.env` (par défaut, SQLite est utilisé localement sans configuration supplémentaire) :

```env
APP_NAME=FootGroup Manager
ENVIRONMENT=development
SECRET_KEY=une-cle-secrete-longue-et-aleatoire
DATABASE_URL=sqlite:///./footgroup.db
ADMIN_USERNAME=admin
ADMIN_PASSWORD=MotDePasseFort123!
ADMIN_DISPLAY_NAME=Gestionnaire
```

### 4. Initialiser la base de données et démarrer le serveur

```bash
alembic upgrade head
python -m app.seed_admin
uvicorn app.main:app --reload
```

L'application est accessible sur `http://127.0.0.1:8000`.

---

## ☁️ Déploiement en production

Le dépôt inclut un `Dockerfile` et un fichier `render.yaml` prêts pour un déploiement automatisé sur **Render** avec une base **PostgreSQL Neon** :

1. Créer une base PostgreSQL sur **Neon** et copier la chaîne de connexion directe (`postgresql://...` sans pooler, avec `?sslmode=require`).
2. Créer un **Web Service** (ou **Blueprint**) sur **Render** connecté au dépôt GitHub.
3. Renseigner les variables d'environnement suivantes dans Render :
   * `ENVIRONMENT` : `production`
   * `SECRET_KEY` : chaîne aléatoire sécurisée
   * `DATABASE_URL` : URL PostgreSQL Neon
   * `ADMIN_USERNAME` : identifiant du gestionnaire
   * `ADMIN_PASSWORD` : mot de passe du gestionnaire
   * `ADMIN_DISPLAY_NAME` : nom affiché sur le tableau de bord

> **Notes liées à l'hébergement gratuit :**
> * Après 15 minutes d'inactivité, l'instance Render se met en veille ; la première requête suivante prend généralement 30 à 50 secondes le temps du redémarrage.
> * Les données sportives et financières stockées dans PostgreSQL Neon sont persistantes, tandis que les fichiers uploadés sur le disque local du conteneur (photos de joueurs) sont réinitialisés lors d'un redéploiement (les initiales du joueur prennent alors le relais automatiquement).

---

## 🔮 Évolutions prévues (Phase 9)

* **Gestion des rôles (`admin` vs `player`) :** Permettre aux joueurs du groupe de se connecter en mode **consultation uniquement** (accès au tableau de bord, classements, feuilles de match et suivi de leurs propres cotisations) tout en verrouillant les routes et boutons de création, modification et suppression aux administrateurs.
* **Liaison compte utilisateur ↔ fiche joueur :** Rattacher un compte `User` à un profil `Player` (`player_id`) afin d'afficher directement au joueur connecté ses statistiques personnelles et sa situation financière.
* **Stockage objet externe pour les avatars :** Connexion à un bucket compatible S3 (Cloudflare R2 ou Supabase Storage) pour conserver durablement les photos de profil entre deux redéploiements.