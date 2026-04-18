import unittest
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.config import Settings
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.db.base import Base
from app.main import create_app
from app.models.forecast import ForecastSnapshot, HistoricalDay, ManagerFeedback, StaffingRecommendation
from app.models.user import User


class APITestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        cls.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)
        cls.app = create_app(skip_init_db=True)

        def override_get_db():
            db = cls.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        cls.app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.close()
        cls.engine.dispose()

    def setUp(self) -> None:
        Base.metadata.drop_all(bind=self.engine)
        Base.metadata.create_all(bind=self.engine)

    def register_user(self, email: str = "manager@example.com", password: str = "StrongPass123") -> dict:
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "full_name": "Shift Manager",
                "password": password,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def login_user(self, email: str = "manager@example.com", password: str = "StrongPass123") -> str:
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["access_token"]

    def auth_headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_healthcheck_returns_ok(self) -> None:
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_register_login_and_me_flow(self) -> None:
        created = self.register_user()
        self.assertEqual(created["email"], "manager@example.com")

        token = self.login_user()
        me_response = self.client.get("/api/v1/auth/me", headers=self.auth_headers(token))

        self.assertEqual(me_response.status_code, 200)
        self.assertEqual(me_response.json()["email"], "manager@example.com")

    def test_register_rejects_duplicate_email(self) -> None:
        self.register_user()
        duplicate = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": "manager@example.com",
                "full_name": "Duplicate Manager",
                "password": "StrongPass123",
            },
        )

        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["detail"], "Email already registered")

    def test_login_rejects_bad_password(self) -> None:
        self.register_user()
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": "manager@example.com", "password": "WrongPass123"},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid credentials")

    def test_me_requires_bearer_token(self) -> None:
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Missing bearer token")

    def test_forecast_endpoint_creates_snapshot_and_related_rows(self) -> None:
        self.register_user()
        token = self.login_user()

        response = self.client.get(
            "/api/v1/forecast/days/2026-04-20",
            params={"weather_score": 0.4, "special_event_score": 0.1},
            headers=self.auth_headers(token),
        )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertGreater(payload["snapshot_id"], 0)
        self.assertEqual(payload["forecast_date"], "2026-04-20")
        self.assertGreater(payload["predicted_total_covers"], 0)
        self.assertTrue(payload["hourly_forecast"])
        self.assertTrue(payload["staffing_plan"])
        self.assertTrue(payload["ingredient_plan"])

        with self.SessionLocal() as db:
            snapshot = db.query(ForecastSnapshot).filter(ForecastSnapshot.id == payload["snapshot_id"]).first()
            self.assertIsNotNone(snapshot)
            staffing_rows = (
                db.query(StaffingRecommendation)
                .filter(StaffingRecommendation.snapshot_id == payload["snapshot_id"])
                .count()
            )
            self.assertGreater(staffing_rows, 0)

    def test_forecast_requires_valid_date_format(self) -> None:
        self.register_user()
        token = self.login_user()
        response = self.client.get(
            "/api/v1/forecast/days/not-a-date",
            headers=self.auth_headers(token),
        )

        self.assertEqual(response.status_code, 422)

    def test_feedback_records_actuals_for_existing_snapshot(self) -> None:
        self.register_user()
        token = self.login_user()
        forecast_response = self.client.get(
            "/api/v1/forecast/days/2026-04-21",
            params={"weather_score": 0.5, "special_event_score": 0.2},
            headers=self.auth_headers(token),
        )
        snapshot_id = forecast_response.json()["snapshot_id"]

        response = self.client.post(
            "/api/v1/forecast/feedback",
            json={
                "snapshot_id": snapshot_id,
                "actual_total_covers": 85,
                "actual_weather_score": -0.4,
                "reason": "Rain reduced walk-ins",
            },
            headers=self.auth_headers(token),
        )

        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()
        self.assertEqual(payload["snapshot_id"], snapshot_id)
        self.assertIn("Feedback recorded", payload["message"])

        with self.SessionLocal() as db:
            feedback_rows = db.query(ManagerFeedback).filter(ManagerFeedback.snapshot_id == snapshot_id).count()
            self.assertEqual(feedback_rows, 1)

    def test_feedback_rejects_missing_snapshot(self) -> None:
        self.register_user()
        token = self.login_user()
        response = self.client.post(
            "/api/v1/forecast/feedback",
            json={
                "snapshot_id": 9999,
                "actual_total_covers": 85,
                "actual_weather_score": -0.4,
                "reason": "Rain reduced walk-ins",
            },
            headers=self.auth_headers(token),
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Forecast snapshot not found")

    def test_security_helpers_and_token_round_trip(self) -> None:
        hashed_password = hash_password("StrongPass123")
        self.assertNotEqual(hashed_password, "StrongPass123")
        self.assertTrue(verify_password("StrongPass123", hashed_password))
        self.assertFalse(verify_password("WrongPass123", hashed_password))

        token = create_access_token("42")
        payload = decode_access_token(token)
        self.assertEqual(payload["sub"], "42")

    def test_database_url_normalization_handles_plain_postgres_urls(self) -> None:
        postgres_settings = Settings(
            database_url="postgresql://user:pass@localhost:5432/app_db",
            jwt_secret_key="unit-test-secret",
        )
        legacy_settings = Settings(
            database_url="postgres://user:pass@localhost:5432/app_db",
            jwt_secret_key="unit-test-secret",
        )

        self.assertTrue(postgres_settings.database_url.startswith("postgresql+psycopg://"))
        self.assertTrue(legacy_settings.database_url.startswith("postgresql+psycopg://"))

    def test_authenticate_me_rejects_inactive_user(self) -> None:
        self.register_user()
        token = self.login_user()

        with self.SessionLocal() as db:
            user = db.query(User).filter(User.email == "manager@example.com").first()
            user.is_active = False
            db.commit()

        response = self.client.get("/api/v1/auth/me", headers=self.auth_headers(token))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Authenticated user not found")

    def test_forecast_seeds_history_when_database_starts_empty(self) -> None:
        self.register_user()
        token = self.login_user()

        response = self.client.get(
            "/api/v1/forecast/days/2026-04-22",
            params={"weather_score": 0.1, "special_event_score": 0.0},
            headers=self.auth_headers(token),
        )

        self.assertEqual(response.status_code, 200, response.text)

        with self.SessionLocal() as db:
            historical_count = db.query(HistoricalDay).count()
            self.assertGreaterEqual(historical_count, 14)


if __name__ == "__main__":
    unittest.main()
