# AI-Powered Technical Support & Log Analyzer

An evidence-based technical support platform for parsing application logs, detecting error patterns, generating structured Gemini-assisted investigations, retrieving technical knowledge, monitoring authorized APIs and managing incidents.

## Technology

- React 19, TypeScript, Vite, Recharts, Axios, React Router, Lucide
- FastAPI, SQLAlchemy, Pydantic, JWT, Uvicorn
- SQLite for optional local development; PostgreSQL/Neon for production
- Google Gemini with deterministic fallback analysis
- Sentence Transformers and FAISS with a persistent JSON metadata index
- PyPDF, PDF/CSV/JSON report generation
- GitHub Actions, Render and Vercel

## Architecture

```mermaid
flowchart LR
  Browser[React 19 SPA] -->|JWT REST API| API[FastAPI]
  API --> Auth[Authentication]
  API --> Parser[Deterministic log parser]
  API --> DB[(PostgreSQL / SQLite)]
  API --> RAG[Chunking + embeddings + FAISS]
  RAG --> Store[Durable data directory]
  API --> Gemini[Gemini structured analysis]
  API --> Tools[Controlled diagnostic tools]
  API --> Monitor[Restricted HTTP checks]
  API --> Reports[PDF / CSV / JSON]
```

## Project structure

```text
backend/
  app/core/
  app/services/
  app/models.py
  app/main.py
  alembic/
  tests/
frontend/
  src/
scripts/
sample-data/
docs/
.github/workflows/
render.yaml
```

## Local setup

Run all commands in PowerShell from the project root.

### Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item ..\.env.example .env
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The API documentation is available at `http://localhost:8000/docs`.

### Frontend

```powershell
cd frontend
npm ci
Copy-Item .env.example .env
npm test
npm run build
npm run dev
```

Open `http://localhost:5173`.

There is no root `package.json` or root `package-lock.json`. Run npm commands only inside `frontend`.

PowerShell start scripts are available at `scripts/start-backend.ps1` and `scripts/start-frontend.ps1`. Docker is not installed or required; the application runs directly with Node.js, Python and PostgreSQL/SQLite.

To reproduce the dependency audit:

```powershell
Set-Location frontend
npm ci
npm audit
npm test
npm run build
Set-Location ..
```

## Environment variables

Backend:

```text
DATABASE_URL=sqlite:///./app.db
DATA_DIR=./data
SECRET_KEY=
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash-lite
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-120b
LLM_PROVIDER=gemini
FRONTEND_URL=http://localhost:5173
ENVIRONMENT=development
UPLOAD_MAX_MB=10
```

Frontend:

```text
VITE_API_BASE_URL=http://localhost:8000
```

AI provider order is automatic: Groq is tried first when `GROQ_API_KEY` is set,
Gemini is tried next when `GEMINI_API_KEY` is set, and deterministic analysis
is used if neither provider succeeds. `LLM_PROVIDER` is retained for existing
deployments but does not override this fallback order.

## Database migrations

```powershell
cd backend
python -m alembic upgrade head
python -m alembic revision --autogenerate -m "describe change"
```

For production Neon PostgreSQL, set `DATABASE_URL` to its PostgreSQL connection URL and run migrations before the backend starts.
Render is pinned to Python 3.11 by `backend/.python-version`. FAISS 1.11.0 has a compatible CPython 3.11 manylinux wheel; it does not provide the required wheel for Render's newer Python 3.14 default. The other pinned dependencies and their Linux wheels were resolver-checked for CPython 3.11. No apt/system packages are needed for the selected binary wheels.

The backend normalizes Neon `postgres://` and `postgresql://` URLs to SQLAlchemy's installed `psycopg` v3 driver. Render environment variables take precedence over local `.env` values. Production startup requires a configured `SECRET_KEY` and PostgreSQL `DATABASE_URL`; an empty development key is generated randomly per process. Set `FRONTEND_URL` to the exact deployed Vercel origin; localhost CORS origins are only added outside production.

## Testing

```powershell
cd backend
python -m pytest -q

cd ..\frontend
npm test
npm run build
```

## Deployment

### Neon PostgreSQL

1. Create a Neon project and database.
2. Copy the pooled PostgreSQL connection string.
3. Set `DATABASE_URL` on Render.
4. Run `python -m alembic upgrade head` during deploy or from a Render shell.

### Render backend

Use `render.yaml` or manually configure:

- Root directory: `backend`
- Build: `pip install -r requirements.txt`
- Start: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Set `DATABASE_URL`, `SECRET_KEY`, `GROQ_API_KEY`, `GROQ_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_PROVIDER`, `FRONTEND_URL`, `ENVIRONMENT` and `DATA_DIR`
- Python: selected from `backend/.python-version` because the Render service root is `backend`

Uploaded files and FAISS metadata require a persistent disk or external object/vector storage. The included data directory is only durable when backed by a Render persistent disk.

### Vercel frontend

- Root directory: `frontend`
- Build command: `npm run build`
- Output: `dist`
- Set `VITE_API_BASE_URL` to the public Render URL
- Deploy `frontend/vercel.json` to preserve React Router paths

## GitHub publishing

```powershell
git init
git add .
git commit -m "Build AI-powered technical support analyzer"
git branch -M main
git remote add origin https://github.com/YOUR_USER/YOUR_REPOSITORY.git
git push -u origin main
```

Never commit `.env`, API keys, database credentials, user uploads or local databases.

## Security and limitations

Passwords are PBKDF2-hashed and protected records require JWT authentication. Uploaded evidence is treated as untrusted content. API monitoring blocks private and loopback destinations and limits request/response handling. The Gemini integration uses credentials only on the backend and automatically falls back to deterministic analysis without credentials.

Cloud object storage and a managed vector database are the remaining infrastructure dependencies for truly ephemeral multi-instance deployments.
