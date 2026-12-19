# F1 Strategic Intelligence API

> COMP3011 · University of Leeds · 2026

A RESTful API for Formula 1 race strategy intelligence and analytics, built with FastAPI, PostgreSQL and JWT authentication. It combines historical race results (2018–2024) with OpenF1 tyre and weather telemetry (2023–2024) to provide constructor Elo ratings, wet-weather scoring, pit-window estimates, tyre degradation models and an LLM-based 2026 strategy advisor. A single-page dashboard consumes the API.

| | |
|---|---|
| **Live API** | https://comp3011-f1-api.onrender.com |
| **Interactive docs (Swagger)** | https://comp3011-f1-api.onrender.com/docs |
| **Frontend dashboard** | https://f1-dashboard-1ula.onrender.com |
| **Repository** | https://github.com/AliiOsman/F1-Strategic-Intelligence-API |

> **Cold starts:** the API and dashboard run on free tiers. Render puts the API to sleep after 15 minutes of inactivity, so the first request can take around 30 seconds. The Neon database also suspends when idle, which can add a short delay to the first query. Requests after that are fast.

---

## Table of Contents

1. [Project Overview](#project-overview)
2. [Tech Stack](#tech-stack)
3. [Data Sources](#data-sources)
4. [Setup Instructions](#setup-instructions)
5. [Running Tests](#running-tests)
6. [Authentication](#authentication)
7. [API Endpoints](#api-endpoints)
8. [Deployment](#deployment)
9. [Project Structure](#project-structure)
10. [Known Limitations](#known-limitations)
11. [API Documentation](#api-documentation)

---

## Project Overview

The API combines historical F1 data with a set of strategy models. Key capabilities:

- **Constructor Elo Ratings.** Pairwise Elo computed over every race in the dataset (K-factor 32, base rating 1500). In each race, every constructor's best finisher is compared against every other constructor. Only constructors that raced in the dataset are ranked. Results are computed on demand and cached in memory for one hour; nothing is written to the database on a request.
- **Wet Weather Scoring.** Driver performance in the rain: mean positions gained, adjusted for starting grid position and normalised. A race counts as wet when OpenF1 weather data reports rainfall in at least three snapshots, and a driver needs at least three wet races to be scored.
- **Pit Window Estimator.** Combines a driver's actual pit stops, their OpenF1 tyre stints and fixed per-compound tyre-life assumptions (SOFT 20, MEDIUM 30, HARD 40, INTERMEDIATE 25, WET 35 laps) to suggest a pit lap for every stint except the last, plus an undercut window three laps earlier. This is a heuristic, not a fitted model.
- **Tyre Degradation Model.** Quadratic regression on OpenF1 stint data per circuit and compound.
- **Head-to-Head Rivalry Analyser.** Direct driver comparisons across all shared race starts, with a dominance score and per-season breakdown.
- **Analytics.** Pit crew performance, circuit overtaking difficulty and driver season summaries.
- **AI Strategy Advisor.** Builds a prompt from the constructor's Elo rating, top wet-weather drivers and a summary of the 2026 regulation changes, and sends it to an LLM on Groq (`openai/gpt-oss-20b` by default, configurable with `GROQ_MODEL`). If the provider is unavailable, the endpoint still returns the historical data with a null recommendation.
- **MCP Compatibility.** A structured manifest so AI agents can discover the API's tools.

### Architecture

```
      Browser dashboard  ·  curl / Postman  ·  AI agents (MCP)
                               │ HTTPS
┌──────────────────────────────▼─────────────────────────────┐
│  Render web service: FastAPI (ASGI / uvicorn)              │
│                                                            │
│  Routers:   auth · drivers · races · pitstops ·            │
│             strategy · analytics · mcp                     │
│                                                            │
│  Services:  elo_engine · pit_window · wet_weather ·        │
│             ai_strategist                                  │
│                                                            │
│  Repositories + SQLAlchemy 2.0 async ORM (asyncpg)         │
└───────────────┬─────────────────────────────┬──────────────┘
                │ TLS                         │ HTTPS
    ┌───────────▼────────────┐      ┌─────────▼─────────┐
    │  Neon PostgreSQL       │      │  Groq API (LLM)   │
    └────────────────────────┘      └───────────────────┘
```

---

## Tech Stack

| Component | Technology |
|-----------|------------|
| Framework | FastAPI + Python 3.11 |
| Database | PostgreSQL 14+ (hosted on Neon), asyncpg driver |
| ORM | SQLAlchemy 2.0 async |
| Validation | Pydantic v2 + pydantic-settings |
| Auth | JWT Bearer (HS256) + Argon2id |
| AI Provider | Groq (`openai/gpt-oss-20b` by default) |
| Rate Limiting | slowapi (Starlette middleware) |
| Deployment | Render web service (auto-deploy from `main`) and Render static site for the dashboard |
| Testing | pytest · 120 tests |
| Architecture | Repository pattern + MCP compatible |

---

## Data Sources

| Source | Coverage | Data Included |
|--------|----------|---------------|
| Kaggle F1 Historical Dataset | 1950–2023 (seeder imports 2018 onwards) | Race results, constructors, drivers, circuits, pit stop times, qualifying |
| Jolpica / Ergast API | 2024 season | Race results, championship standings, constructor points |
| OpenF1 Telemetry API | 2023–2024 | Tyre stint data (compound, lap range), weather telemetry per session |

---

## Setup Instructions

### Prerequisites

- Python 3.11+
- Docker, or a local PostgreSQL 14+ instance
- Git
- Groq API key (optional, only needed for the AI advisor): free at [console.groq.com](https://console.groq.com)

### 1. Clone the Repository

```bash
git clone https://github.com/AliiOsman/F1-Strategic-Intelligence-API.git
cd F1-Strategic-Intelligence-API
```

### 2. Configure Environment

Create a `.env` file in the project root (never commit it):

```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@db:5432/f1_strategy
SECRET_KEY=your-secret-key-here
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
GROQ_API_KEY=your-groq-api-key
# GROQ_MODEL=openai/gpt-oss-20b   # optional override
```

> Generate a strong secret key with: `openssl rand -hex 32`

> **Hosted Postgres (Neon, Supabase, etc.):** the URL must start with `postgresql+asyncpg://` and end with `?ssl=require`. asyncpg does not understand `sslmode=` or `channel_binding=`, so remove those from provider-supplied URLs.

### 3. Start the API and Database

```bash
docker compose up --build
```

### 4. Create Tables and Seed Data

In a new terminal:

```bash
docker compose exec api python scripts/create_tables.py
docker compose exec api python scripts/seed_ergast.py
```

> Seeding takes several minutes and only needs to be run once.

The seeder runs three phases:

1. **Phase 1, Kaggle CSVs:** circuits, constructors, drivers, races, results and pit stops from 2018 onwards
2. **Phase 2, Jolpica/Ergast API:** 2024 season races and results
3. **Phase 3, OpenF1 API:** tyre stints and weather snapshots for 2023–2024 race sessions. Each stint is linked to a driver by matching the OpenF1 three-letter driver acronym to `drivers.code`; drivers with no code in the dataset are left unlinked.

### 5. Visit the API

- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

### Running without Docker

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export DATABASE_URL="postgresql+asyncpg://USER:PASSWORD@HOST/DBNAME"
export SECRET_KEY="$(openssl rand -hex 32)"

PYTHONPATH=. python scripts/create_tables.py
PYTHONPATH=. python scripts/seed_ergast.py
uvicorn app.main:app --reload
```

---

## Running Tests

```bash
pytest                                          # Run all tests
pytest -v                                       # Verbose output
pytest tests/test_strategy.py -v                # Specific module
pytest --cov=app --cov-report=term-missing      # With coverage
```

The suite contains 120 tests.

> Rate-limit tests require `TESTING=true` in the environment to bypass per-minute throttling. This is handled automatically by `conftest.py`.

---

## Authentication

Read endpoints are public. Creating, updating or deleting drivers, races and pit stops requires a JWT Bearer token, as does `GET /api/v1/auth/me`. Strategy and analytics endpoints are public. The API uses the OAuth2 password flow.

### Register

```bash
curl -X POST https://comp3011-f1-api.onrender.com/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username": "myuser", "password": "mypassword123"}'
```

### Login

```bash
curl -X POST https://comp3011-f1-api.onrender.com/api/v1/auth/token \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=myuser&password=mypassword123"
```

### Use Token

```bash
curl https://comp3011-f1-api.onrender.com/api/v1/auth/me \
  -H "Authorization: Bearer YOUR_TOKEN_HERE"
```

---

## API Endpoints

### Authentication

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `POST` | `/api/v1/auth/register` | Public | Create a new user account |
| `POST` | `/api/v1/auth/token` | Public | Exchange credentials for a JWT token |
| `GET` | `/api/v1/auth/me` | Required | Return the current authenticated user |

### Drivers

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/api/v1/drivers/` | Public | List all drivers (`skip`, `limit` up to 500) |
| `POST` | `/api/v1/drivers/` | Required | Create a new driver record |
| `GET` | `/api/v1/drivers/search?nationality=` | Public | Search drivers by nationality |
| `GET` | `/api/v1/drivers/{driver_id}` | Public | Get a specific driver by ID |
| `PUT` | `/api/v1/drivers/{driver_id}` | Required | Update a driver record |
| `DELETE` | `/api/v1/drivers/{driver_id}` | Required | Delete a driver record |

### Races

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/api/v1/races/` | Public | List races (filter by `season`, `circuit_id`; limit 200) |
| `POST` | `/api/v1/races/` | Required | Create a new race record |
| `GET` | `/api/v1/races/{race_id}` | Public | Get a specific race by ID |
| `PUT` | `/api/v1/races/{race_id}` | Required | Update a race record |
| `DELETE` | `/api/v1/races/{race_id}` | Required | Delete a race record |

### Pit Stops

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/api/v1/pitstops/` | Public | List pit stops (filter by `race_id`, `driver_id`; limit 500) |
| `POST` | `/api/v1/pitstops/` | Required | Create a pit stop record |
| `GET` | `/api/v1/pitstops/{pitstop_id}` | Public | Get a specific pit stop by ID |
| `PUT` | `/api/v1/pitstops/{pitstop_id}` | Required | Update a pit stop record |
| `DELETE` | `/api/v1/pitstops/{pitstop_id}` | Required | Delete a pit stop record |

### Strategy Intelligence

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/api/v1/strategy/constructor-elo` | Public | Pairwise Elo ratings for constructors that raced (K=32, base 1500) |
| `GET` | `/api/v1/strategy/wet-weather-scores` | Public | Normalised driver wet weather performance rankings |
| `GET` | `/api/v1/strategy/pit-window/{race_id}/{driver_id}` | Public | Estimated pit laps and undercut window from actual stops, tyre stints and compound-life assumptions |
| `GET` | `/api/v1/strategy/tyre-model/{circuit_id}/{compound}` | Public | Quadratic degradation curve for a compound at a circuit |

> Compound accepts `SOFT`, `MEDIUM`, `HARD`, `INTERMEDIATE`, or `WET`.

### Analytics

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/api/v1/analytics/pit-crew-performance` | Public | Constructors ranked by pit stop speed: mean, min, std deviation |
| `GET` | `/api/v1/analytics/circuit-overtaking-difficulty` | Public | Circuits ranked by mean position change (grid to finish) |
| `GET` | `/api/v1/analytics/tyre-degradation` | Public | Regression on stint data; requires `circuit_id` and `compound` query params |
| `GET` | `/api/v1/analytics/driver-season-summary/{driver_id}` | Public | Season stats: points, wins, podiums, DNFs, average finishing position |
| `GET` | `/api/v1/analytics/head-to-head/{driver_a_id}/{driver_b_id}` | Public | Head-to-head rivalry with dominance score and conditions breakdown |
| `GET` | `/api/v1/analytics/ai-strategy/{constructor}/{circuit}` | Public | LLM strategy assessment built from Elo data, wet-weather data and 2026 regulation context |

### MCP & Utility

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/mcp/manifest` | Public | MCP tool manifest for AI agent integration |
| `GET` | `/mcp/health` | Public | Health check endpoint for MCP agent polling |
| `GET` | `/` | Public | Root: API metadata as structured JSON |
| `GET` | `/docs` | Public | Interactive Swagger UI |
| `GET` | `/redoc` | Public | ReDoc API documentation |

### Rate Limits

| Endpoint | Limit |
|----------|-------|
| `POST /api/v1/auth/register` | 5 / minute |
| `POST /api/v1/auth/token` | 10 / minute |
| `GET /api/v1/strategy/*` | 30 / minute |
| `GET /api/v1/analytics/*` | 30 / minute |

---

## Deployment

- **API:** a Render web service configured by `render.yaml`. Auto-deploy is enabled, so every push to `main` triggers a new build.
- **Database:** Neon serverless PostgreSQL. The connection string is set manually in Render's environment (see below).
- **Dashboard:** `frontend/index.html` is hosted as a Render static site and calls the API directly.

### Environment Variables

| Variable | Value |
|----------|-------|
| `DATABASE_URL` | Neon connection string, starting `postgresql+asyncpg://` and ending `?ssl=require` |
| `SECRET_KEY` | Random secure string: `openssl rand -hex 32` |
| `ALGORITHM` | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` |
| `GROQ_API_KEY` | From [console.groq.com](https://console.groq.com) |
| `GROQ_MODEL` | Optional. Defaults to `openai/gpt-oss-20b` |
| `PYTHON_VERSION` | `3.11.9` |

### Reseeding

If the database is ever lost or recreated, point `DATABASE_URL` at the new database and rerun the two scripts from [Setup Instructions](#4-create-tables-and-seed-data). All data comes from public sources, so nothing is lost permanently.

---

## Project Structure

```
F1-Strategic-Intelligence-API/
├── app/
│   ├── main.py               # FastAPI app, CORS, rate limiter, middleware
│   ├── config.py             # Settings via pydantic-settings
│   ├── database.py           # Async SQLAlchemy engine and session factory
│   ├── models/               # SQLAlchemy ORM models
│   │   ├── driver.py
│   │   ├── race.py
│   │   ├── result.py
│   │   ├── pitstop.py        # table: pitstops
│   │   ├── stint.py          # table: tyre_stints
│   │   ├── constructor.py
│   │   └── elo.py            # table: constructor_elo
│   ├── routers/              # FastAPI route handlers
│   │   ├── auth.py
│   │   ├── strategy.py
│   │   ├── analytics.py
│   │   └── mcp.py            # plus drivers, races and pitstops CRUD routers
│   ├── repositories/         # Data access layer (e.g. driver_repo.py)
│   └── services/             # Business logic
│       ├── elo_engine.py
│       ├── pit_window.py
│       ├── wet_weather.py
│       └── ai_strategist.py
├── scripts/
│   ├── create_tables.py      # Creates the schema
│   └── seed_ergast.py        # 3-phase database seeder
├── tests/                    # pytest test suite (120 tests)
│   └── conftest.py
├── frontend/
│   └── index.html            # Dashboard UI (6 tabs)
├── render.yaml               # Render deployment config
├── runtime.txt               # Python 3.11.9 pin
├── requirements.txt
└── README.md
```

---

## Known Limitations

- **Pit windows are heuristic.** Suggested laps come from fixed compound-life assumptions, not from a model fitted per race. They ignore safety cars, weather changes and traffic.
- **Tyre stint coverage is partial.** Stints and weather exist only for the sessions OpenF1 returns for 2023–2024. Races outside that set return an empty stint analysis.
- **Wet-weather rankings rest on a small sample.** In the seeded dataset only a handful of races qualify as wet (currently 4), and 17 drivers meet the three-race minimum, so scores are indicative rather than statistically robust.
- **The AI advisor is narrative, not validated.** It summarises historical Elo and wet-weather data and what is publicly known about the 2026 regulations. No 2026 race data exists, so it is not a basis for real race decisions.
- **Free-tier hosting.** Cold starts of around 30 seconds are expected after idle periods.

---

## API Documentation

Full interactive documentation is available at:

| Interface | URL |
|-----------|-----|
| Swagger UI | https://comp3011-f1-api.onrender.com/docs |
| ReDoc | https://comp3011-f1-api.onrender.com/redoc |
| OpenAPI JSON | https://comp3011-f1-api.onrender.com/openapi.json |

[View the API documentation (PDF)](./API_DOC.pdf)

---

## License

Academic project, COMP3011, University of Leeds, 2026. MIT License.