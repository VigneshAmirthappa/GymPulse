# GymPulse

[![CI](https://github.com/VigneshAmirthappa/GymPulse/actions/workflows/ci.yml/badge.svg)](https://github.com/VigneshAmirthappa/GymPulse/actions/workflows/ci.yml)

GymPulse is an AI assistant for a multi-branch gym. It shows which members are about to leave, forecasts next quarter's revenue per branch, answers rule and data questions in plain English, and drafts renewal messages that a person approves before they are sent.

There are two kinds of user. The **admin** (gym owner) sets up branches, plans, member files and gym rules, and sees all branches. A **branch manager** sees only their own branch.

> **Status:** early build. Milestone M0 (setup) is in progress: the API and database run in Docker, and `/health` checks the database.

## Tech stack

| Layer | Technology |
|---|---|
| API and data | FastAPI, Pydantic, SQLAlchemy, PostgreSQL |
| Runs in | Docker Compose |
| Tests | pytest, GitHub Actions |
| Planned | Angular, scikit-learn, Prophet, LangChain, ChromaDB, LangGraph, Agno, MCP, LangSmith |

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
cp .env.example .env          # then edit .env and set your own passwords
docker compose up --build
```

Then open http://localhost:8000/health. You should see:

```json
{"database": "ok"}
```

FastAPI's interactive API docs are at http://localhost:8000/docs.

The first time, and after pulling new database changes, create or update the tables. Run this in a second terminal while the app is running:

```bash
docker compose exec api alembic upgrade head
```

To fill the tables with 2 years of sample data for 5 branches (all names are made up), run:

```bash
docker compose exec api python -m app.seed
```

This empties every table first, so you can run it again at any time. Demo logins: `admin@gympulse.example`, or a manager such as `manager.annanagar@gympulse.example`, all with password `demo1234`.

To stop everything, press `Ctrl+C`, then run `docker compose down`.

## Log in

The API uses login tokens (JWT). Log in once, then send the token with every request:

1. Open http://localhost:8000/docs and try **POST /auth/login** with:
   ```json
   {"email": "admin@gympulse.example", "password": "demo1234"}
   ```
2. Copy the `access_token` from the answer.
3. Click **Authorize** (top right), paste the token and click **Authorize**.
4. Now try **GET /auth/me** (who am I?) and **GET /members**.

The admin sees every branch and can pick one with `?branch_id=`. A manager only sees their own branch: asking for another one gives **403 Forbidden**. No token, or an expired one, gives **401 Unauthorized**. A token lasts 8 hours.

Set your own `JWT_SECRET` in `.env` (at least 32 random characters). It signs every token, so anyone who knows it could fake a login.

## Run the tests

The tests don't need Docker or a database.

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -v
```

GitHub Actions runs the same tests on every push. The badge at the top shows the latest result.

## Project layout

```
GymPulse/
├── docker-compose.yml      starts the api and db containers
├── .env.example            sample settings; copy to .env
├── .github/workflows/ci.yml  runs the tests on GitHub
└── backend/
    ├── Dockerfile          builds the api container
    ├── requirements.txt    packages the app needs
    ├── requirements-dev.txt  packages for testing
    ├── pytest.ini          test settings
    ├── alembic.ini         Alembic (migration tool) settings
    ├── alembic/
    │   ├── env.py          connects Alembic to our settings and models
    │   └── versions/       one file per database change
    ├── app/
    │   ├── main.py         FastAPI app and GET /health
    │   ├── config.py       reads settings from the environment or .env
    │   ├── database.py     database connection, sessions and health check
    │   ├── models.py       the 9 database tables as Python classes
    │   ├── security.py     password hashing
    │   ├── auth.py         login, tokens, roles and the branch filter
    │   ├── members.py      GET /members (filtered by branch)
    │   └── seed.py         fills the database with sample data
    └── tests/
        ├── test_health.py  tests for /health
        ├── test_models.py  checks all 9 tables are defined
        ├── test_seed.py    checks the sample data and that it's repeatable
        └── test_auth.py    login, tokens and the branch filter
```

## Roadmap

Work is tracked as [GitHub issues](https://github.com/VigneshAmirthappa/GymPulse/issues), grouped into milestones:

M0 Setup · M1 Data · M2 Auth and import · M3 ML · M4 RAG · M5 MCP · M6 LangGraph · M7 Agno · M8 Guardrails · M9 Angular UI
