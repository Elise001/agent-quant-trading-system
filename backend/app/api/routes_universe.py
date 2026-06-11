from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.universe import (
    CategorySummaryResponse,
    DataSourceHealthResponse,
    SectorThemeSymbolItem,
    SymbolUniverseResponse,
)
from app.services.universe.sector_theme_service import SectorThemeService
from app.services.universe.source_health_service import SourceHealthService
from app.services.universe.symbol_universe_service import SymbolUniverseService

router = APIRouter(tags=["universe"])
DB_SESSION = Depends(get_db)


@router.get("/api/universe/symbols", response_model=SymbolUniverseResponse)
def list_universe_symbols(limit: int = 500, db: Session = DB_SESSION) -> dict:
    return _without_public_fields(SymbolUniverseService(db).list_symbols(limit=limit))


@router.get("/api/sectors", response_model=CategorySummaryResponse)
def list_sectors(db: Session = DB_SESSION) -> dict:
    return SectorThemeService(db).list_sectors()


@router.get("/api/themes", response_model=CategorySummaryResponse)
def list_themes(db: Session = DB_SESSION) -> dict:
    return SectorThemeService(db).list_themes()


@router.get("/api/data-sources/health", response_model=DataSourceHealthResponse)
def list_data_source_health(db: Session = DB_SESSION) -> dict:
    return SourceHealthService(db).list_health()


@router.get("/api/sectors/{sector}/symbols", response_model=dict[str, list[SectorThemeSymbolItem]])
def list_sector_symbols(sector: str, limit: int = 500, db: Session = DB_SESSION) -> dict:
    return _without_public_fields(SectorThemeService(db).symbols_for_sector(sector=sector, limit=limit))


@router.get("/api/themes/{theme}/symbols", response_model=dict[str, list[SectorThemeSymbolItem]])
def list_theme_symbols(theme: str, limit: int = 500, db: Session = DB_SESSION) -> dict:
    return _without_public_fields(SectorThemeService(db).symbols_for_theme(theme=theme, limit=limit))


def _without_public_fields(payload: object) -> object:
    if isinstance(payload, list):
        return [_without_public_fields(item) for item in payload]
    if isinstance(payload, dict):
        return {
            key: _without_public_fields(value)
            for key, value in payload.items()
            if key not in {"asset_type", "source"}
        }
    return payload
