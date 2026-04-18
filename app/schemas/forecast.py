from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.forecast import CoverageStation, StaffRole


class HourlyForecast(BaseModel):
    hour_of_day: int = Field(ge=0, le=23)
    predicted_covers: int = Field(ge=0)


class StaffingLine(BaseModel):
    role: StaffRole
    station: CoverageStation
    recommended_headcount: int = Field(ge=0)


class InventoryLine(BaseModel):
    ingredient_name: str
    unit: str
    projected_usage_quantity: float = Field(ge=0)
    recommended_order_quantity: float = Field(ge=0)
    supplier_lead_time_days: int = Field(ge=0)


class ForecastResponse(BaseModel):
    snapshot_id: int
    forecast_date: date
    generated_at: datetime
    predicted_total_covers: int
    hourly_forecast: list[HourlyForecast]
    staffing_plan: list[StaffingLine]
    ingredient_plan: list[InventoryLine]
    assumptions: list[str]


class FeedbackRequest(BaseModel):
    snapshot_id: int
    actual_total_covers: int = Field(ge=0)
    actual_weather_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    reason: str = Field(default="", max_length=500)


class FeedbackResponse(BaseModel):
    feedback_id: int
    snapshot_id: int
    message: str
    updated_learning_bias: float
