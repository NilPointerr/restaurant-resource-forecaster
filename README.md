# Restaurant Resource Planning System

Production-style FastAPI backend for forecasting covers, staffing, and ingredient ordering with a feedback loop that learns from manager corrections.

## Project Structure

```text
.
|-- app/
|   |-- api/
|   |   |-- deps.py
|   |   |-- router.py
|   |   `-- v1/
|   |       |-- auth.py
|   |       |-- forecast.py
|   |       `-- health.py
|   |-- core/
|   |   |-- config.py
|   |   |-- logging.py
|   |   |-- middleware.py
|   |   `-- security.py
|   |-- db/
|   |   |-- base.py
|   |   |-- init_db.py
|   |   `-- session.py
|   |-- models/
|   |   |-- forecast.py
|   |   `-- user.py
|   |-- schemas/
|   |   |-- auth.py
|   |   `-- forecast.py
|   `-- services/
|       |-- auth.py
|       `-- forecasting.py
|-- scripts/
|   `-- seed_data.py
|-- tests/
|   `-- test_api.py
|-- main.py
|-- Dockerfile
|-- docker-compose.yml
|-- pyproject.toml
|-- requirements.txt
`-- uv.lock
```

## Prerequisites

- Python 3.12
- PostgreSQL 16, or Docker if you want to run the database container locally

## Configuration

Create a `.env` file from `.env.example` before running the app.

Important settings:

- `DATABASE_URL`
- `JWT_SECRET_KEY`
- `APP_NAME`
- `APP_VERSION`
- `API_PREFIX`

If you are using the default Docker Compose setup, the database URL in `.env.example` already points to `db:5432`.

## Install Dependencies

### With `uv`

`uv` installs the locked project dependencies from `uv.lock`.

```bash
uv sync
```

### With `pip`

`pip` installs the runtime dependencies from `requirements.txt`.

```bash
python -m pip install -r requirements.txt
```

If you want the test and coverage tooling that is listed in `pyproject.toml`, install it separately with:

```bash
python -m pip install coverage httpx pytest pytest-cov ruff
```

## Run Locally

Seed the database and start the API:

### Using `uv`

```bash
uv run python -m scripts.seed_data
uv run uvicorn app.main:app --reload
```

### Using `pip`

```bash
python -m scripts.seed_data
uvicorn app.main:app --reload
```

The API documentation is available at `/docs` and `/redoc`.

## API Overview

- `GET /api/v1/health`
- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `GET /api/v1/auth/me`
- `GET /api/v1/forecast/days/{target_date}`
- `POST /api/v1/forecast/feedback`

The forecast and feedback endpoints require a valid bearer token.

## Database Design

- `users`: operators and managers with hashed passwords.
- `historical_days`: daily service context and total covers.
- `hourly_cover_history`: per-hour historical demand.
- `staffing_rules`: staffing coefficients per role and station.
- `suppliers`, `ingredients`, `menu_items`, `menu_item_ingredients`: inventory and recipe planning data.
- `forecast_snapshots`, `forecast_hours`: generated forecasts and their hourly breakdown.
- `staffing_recommendations`, `inventory_recommendations`: forecast outputs persisted for auditability.
- `manager_feedback`: actual outcomes and reasons used for model correction.

## Features Included

- JWT authentication
- Pydantic request and response models
- structured JSON logging with request IDs
- in-process rate limiting middleware
- SQLAlchemy models for forecasting, staffing, and inventory planning
- self-learning feedback bias blended into future forecasts

## Run Tests Locally

The project uses `unittest` for API coverage, auth, forecast generation, and feedback flows.

Run the full test suite:

```bash
python -m unittest discover -s tests -v
```

Run the suite with coverage:

```bash
python -m coverage run -m unittest discover -s tests -v
python -m coverage report -m
```

## Run With Docker

```bash
docker compose up --build
```
