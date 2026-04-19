from __future__ import annotations

from datetime import date, timedelta
from math import ceil

import numpy as np
from sklearn.linear_model import LinearRegression
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.forecast import (
    CoverageStation,
    ForecastHour,
    ForecastSnapshot,
    HistoricalDay,
    HourlyCoverHistory,
    Ingredient,
    InventoryRecommendation,
    ManagerFeedback,
    MenuItem,
    MenuItemIngredient,
    StaffRole,
    StaffingRecommendation,
    StaffingRule,
    Supplier,
)
from app.schemas.forecast import FeedbackRequest, FeedbackResponse, ForecastResponse, HourlyForecast, InventoryLine, StaffingLine


class ForecastService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()

    def generate_forecast(
        self,
        target_date: date,
        weather_score: float,
        special_event_score: float,
        actor_id: int,
    ) -> ForecastResponse:
        historical_days = self.db.query(HistoricalDay).order_by(HistoricalDay.service_date.asc()).all()
        if len(historical_days) < 7:
            self._seed_minimal_history()
            historical_days = self.db.query(HistoricalDay).order_by(HistoricalDay.service_date.asc()).all()

        total_covers = self._predict_total_covers(
            target_date=target_date,
            historical_days=historical_days,
            weather_score=weather_score,
            special_event_score=special_event_score,
        )
        hourly_breakdown = self._predict_hourly_breakdown(target_date=target_date, total_covers=total_covers)

        # Check for an existing snapshot for this date + user (upsert pattern)
        snapshot = (
            self.db.query(ForecastSnapshot)
            .filter(
                ForecastSnapshot.forecast_date == target_date,
                ForecastSnapshot.created_by_user_id == actor_id,
            )
            .first()
        )

        if snapshot is not None:
            # Update the existing snapshot and remove stale child rows
            snapshot.predicted_total_covers = total_covers
            from datetime import datetime, timezone

            snapshot.generated_at = datetime.now(timezone.utc)
            self.db.query(ForecastHour).filter(ForecastHour.snapshot_id == snapshot.id).delete()
            self.db.query(StaffingRecommendation).filter(StaffingRecommendation.snapshot_id == snapshot.id).delete()
            self.db.query(InventoryRecommendation).filter(InventoryRecommendation.snapshot_id == snapshot.id).delete()
            self.db.flush()
        else:
            snapshot = ForecastSnapshot(
                forecast_date=target_date,
                predicted_total_covers=total_covers,
                created_by_user_id=actor_id,
            )
            self.db.add(snapshot)
            self.db.flush()

        forecast_hours = [
            ForecastHour(snapshot_id=snapshot.id, hour_of_day=entry.hour_of_day, predicted_covers=entry.predicted_covers)
            for entry in hourly_breakdown
        ]
        self.db.add_all(forecast_hours)

        staffing_plan = self._build_staffing_plan(snapshot.id, total_covers)
        ingredient_plan = self._build_inventory_plan(snapshot.id, total_covers)
        self.db.commit()
        self.db.refresh(snapshot)

        return ForecastResponse(
            snapshot_id=snapshot.id,
            forecast_date=snapshot.forecast_date,
            generated_at=snapshot.generated_at,
            predicted_total_covers=total_covers,
            hourly_forecast=hourly_breakdown,
            staffing_plan=staffing_plan,
            ingredient_plan=ingredient_plan,
            assumptions=[
                f"Weather score applied: {weather_score}",
                f"Special event score applied: {special_event_score}",
                "Feedback bias is blended into the next forecast cycle.",
            ],
        )

    def record_feedback(self, payload: FeedbackRequest, actor_id: int) -> FeedbackResponse:
        snapshot = self.db.query(ForecastSnapshot).filter(ForecastSnapshot.id == payload.snapshot_id).first()
        if snapshot is None:
            raise ValueError("Forecast snapshot not found")

        feedback = ManagerFeedback(
            snapshot_id=payload.snapshot_id,
            actual_total_covers=payload.actual_total_covers,
            actual_weather_score=payload.actual_weather_score,
            reason=payload.reason,
            created_by_user_id=actor_id,
        )
        self.db.add(feedback)
        self.db.commit()
        self.db.refresh(feedback)

        learning_bias = self._compute_learning_bias()
        return FeedbackResponse(
            feedback_id=feedback.id,
            snapshot_id=payload.snapshot_id,
            message="Feedback recorded and incorporated into future forecasts.",
            updated_learning_bias=learning_bias,
        )

    def _predict_total_covers(
        self,
        target_date: date,
        historical_days: list[HistoricalDay],
        weather_score: float,
        special_event_score: float,
    ) -> int:
        features = []
        labels = []
        for day in historical_days:
            features.append(
                [
                    day.day_of_week,
                    day.holiday_score,
                    day.weather_score,
                    day.special_event_score,
                ]
            )
            labels.append(day.total_covers)

        model = LinearRegression()
        model.fit(np.array(features), np.array(labels))

        prediction = model.predict(
            np.array(
                [[
                    target_date.weekday(),
                    0.0,
                    weather_score + self._compute_learning_bias(),
                    special_event_score,
                ]]
            )
        )[0]
        return max(20, int(round(prediction)))

    def _predict_hourly_breakdown(self, target_date: date, total_covers: int) -> list[HourlyForecast]:
        historical_rows = (
            self.db.query(HourlyCoverHistory, HistoricalDay)
            .join(HistoricalDay, HourlyCoverHistory.historical_day_id == HistoricalDay.id)
            .filter(HistoricalDay.day_of_week == target_date.weekday())
            .all()
        )
        hourly_distribution: dict[int, list[float]] = {}
        for row, day in historical_rows:
            if day.total_covers <= 0:
                continue
            hourly_distribution.setdefault(row.hour_of_day, []).append(row.covers / day.total_covers)

        if not hourly_distribution:
            hourly_distribution = {12: [0.22], 13: [0.18], 19: [0.32], 20: [0.28]}

        forecasts: list[HourlyForecast] = []
        for hour, shares in sorted(hourly_distribution.items()):
            forecasts.append(
                HourlyForecast(hour_of_day=hour, predicted_covers=max(0, int(round(total_covers * float(np.mean(shares))))))
            )
        return forecasts

    def _build_staffing_plan(self, snapshot_id: int, total_covers: int) -> list[StaffingLine]:
        rules = self.db.query(StaffingRule).all()
        if not rules:
            self._seed_staffing_rules()
            rules = self.db.query(StaffingRule).all()

        result: list[StaffingLine] = []
        records: list[StaffingRecommendation] = []
        for rule in rules:
            headcount = max(rule.minimum_headcount, ceil(total_covers / rule.covers_per_staff))
            result.append(
                StaffingLine(
                    role=rule.role,
                    station=rule.station,
                    recommended_headcount=headcount,
                )
            )
            records.append(
                StaffingRecommendation(
                    snapshot_id=snapshot_id,
                    role=rule.role,
                    station=rule.station,
                    recommended_headcount=headcount,
                )
            )
        self.db.add_all(records)
        return result

    def _build_inventory_plan(self, snapshot_id: int, total_covers: int) -> list[InventoryLine]:
        ingredients = self.db.query(Ingredient).all()
        menu_items = self.db.query(MenuItem).all()
        recipe_lines = self.db.query(MenuItemIngredient).all()

        if not ingredients or not menu_items or not recipe_lines:
            self._seed_inventory()
            ingredients = self.db.query(Ingredient).all()
            menu_items = self.db.query(MenuItem).all()
            recipe_lines = self.db.query(MenuItemIngredient).all()

        shares = {item.id: item.average_covers_share for item in menu_items}
        ingredient_usage: dict[int, float] = {ingredient.id: 0.0 for ingredient in ingredients}
        for line in recipe_lines:
            projected_dishes = total_covers * shares.get(line.menu_item_id, 0.0)
            ingredient_usage[line.ingredient_id] += projected_dishes * line.quantity_per_cover

        result: list[InventoryLine] = []
        records: list[InventoryRecommendation] = []
        for ingredient in ingredients:
            projected = ingredient_usage.get(ingredient.id, 0.0)
            safety_stock = projected * self.settings.default_safety_stock_ratio
            order_quantity = max(0.0, projected + safety_stock - ingredient.on_hand_quantity + ingredient.par_level)
            result.append(
                InventoryLine(
                    ingredient_name=ingredient.name,
                    unit=ingredient.unit,
                    projected_usage_quantity=round(projected, 2),
                    recommended_order_quantity=round(order_quantity, 2),
                    supplier_lead_time_days=ingredient.supplier.lead_time_days,
                )
            )
            records.append(
                InventoryRecommendation(
                    snapshot_id=snapshot_id,
                    ingredient_id=ingredient.id,
                    projected_usage_quantity=round(projected, 2),
                    recommended_order_quantity=round(order_quantity, 2),
                )
            )
        self.db.add_all(records)
        return result

    def _compute_learning_bias(self) -> float:
        rows = (
            self.db.query(ManagerFeedback.actual_total_covers, ForecastSnapshot.predicted_total_covers)
            .join(ForecastSnapshot, ManagerFeedback.snapshot_id == ForecastSnapshot.id)
            .order_by(ManagerFeedback.created_at.desc())
            .limit(20)
            .all()
        )
        if not rows:
            return 0.0
        errors = [actual - predicted for actual, predicted in rows]
        average_error = float(np.mean(errors))
        return round(average_error / 100.0, 3)

    def _seed_minimal_history(self) -> None:
        if self.db.query(HistoricalDay).count() > 0:
            return
        today = date.today()
        for offset, total in enumerate([95, 108, 122, 110, 138, 164, 150, 102, 114, 126, 119, 146, 171, 155]):
            service_date = today - timedelta(days=14 - offset)
            service_day = HistoricalDay(
                service_date=service_date,
                day_of_week=service_date.weekday(),
                holiday_score=0.0,
                weather_score=(-0.2 if offset % 5 == 0 else 0.2),
                special_event_score=(0.5 if offset % 6 == 0 else 0.0),
                total_covers=total,
            )
            self.db.add(service_day)
            self.db.flush()
            shares = {12: 0.22, 13: 0.18, 19: 0.32, 20: 0.28}
            for hour, share in shares.items():
                self.db.add(
                    HourlyCoverHistory(
                        historical_day_id=service_day.id,
                        hour_of_day=hour,
                        covers=int(round(total * share)),
                    )
                )
        self.db.commit()

    def _seed_staffing_rules(self) -> None:
        if self.db.query(StaffingRule).count() > 0:
            return
        rules = [
            StaffingRule(role=StaffRole.server, station=CoverageStation.dining_floor, covers_per_staff=18, minimum_headcount=2),
            StaffingRule(role=StaffRole.line_cook, station=CoverageStation.kitchen_hot, covers_per_staff=35, minimum_headcount=2),
            StaffingRule(role=StaffRole.bartender, station=CoverageStation.bar, covers_per_staff=45, minimum_headcount=1),
            StaffingRule(role=StaffRole.host, station=CoverageStation.front_desk, covers_per_staff=80, minimum_headcount=1),
            StaffingRule(role=StaffRole.dishwasher, station=CoverageStation.support, covers_per_staff=90, minimum_headcount=1),
        ]
        self.db.add_all(rules)
        self.db.commit()

    def _seed_inventory(self) -> None:
        if self.db.query(Ingredient).count() > 0:
            return

        supplier = self.db.query(Supplier).filter(Supplier.name == "Mainline Foods").first()
        if not supplier:
            supplier = Supplier(name="Mainline Foods", lead_time_days=2)
            self.db.add(supplier)
            self.db.flush()

        chicken = Ingredient(name="Chicken Breast", unit="kg", par_level=3, on_hand_quantity=8, shelf_life_days=4, supplier_id=supplier.id)
        rice = Ingredient(name="Basmati Rice", unit="kg", par_level=5, on_hand_quantity=12, shelf_life_days=30, supplier_id=supplier.id)
        lettuce = Ingredient(name="Romaine Lettuce", unit="kg", par_level=2, on_hand_quantity=2, shelf_life_days=3, supplier_id=supplier.id)
        self.db.add_all([chicken, rice, lettuce])
        self.db.flush()

        grilled = MenuItem(name="Grilled Chicken Bowl", average_covers_share=0.24)
        salad = MenuItem(name="House Salad", average_covers_share=0.18)
        self.db.add_all([grilled, salad])
        self.db.flush()

        self.db.add_all(
            [
                MenuItemIngredient(menu_item_id=grilled.id, ingredient_id=chicken.id, quantity_per_cover=0.22),
                MenuItemIngredient(menu_item_id=grilled.id, ingredient_id=rice.id, quantity_per_cover=0.15),
                MenuItemIngredient(menu_item_id=salad.id, ingredient_id=lettuce.id, quantity_per_cover=0.08),
            ]
        )
        self.db.commit()
