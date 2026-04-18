from app.db.init_db import init_db
from app.db.session import SessionLocal
from app.services.forecasting import ForecastService


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        service = ForecastService(db)
        service._seed_minimal_history()
        service._seed_staffing_rules()
        service._seed_inventory()
    finally:
        db.close()


if __name__ == "__main__":
    main()
