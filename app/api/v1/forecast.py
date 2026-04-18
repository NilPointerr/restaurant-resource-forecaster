from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.forecast import FeedbackRequest, FeedbackResponse, ForecastResponse
from app.services.forecasting import ForecastService

router = APIRouter()


@router.get("/days/{target_date}", response_model=ForecastResponse)
def get_forecast(
    target_date: date = Path(
        ...,
        description="Forecast date in YYYY-MM-DD format only. Do not include time. Example: 2026-04-20",
        examples=["2026-04-20"],
    ),
    weather_score: float = Query(0.0, ge=-1.0, le=1.0),
    special_event_score: float = Query(0.0, ge=0.0, le=1.0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ForecastResponse:
    service = ForecastService(db)
    return service.generate_forecast(
        target_date=target_date,
        weather_score=weather_score,
        special_event_score=special_event_score,
        actor_id=current_user.id,
    )


@router.post("/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
def submit_feedback(
    payload: FeedbackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FeedbackResponse:
    service = ForecastService(db)
    try:
        return service.record_feedback(payload=payload, actor_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
