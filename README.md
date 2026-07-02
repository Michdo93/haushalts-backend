# 💰 Haushalts-Backend

FastAPI-Backend für die Haushalts-App. Läuft auf [Render.com](https://render.com) mit SQLite-Datenbank und JWT-Authentifizierung.

## Stack

- **FastAPI** 0.115 – REST-API
- **SQLAlchemy** 2.0 – ORM / SQLite
- **python-jose** – JWT-Token
- **passlib + bcrypt** – Passwort-Hashing
- **Python** 3.11.9

## Endpoints

| Method | Pfad | Beschreibung |
|--------|------|-------------|
| `POST` | `/auth/register` | Konto erstellen |
| `POST` | `/auth/token` | Login → JWT |
| `GET` | `/auth/me` | Eigenes Profil |
| `GET` | `/categories` | Kategorien laden |
| `POST` | `/categories` | Kategorie erstellen |
| `DELETE` | `/categories/{id}` | Kategorie löschen |
| `GET` | `/transactions` | Transaktionen (Filter: `month`, `type`) |
| `POST` | `/transactions` | Transaktion erstellen |
| `PUT` | `/transactions/{id}` | Transaktion bearbeiten |
| `DELETE` | `/transactions/{id}` | Transaktion löschen |
| `GET` | `/summary` | Monatsübersicht aller Monate |

## Deployment auf Render.com

### 1. Repo erstellen & pushen

```bash
git init
git add .
git commit -m "Initial commit"
git remote add origin https://github.com/Michdo93/haushalts-backend.git
git push -u origin main
```

### 2. Render Web Service

1. [render.com](https://render.com) → **New → Web Service**
2. GitHub-Repo verbinden
3. Render erkennt `render.yaml` automatisch

### 3. Umgebungsvariablen

| Variable | Wert |
|----------|------|
| `SECRET_KEY` | *(Generate Value – automatisch)* |
| `ALLOWED_ORIGINS` | `https://Michdo93.github.io` |

### 4. Datenbank

SQLite wird automatisch angelegt:
- Auf Render ohne persistenten Disk: `/haushalts.db` (temporär – Daten gehen beim Neustart verloren)
- Mit Render Disk unter `/data`: persistent (empfohlen für Produktion)

Für eine Demo ohne Disk ist temporäre Persistenz ausreichend.

## Lokale Entwicklung

```bash
pip install -r requirements.txt
SECRET_KEY=dev ALLOWED_ORIGINS=http://localhost:8080 uvicorn main:app --reload
```

API-Docs: [http://localhost:8000/docs](http://localhost:8000/docs)

## Datenmodell

```
User
├── id, username, email, hashed_pw
├── categories []
└── transactions []

Category
├── id, name, icon, type (income|expense)
└── user_id

Transaction
├── id, amount, type, description, note, date (YYYY-MM-DD)
├── category_id (optional)
└── user_id
```

## Hinweis

Dieses Backend ist als Demo konzipiert. Für den Produktionseinsatz empfiehlt sich:
- PostgreSQL statt SQLite
- Render Disk oder externer DB-Host
- Rate Limiting
