from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.market_data import (
    MarketDailyQuoteItem,
    MarketDailyQuotesResponse,
    MarketDataJobCreateResponse,
    MarketDataJobDetail,
    MarketDataJobItemsResponse,
)
from app.services.market_data.market_data_job_service import MarketDataJobService
from app.services.market_data.market_quote_repository import MarketQuoteRepository
from app.tasks.analysis_tasks import run_full_refresh as run_full_refresh_task

router = APIRouter(prefix="/api/market-data", tags=["market-data"])
DB_SESSION = Depends(get_db)


@router.post("/jobs/full-refresh", response_model=MarketDataJobCreateResponse)
def create_full_refresh_job(
    db: Session = DB_SESSION,
) -> dict:
    try:
        response = MarketDataJobService(db).create_full_refresh()
    except ValueError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    if response["status"] in {"PENDING", "RUNNING"}:
        try:
            run_full_refresh_task.delay(response["job_id"])
        except Exception:
            failed = MarketDataJobService(db).mark_job_failed(response["job_id"], "Celery/Redis unavailable")
            if failed is not None:
                return {
                    "job_id": failed["job_id"],
                    "status": failed["status"],
                    "total_count": failed["total_count"],
                }
    return response


@router.get("/jobs/{job_id}", response_model=MarketDataJobDetail)
def get_market_data_job(job_id: str, db: Session = DB_SESSION) -> dict:
    payload = MarketDataJobService(db).get_job(job_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="market data job not found")
    return payload


@router.get("/jobs/{job_id}/items", response_model=MarketDataJobItemsResponse)
def get_market_data_job_items(job_id: str, db: Session = DB_SESSION) -> dict:
    return MarketDataJobService(db).list_items(job_id)


@router.get("/quotes", response_model=MarketDailyQuotesResponse)
def list_market_quotes(
    trade_date: date | None = None,
    sector: str | None = None,
    industry: str | None = None,
    concept: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str = "symbol",
    sort_order: str = "asc",
    db: Session = DB_SESSION,
) -> dict:
    return _without_public_fields(
        MarketQuoteRepository(db).list_quotes(
        trade_date=trade_date,
        sector=sector,
        industry=industry,
        concept=concept,
        keyword=keyword,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
        )
    )


@router.get("/quotes/{symbol}", response_model=MarketDailyQuoteItem)
def get_market_quote(symbol: str, db: Session = DB_SESSION) -> dict:
    payload = MarketQuoteRepository(db).get_latest_quote(symbol)
    if payload is None:
        raise HTTPException(status_code=404, detail="market quote not found")
    return _without_public_fields(payload)


def _without_public_fields(payload: object) -> object:
    if isinstance(payload, list):
        return [_without_public_fields(item) for item in payload]
    if isinstance(payload, dict):
        return {key: _without_public_fields(value) for key, value in payload.items() if key != "asset_type"}
    return payload
