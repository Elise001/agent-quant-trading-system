from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.backtest import SimpleBacktestRequest, SimpleBacktestResponse
from app.services.simple_backtest_service import SimpleBacktestService

router = APIRouter(prefix="/api/backtests", tags=["backtests"])
DB_SESSION = Depends(get_db)


@router.post("/simple", response_model=SimpleBacktestResponse)
def run_simple_backtest(request: SimpleBacktestRequest, db: Session = DB_SESSION) -> SimpleBacktestResponse:
    return SimpleBacktestService(db).run(request)

