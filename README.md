# Restaurant Resource Planning System

Production-style FastAPI backend for forecasting covers, staffing, and ingredient ordering with a feedback loop that learns from manager corrections.

## Project Structure

```text
app/
  api/
    deps.py
    router.py
    v1/
      auth.py
      forecast.py
      health.py
  core/
    config.py
    logging.py
    middleware.py
    security.py
  db/
    base.py
    init_db.py
    session.py
  models/
    forecast.py
    user.py
  schemas/
    auth.py
    forecast.py
  services/
    auth.py
    forecasting.py
scripts/
  seed_data.py
```

## Database Design

- `users`: operators and managers with hashed passwords.
- `historical_days`: daily service context and total covers.
- `hourly_cover_history`: per-hour historical demand.
- `staffing_rules`: staffing coefficients per role and station.
- `suppliers`, `ingredients`, `menu_items`, `menu_item_ingredients`: inventory and recipe planning data.
- `forecast_snapshots`, `forecast_hours`: generated forecasts and their hourly breakdown.
- `staffing_recommendations`, `inventory_recommendations`: forecast outputs persisted for auditability.
- `manager_feedback`: actual outcomes and reasons used for model correction.

## API Overview

- `GET /api/v1/health`
- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `GET /api/v1/auth/me`
- `GET /api/v1/forecast/days/{target_date}`
- `POST /api/v1/forecast/feedback`

## Features Included

- JWT authentication
- Pydantic request and response models
- structured JSON logging with request IDs
- in-process rate limiting middleware
- SQLAlchemy models for forecasting, staffing, and inventory planning
- self-learning feedback bias blended into future forecasts

## Run Locally

```bash
uv sync
uv run python -m scripts.seed_data
uv run uvicorn app.main:app --reload
```

## Run Tests Locally

The project includes `unittest`-based API tests that cover health, auth, forecast generation, and feedback flows.

Run the full test suite:

```bash
uv run python -m unittest discover -s tests -v
```

Run the suite with coverage:

```bash
uv run python -m coverage run -m unittest discover -s tests -v
uv run python -m coverage report -m
```

Current coverage is above `80%`, and the latest local run reached `95%` total coverage.

## Run With Docker

```bash
docker compose up --build
```
