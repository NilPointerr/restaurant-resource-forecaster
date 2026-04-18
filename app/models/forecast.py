from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class StaffRole(StrEnum):
    server = "server"
    line_cook = "line_cook"
    bartender = "bartender"
    host = "host"
    dishwasher = "dishwasher"
    manager = "manager"


class CoverageStation(StrEnum):
    dining_floor = "dining_floor"
    kitchen_hot = "kitchen_hot"
    bar = "bar"
    front_desk = "front_desk"
    support = "support"


class ForecastSnapshot(Base):
    __tablename__ = "forecast_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    forecast_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    predicted_total_covers: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )

    hours: Mapped[list[ForecastHour]] = relationship(back_populates="snapshot", cascade="all, delete-orphan")
    staffing: Mapped[list[StaffingRecommendation]] = relationship(back_populates="snapshot", cascade="all, delete-orphan")
    inventory: Mapped[list[InventoryRecommendation]] = relationship(back_populates="snapshot", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("forecast_date", "created_by_user_id", name="uq_snapshot_date_creator"),
    )


class ForecastHour(Base):
    __tablename__ = "forecast_hours"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("forecast_snapshots.id", ondelete="CASCADE"), index=True, nullable=False)
    hour_of_day: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_covers: Mapped[int] = mapped_column(Integer, nullable=False)

    snapshot: Mapped[ForecastSnapshot] = relationship(back_populates="hours")

    __table_args__ = (
        CheckConstraint("hour_of_day >= 0 AND hour_of_day <= 23", name="ck_forecast_hours_hour"),
        CheckConstraint("predicted_covers >= 0", name="ck_forecast_hours_nonneg"),
        UniqueConstraint("snapshot_id", "hour_of_day", name="uq_forecast_hours_snapshot_hour"),
    )


class HistoricalDay(Base):
    __tablename__ = "historical_days"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_date: Mapped[date] = mapped_column(Date, unique=True, index=True, nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    holiday_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    weather_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    special_event_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_covers: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)

    hourly_rows: Mapped[list[HourlyCoverHistory]] = relationship(back_populates="historical_day", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("day_of_week >= 0 AND day_of_week <= 6", name="ck_historical_days_dow"),
        CheckConstraint("total_covers >= 0", name="ck_historical_days_total_nonneg"),
    )


class HourlyCoverHistory(Base):
    __tablename__ = "hourly_cover_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    historical_day_id: Mapped[int] = mapped_column(ForeignKey("historical_days.id", ondelete="CASCADE"), index=True, nullable=False)
    hour_of_day: Mapped[int] = mapped_column(Integer, nullable=False)
    covers: Mapped[int] = mapped_column(Integer, nullable=False)

    historical_day: Mapped[HistoricalDay] = relationship(back_populates="hourly_rows")

    __table_args__ = (
        CheckConstraint("hour_of_day >= 0 AND hour_of_day <= 23", name="ck_hourly_history_hour"),
        CheckConstraint("covers >= 0", name="ck_hourly_history_covers_nonneg"),
        UniqueConstraint("historical_day_id", "hour_of_day", name="uq_hourly_history_day_hour"),
    )


class StaffingRule(Base):
    __tablename__ = "staffing_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    role: Mapped[StaffRole] = mapped_column(Enum(StaffRole, name="staff_role"), nullable=False, index=True)
    station: Mapped[CoverageStation] = mapped_column(Enum(CoverageStation, name="coverage_station"), nullable=False)
    covers_per_staff: Mapped[int] = mapped_column(Integer, nullable=False)
    minimum_headcount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    __table_args__ = (
        CheckConstraint("covers_per_staff > 0", name="ck_staffing_rules_covers_per_staff_pos"),
        CheckConstraint("minimum_headcount >= 0", name="ck_staffing_rules_min_nonneg"),
    )


class StaffingRecommendation(Base):
    __tablename__ = "staffing_recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("forecast_snapshots.id", ondelete="CASCADE"), index=True, nullable=False)
    role: Mapped[StaffRole] = mapped_column(Enum(StaffRole, name="staff_role"), nullable=False, index=True)
    station: Mapped[CoverageStation] = mapped_column(Enum(CoverageStation, name="coverage_station"), nullable=False)
    recommended_headcount: Mapped[int] = mapped_column(Integer, nullable=False)

    snapshot: Mapped[ForecastSnapshot] = relationship(back_populates="staffing")

    __table_args__ = (
        CheckConstraint("recommended_headcount >= 0", name="ck_staffing_recs_headcount_nonneg"),
    )


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    ingredients: Mapped[list[Ingredient]] = relationship(back_populates="supplier")

    __table_args__ = (
        CheckConstraint("lead_time_days >= 0", name="ck_suppliers_lead_nonneg"),
    )


class Ingredient(Base):
    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    unit: Mapped[str] = mapped_column(String(50), default="unit", nullable=False)
    par_level: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    on_hand_quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    shelf_life_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    supplier: Mapped[Supplier] = relationship(back_populates="ingredients")

    __table_args__ = (
        CheckConstraint("par_level >= 0", name="ck_ingredients_par_nonneg"),
        CheckConstraint("on_hand_quantity >= 0", name="ck_ingredients_onhand_nonneg"),
        CheckConstraint("shelf_life_days >= 0", name="ck_ingredients_shelf_nonneg"),
    )


class MenuItem(Base):
    __tablename__ = "menu_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    average_covers_share: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    __table_args__ = (
        CheckConstraint("average_covers_share >= 0", name="ck_menu_share_nonneg"),
    )


class MenuItemIngredient(Base):
    __tablename__ = "menu_item_ingredients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    menu_item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.id", ondelete="CASCADE"), index=True, nullable=False)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id", ondelete="CASCADE"), index=True, nullable=False)
    quantity_per_cover: Mapped[float] = mapped_column(Float, nullable=False)

    __table_args__ = (
        CheckConstraint("quantity_per_cover >= 0", name="ck_menu_item_ing_qty_nonneg"),
        UniqueConstraint("menu_item_id", "ingredient_id", name="uq_menu_item_ingredient"),
    )


class InventoryRecommendation(Base):
    __tablename__ = "inventory_recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("forecast_snapshots.id", ondelete="CASCADE"), index=True, nullable=False)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), index=True, nullable=False)
    projected_usage_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    recommended_order_quantity: Mapped[float] = mapped_column(Float, nullable=False)

    snapshot: Mapped[ForecastSnapshot] = relationship(back_populates="inventory")

    __table_args__ = (
        CheckConstraint("projected_usage_quantity >= 0", name="ck_invrec_projected_nonneg"),
        CheckConstraint("recommended_order_quantity >= 0", name="ck_invrec_order_nonneg"),
    )


class ManagerFeedback(Base):
    __tablename__ = "manager_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("forecast_snapshots.id", ondelete="CASCADE"), index=True, nullable=False)
    actual_total_covers: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_weather_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False, index=True)

    __table_args__ = (
        CheckConstraint("actual_total_covers >= 0", name="ck_feedback_total_nonneg"),
    )

