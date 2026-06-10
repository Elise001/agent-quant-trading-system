from datetime import datetime
from types import SimpleNamespace

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.enums import AssetType
from app.db.models import Base, SymbolUniverseRecord
from app.services.universe.basic_symbol_initializer import BasicSymbolInitializer


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[SymbolUniverseRecord.__table__])
    return sessionmaker(bind=engine)()


class FakeTusharePro:
    def stock_basic(self, **kwargs):
        assert kwargs["fields"] == "ts_code,symbol,name,area,industry,market,list_date"
        return pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "symbol": "000001",
                    "name": "平安银行",
                    "area": "深圳",
                    "industry": "银行",
                    "market": "主板",
                    "list_date": "19910403",
                },
                {
                    "ts_code": "600000.SH",
                    "symbol": "600000",
                    "name": "浦发银行",
                    "area": "上海",
                    "industry": "银行",
                    "market": "主板",
                    "list_date": "19991110",
                },
                {
                    "ts_code": "300001.SZ",
                    "symbol": "300001",
                    "name": "创业板样本",
                    "area": "深圳",
                    "industry": "软件服务",
                    "market": "创业板",
                    "list_date": "20091030",
                },
                {
                    "ts_code": "000004.SZ",
                    "symbol": "000004",
                    "name": "*ST国华",
                    "area": "深圳",
                    "industry": "软件服务",
                    "market": "主板",
                    "list_date": "19910114",
                },
                {
                    "ts_code": "600421.SH",
                    "symbol": "600421",
                    "name": "退市华嵘",
                    "area": None,
                    "industry": None,
                    "market": "主板",
                    "list_date": "20040607",
                },
            ]
        )


def test_basic_symbol_initializer_rebuilds_from_tushare_and_seed(monkeypatch):
    db = _db_session()
    db.add(
        SymbolUniverseRecord(
            symbol="000001",
            name="旧名称",
            asset_type=AssetType.A_SHARE.value,
            exchange="SZ",
            listed_status="ACTIVE",
            source="OLD",
            metadata_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()
    monkeypatch.setattr(
        "app.services.universe.basic_symbol_initializer.get_settings",
        lambda: SimpleNamespace(tushare_token="token"),
    )
    monkeypatch.setitem(__import__("sys").modules, "tushare", SimpleNamespace(pro_api=lambda token: FakeTusharePro()))

    result = BasicSymbolInitializer(
        db,
        seed_payload={
            "version": "test-seed",
            "industry_theme_defaults": {"银行": "金融"},
            "symbols": {"600000": {"theme": "银行蓝筹"}},
        },
    ).rebuild_from_tushare()

    records = db.scalars(select(SymbolUniverseRecord).order_by(SymbolUniverseRecord.symbol)).all()
    assert result.total == 5
    assert result.upserted == 2
    assert result.missing_theme == 0
    assert [(record.symbol, record.name, record.exchange) for record in records] == [
        ("000001", "平安银行", "SZ"),
        ("600000", "浦发银行", "SH"),
    ]
    assert records[0].industry_board == "银行"
    assert records[0].theme == "金融"
    assert records[1].theme == "银行蓝筹"
    assert records[0].metadata_json["seed_version"] == "test-seed"
