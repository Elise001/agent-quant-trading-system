from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.beginner_scope import (
    is_normal_listed_status,
    is_normal_stock_name_allowed,
    validate_beginner_price,
    validate_beginner_symbol,
)
from app.core.enums import AssetType, BatchStatus, ScanType, Timeframe
from app.core.time import beijing_now
from app.db.models import LeaderCandidateRecord, MarketDailyQuoteRecord, ScanJobItemRecord, ScanJobRecord
from app.schemas.common import new_run_id
from app.services.candidate_lifecycle_service import CandidateLifecycleService
from app.services.daily_feature_window_service import DailyFeatureWindowService
from app.services.data_fetcher.base import MarketDataFetcher
from app.services.data_fetcher.batch_realtime import (
    MairuiBatchFetcher,
    MootdxQuoteFetcher,
    TencentQuoteSnapshotFallback,
)
from app.services.data_fetcher.quota import DataSourceQuotaExceeded
from app.services.data_fetcher.quota_usage import DataSourceQuotaUsageService
from app.services.wyckoff_dynamic_policy_service import WyckoffDynamicPolicyService
from app.services.wyckoff_funnel_service import WyckoffFunnelService


@dataclass
class ScanCandidate:
    symbol: str
    asset_type: AssetType
    name: str | None
    sector: str
    quote: MarketDailyQuoteRecord
    sector_rank: int
    sector_candidate_rank: int
    local_score: float
    evidence: dict[str, Any] = field(default_factory=dict)
    quote_payload: dict[str, Any] | None = None
    mydata_payload: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)


class DailyLeaderScanExecutor:
    HOT_SECTOR_LIMIT = 6
    CANDIDATES_PER_SECTOR = 10
    QUOTE_LIMIT = 20
    MYDATA_LIMIT = 30
    STRUCTURE_CANDIDATE_LIMIT = 60
    FINAL_LEADER_LIMIT = 20
    TRADING_SESSION_DAILY_LIMITS = {
        "MAIRUI_MYDATA": 200,
    }

    def __init__(
        self,
        db: Session,
        *,
        quote_fetcher: MarketDataFetcher | None = None,
        snapshot_fetcher: MarketDataFetcher | None = None,
        mydata_fetcher: MarketDataFetcher | None = None,
        quota_service: DataSourceQuotaUsageService | None = None,
    ):
        self.db = db
        self.quote_fetcher = quote_fetcher or MootdxQuoteFetcher()
        self.snapshot_fetcher = snapshot_fetcher or TencentQuoteSnapshotFallback()
        self.mydata_fetcher = mydata_fetcher or MairuiBatchFetcher()
        self.feature_window_service = DailyFeatureWindowService(db, history_providers=[])
        self.wyckoff_funnel_service = WyckoffFunnelService(db)
        self.candidate_lifecycle_service = CandidateLifecycleService(db)
        self.quota_service = quota_service or DataSourceQuotaUsageService(
            db,
            daily_limits=self.TRADING_SESSION_DAILY_LIMITS,
        )

    def run(self, scan_id: str) -> dict[str, Any]:
        job = self.db.scalar(select(ScanJobRecord).where(ScanJobRecord.scan_id == scan_id))
        if job is None:
            raise ValueError(f"scan job not found: {scan_id}")
        if job.scan_type != ScanType.LEADER_DISCOVERY.value:
            return self._fail_job(job, f"Unsupported daily leader scan type: {job.scan_type}")

        job.status = BatchStatus.RUNNING.value
        job.started_at = job.started_at or beijing_now()
        job.error_message = None
        self.db.commit()

        try:
            candidates, trade_date = self._build_candidates(job)
            if not candidates:
                return self._fail_job(job, "本地宽表未能生成热点板块候选，请先执行全量行情刷新。")

            self._replace_scan_items(job, candidates, trade_date)
            self._run_quote_validation(job, candidates, trade_date)
            self._run_mydata_enrichment(job, candidates, trade_date)
            leaders = self._write_leaders(job, candidates)
        except Exception as exc:
            self.db.rollback()
            job = self.db.scalar(select(ScanJobRecord).where(ScanJobRecord.scan_id == scan_id))
            if job is None:
                raise
            return self._fail_job(job, str(exc))

        success_count = len(leaders)
        failed_count = len([candidate for candidate in candidates if candidate.errors])
        job = self.db.scalar(select(ScanJobRecord).where(ScanJobRecord.scan_id == scan_id))
        if job is None:
            raise ValueError(f"scan job not found: {scan_id}")
        job.success_items = success_count
        job.failed_items = failed_count
        job.finished_at = beijing_now()
        job.status = BatchStatus.SUCCESS.value if leaders else BatchStatus.FAILED.value
        if failed_count and leaders:
            job.status = BatchStatus.PARTIAL_SUCCESS.value
        if not leaders:
            job.error_message = "未生成龙头候选。"
        scope = dict(job.scope_json or {})
        scope["leader_scan"] = {
            **scope.get("leader_scan", {}),
            "trade_date": trade_date.isoformat(),
            "candidate_count": len(candidates),
            "leader_count": len(leaders),
            "hot_sector_limit": self.HOT_SECTOR_LIMIT,
            "candidates_per_sector": self.CANDIDATES_PER_SECTOR,
            "mydata_limit": self.MYDATA_LIMIT,
        }
        job.scope_json = scope
        self.db.commit()
        return {"scan_id": scan_id, "status": job.status}

    def _build_candidates(self, job: ScanJobRecord) -> tuple[list[ScanCandidate], date]:
        scope = dict(job.scope_json or {})
        requested_trade_date = self._date_from_scope(scope.get("trade_date"))
        trade_date = requested_trade_date or self.db.scalar(select(func.max(MarketDailyQuoteRecord.trade_date)))
        if trade_date is None:
            return [], requested_trade_date or date.today()

        records = self.db.scalars(
            select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.trade_date == trade_date)
        ).all()
        if not records:
            return [], trade_date

        manual_mode = scope.get("mode") == "manual"
        requested_symbols = set(scope.get("manual_symbols") or [])
        if manual_mode and requested_symbols:
            records = [record for record in records if record.symbol in requested_symbols]

        sector_buckets: dict[str, list[MarketDailyQuoteRecord]] = {}
        for record in records:
            if not self._is_eligible_record(record):
                continue
            sector = self._sector_key(record)
            if not sector:
                continue
            sector_buckets.setdefault(sector, []).append(record)

        ranked_sectors = sorted(
            ((sector, self._sector_score(items), items) for sector, items in sector_buckets.items() if items),
            key=lambda item: item[1],
            reverse=True,
        )[: self.HOT_SECTOR_LIMIT]

        candidates: list[ScanCandidate] = []
        seen: set[str] = set()
        for sector_rank, (sector, sector_score, items) in enumerate(ranked_sectors, start=1):
            ranked_items = sorted(items, key=self._local_candidate_score, reverse=True)[: self.CANDIDATES_PER_SECTOR]
            for candidate_rank, record in enumerate(ranked_items, start=1):
                if record.symbol in seen:
                    continue
                seen.add(record.symbol)
                structure = self._structure_evidence(record, trade_date)
                candidates.append(
                    ScanCandidate(
                        symbol=record.symbol,
                        asset_type=AssetType(record.asset_type),
                        name=record.name,
                        sector=sector,
                        quote=record,
                        sector_rank=sector_rank,
                        sector_candidate_rank=candidate_rank,
                        local_score=self._local_candidate_score(record),
                        evidence={
                            "sector_score": round(sector_score, 4),
                            "local_quote": self._quote_evidence(record),
                            **structure,
                        },
                    )
                )
        candidates.sort(
            key=lambda item: (
                self._structure_score_from_evidence(item.evidence),
                item.local_score,
            ),
            reverse=True,
        )
        return candidates, trade_date

    def _replace_scan_items(self, job: ScanJobRecord, candidates: list[ScanCandidate], trade_date: date) -> None:
        self.db.execute(delete(ScanJobItemRecord).where(ScanJobItemRecord.scan_id == job.scan_id))
        self.db.execute(delete(LeaderCandidateRecord).where(LeaderCandidateRecord.scan_id == job.scan_id))
        self.db.add_all(
            ScanJobItemRecord(
                scan_id=job.scan_id,
                symbol=candidate.symbol,
                asset_type=candidate.asset_type.value,
                run_id=new_run_id(),
                status=BatchStatus.PENDING.value,
                context_json={
                    "timeframe": Timeframe.DAY_1.value,
                    "trade_date": trade_date.isoformat(),
                    "sector": candidate.sector,
                    "sector_rank": candidate.sector_rank,
                    "sector_candidate_rank": candidate.sector_candidate_rank,
                    "local_score": candidate.local_score,
                },
            )
            for candidate in candidates
        )
        job.total_items = len(candidates)
        scope = dict(job.scope_json or {})
        scope["leader_scan"] = {
            "trade_date": trade_date.isoformat(),
            "hot_sector_limit": self.HOT_SECTOR_LIMIT,
            "candidates_per_sector": self.CANDIDATES_PER_SECTOR,
            "initial_candidate_count": len(candidates),
            "external_budget": {
                "mootdx_quote": self.QUOTE_LIMIT,
                "tencent_snapshot": self.QUOTE_LIMIT,
                "mydata_request_count": self.MYDATA_LIMIT * 2,
            },
        }
        job.scope_json = scope
        self.db.commit()

    def _run_quote_validation(self, job: ScanJobRecord, candidates: list[ScanCandidate], trade_date: date) -> None:
        for candidate in candidates[: self.QUOTE_LIMIT]:
            payload = self._fetch_with_quota(
                self.quote_fetcher,
                candidate.symbol,
                candidate.asset_type,
                trade_date,
                job=job,
                endpoint="quote",
            )
            if payload is None or not self._has_quote_fields(payload):
                snapshot = self._fetch_with_quota(
                    self.snapshot_fetcher,
                    candidate.symbol,
                    candidate.asset_type,
                    trade_date,
                    job=job,
                    endpoint="quote_snapshot",
                )
                payload = snapshot or payload
            candidate.quote_payload = payload
            if payload is None:
                candidate.errors.append("quote validation failed")

    def _run_mydata_enrichment(self, job: ScanJobRecord, candidates: list[ScanCandidate], trade_date: date) -> None:
        for candidate in sorted(candidates, key=lambda item: item.local_score, reverse=True)[: self.MYDATA_LIMIT]:
            payload = self._fetch_with_quota(
                self.mydata_fetcher,
                candidate.symbol,
                candidate.asset_type,
                trade_date,
                job=job,
                endpoint="daily_moneyflow",
            )
            candidate.mydata_payload = payload
            if payload is None:
                candidate.errors.append("MyData enrichment failed")

    def _write_leaders(self, job: ScanJobRecord, candidates: list[ScanCandidate]) -> list[LeaderCandidateRecord]:
        self.db.execute(delete(LeaderCandidateRecord).where(LeaderCandidateRecord.scan_id == job.scan_id))
        item_by_symbol = {
            item.symbol: item
            for item in self.db.scalars(select(ScanJobItemRecord).where(ScanJobItemRecord.scan_id == job.scan_id)).all()
        }
        structured = sorted(
            candidates,
            key=lambda item: (
                self._structure_score_from_evidence(item.evidence),
                item.local_score,
            ),
            reverse=True,
        )[: self.STRUCTURE_CANDIDATE_LIMIT]
        all_scored = sorted(
            ((candidate, *self._leader_score(candidate)) for candidate in structured),
            key=lambda item: item[1],
            reverse=True,
        )
        static_scored = all_scored[: self.FINAL_LEADER_LIMIT]
        market_regime = str(
            (
                ((structured[0].evidence.get("wyckoff_funnel") or {}).get("market_regime") or {}).get("regime")
                if structured
                else None
            )
            or "CAUTION"
        )
        policy_service = WyckoffDynamicPolicyService(self.db)
        allocation = policy_service.allocate(
            [
                {
                    "symbol": candidate.symbol,
                    "score": score,
                    "signal_type": self._wyckoff_signal_from_evidence(candidate.evidence),
                    "channel": str((candidate.evidence.get("wyckoff_funnel") or {}).get("channel") or "WEAK"),
                }
                for candidate, score, _reason in all_scored
            ],
            total_cap=self.FINAL_LEADER_LIMIT,
            market_regime=market_regime,
        )
        selected_by_symbol = {row["symbol"]: row for row in allocation["selected"]}
        scored = [
            (
                candidate,
                float(selected_by_symbol[candidate.symbol]["dynamic_score"]),
                {
                    **reason,
                    "dynamic_policy": {
                        "track": selected_by_symbol[candidate.symbol]["track"],
                        "weight": selected_by_symbol[candidate.symbol]["dynamic_weight"],
                    },
                },
            )
            for candidate, _score, reason in all_scored
            if candidate.symbol in selected_by_symbol
        ]
        scored.sort(key=lambda item: item[1], reverse=True)
        policy_service.audit(
            trade_date=candidates[0].quote.trade_date if candidates else date.today(),
            source_run_id=job.scan_id,
            static_rows=[{"symbol": item[0].symbol} for item in static_scored],
            dynamic_rows=[{"symbol": item[0].symbol} for item in scored],
            policy=allocation["track_allocation"],
        )
        funnel_run = self.wyckoff_funnel_service.create_funnel_run(
            trade_date=candidates[0].quote.trade_date if candidates else date.today(),
            source_module="LEADER_SCAN",
            candidates=[{"symbol": item.symbol} for item in candidates],
            selected=[{"symbol": item[0].symbol, "score": item[1]} for item in scored],
        )
        selected_symbols = {item[0].symbol for item in scored}
        lifecycle_rows = []
        for candidate in candidates[:60]:
            lifecycle_rows.append(
                {
                    "symbol": candidate.symbol,
                    "rank_score": candidate.local_score,
                    "candidate_tier": "STAGE" if candidate.symbol in selected_symbols else "OBSERVATION",
                    "channel_profile": candidate.evidence.get("channel_profile"),
                    "wyckoff_funnel": candidate.evidence.get("wyckoff_funnel") or {},
                }
            )
        self.candidate_lifecycle_service.record_phase(
            trade_date=candidates[0].quote.trade_date if candidates else date.today(),
            phase="PRE_MARKET",
            rows=lifecycle_rows,
            source_run_id=job.scan_id,
        )
        for symbol, item in item_by_symbol.items():
            if symbol not in selected_symbols:
                item.status = BatchStatus.SKIPPED.value
                item.error_message = "结构漏斗排序未进入最终候选。"
                item.finished_at = beijing_now()
        leaders: list[LeaderCandidateRecord] = []
        for candidate, score, reason in scored:
            item = item_by_symbol.get(candidate.symbol)
            if item is not None:
                item.status = BatchStatus.SUCCESS.value
                item.error_message = "; ".join(candidate.errors) if candidate.errors else None
                item.finished_at = beijing_now()
                item.context_json = {**(item.context_json or {}), "leader_reason": reason, "rank_score": score}
            leaders.append(
                LeaderCandidateRecord(
                    scan_id=job.scan_id,
                    symbol=candidate.symbol,
                    asset_type=candidate.asset_type.value,
                    sector=candidate.sector,
                    theme=candidate.quote.concept,
                    rank_score=score,
                    reason_json=reason,
                    latest_run_id=item.run_id if item is not None else None,
                )
            )
            raw = candidate.evidence.get("raw_data") if isinstance(candidate.evidence.get("raw_data"), dict) else {}
            self.wyckoff_funnel_service.record_signal_events(
                source_run_id=job.scan_id,
                source_module="LEADER_SCAN",
                symbol=candidate.symbol,
                trade_date=candidate.quote.trade_date,
                raw_data=raw,
                funnel_run_id=funnel_run.run_id,
                reference_price=candidate.quote.latest_price,
            )
        self.db.add_all(leaders)
        self.db.commit()
        return leaders

    def _fetch_with_quota(
        self,
        fetcher: MarketDataFetcher,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        *,
        job: ScanJobRecord,
        endpoint: str,
    ) -> dict[str, Any] | None:
        source = str(getattr(fetcher, "source_name", fetcher.__class__.__name__))
        expected_request_count = {"MAIRUI_MYDATA": 2}.get(source, 1)
        try:
            self.quota_service.ensure_available(source, request_count=expected_request_count, quota_date=trade_date)
        except DataSourceQuotaExceeded:
            return None
        try:
            payload = fetcher.fetch_daily(symbol, asset_type, trade_date)
        except Exception as exc:
            self.quota_service.record(
                source=source,
                endpoint=endpoint,
                scope="leader_scan",
                request_count=1,
                status="FAILED",
                quota_date=trade_date,
                job_id=job.scan_id,
                error_message=str(exc),
            )
            return None
        request_count = self._request_count(payload)
        record_source = self._quota_source(source, payload)
        self.quota_service.record(
            source=record_source,
            endpoint=endpoint,
            scope="leader_scan",
            request_count=request_count,
            status="SUCCESS",
            quota_date=trade_date,
            job_id=job.scan_id,
        )
        return payload

    def _leader_score(self, candidate: ScanCandidate) -> tuple[float, dict[str, Any]]:
        local = self._clamp(candidate.local_score)
        activity = self._clamp((self._number(candidate.quote.turnover_amount) or 0) / 100000000 * 10)
        structure_score = self._structure_score_from_evidence(candidate.evidence)
        mydata = self._mydata_score(candidate.mydata_payload)
        penalty = 15.0 if candidate.errors else 0.0
        score = self._clamp(
            local * 0.24 + activity * 0.12 + structure_score * 0.34 + mydata * 0.22 + (100 - penalty) * 0.08
        )
        if self._wyckoff_signal_from_evidence(candidate.evidence) == "OVERHEATED":
            score = self._clamp(score - 18)
        reason = {
            "sector": candidate.sector,
            "sector_rank": candidate.sector_rank,
            "sector_candidate_rank": candidate.sector_candidate_rank,
            "score_parts": {
                "price_strength": round(local, 4),
                "activity": round(activity, 4),
                "structure": round(structure_score, 4),
                "mydata": round(mydata, 4),
                "quality": round(100 - penalty, 4),
            },
            "sources": {
                "quote": self._source(candidate.quote_payload),
                "mydata": self._source(candidate.mydata_payload),
            },
            "coverage": {
                "quote": self._has_quote_fields(candidate.quote_payload or {}),
                "mydata": candidate.mydata_payload is not None,
            },
            "moneyflow": self._moneyflow_evidence(candidate),
            "channel_profile": candidate.evidence.get("channel_profile"),
            "wyckoff": candidate.evidence.get("wyckoff"),
            "feature_window": candidate.evidence.get("feature_window"),
            "structure_score": structure_score,
            "signal_tags": (candidate.evidence.get("wyckoff") or {}).get("signal_tags")
            if isinstance(candidate.evidence.get("wyckoff"), dict)
            else [],
            "signal_summary": candidate.evidence.get("signal_summary"),
            "wyckoff_funnel": candidate.evidence.get("wyckoff_funnel"),
            "market_regime": candidate.evidence.get("market_regime"),
            "errors": candidate.errors,
            "local_evidence": candidate.evidence,
        }
        return round(score, 4), reason

    def _moneyflow_evidence(self, candidate: ScanCandidate) -> dict[str, Any]:
        mydata_flow = self._number((candidate.mydata_payload or {}).get("main_net_inflow"))
        if mydata_flow is not None:
            return {
                "main_net_inflow": mydata_flow,
                "source": self._source(candidate.mydata_payload) or "MAIRUI_MYDATA",
                "trade_date": (candidate.mydata_payload or {}).get("moneyflow_trade_date")
                or (candidate.mydata_payload or {}).get("trade_date"),
            }
        return {
            "main_net_inflow": candidate.quote.main_net_inflow,
            "source": candidate.quote.source,
            "trade_date": candidate.quote.trade_date.isoformat() if candidate.quote.trade_date else None,
        }

    def _is_eligible_record(self, record: MarketDailyQuoteRecord) -> bool:
        if record.latest_price is None or record.volume is None or record.turnover_amount is None:
            return False
        if self._is_pre_market_chase_risk(record.change_pct):
            return False
        try:
            validate_beginner_symbol(record.symbol, AssetType(record.asset_type))
            validate_beginner_price({"latest_price": record.latest_price, "symbol": record.symbol})
        except Exception:
            return False
        return is_normal_stock_name_allowed(record.name, AssetType(record.asset_type)) and is_normal_listed_status(
            "ACTIVE"
        )

    def _sector_key(self, record: MarketDailyQuoteRecord) -> str | None:
        return record.sector or record.industry or record.concept

    def _sector_score(self, records: list[MarketDailyQuoteRecord]) -> float:
        avg_change = sum(self._number(record.change_pct) or 0 for record in records) / max(len(records), 1)
        positive_count = len([record for record in records if (self._number(record.change_pct) or 0) > 0])
        strong_count = len([record for record in records if (self._number(record.change_pct) or 0) >= 7])
        turnover = sum(self._number(record.turnover_amount) or 0 for record in records) / 100000000
        inflow = sum(self._number(record.main_net_inflow) or 0 for record in records) / 100000000
        return avg_change * 8 + positive_count * 3 + strong_count * 8 + turnover * 0.8 + inflow * 2

    def _local_candidate_score(self, record: MarketDailyQuoteRecord) -> float:
        raw = record.raw_data_json if isinstance(record.raw_data_json, dict) else {}
        channel = raw.get("channel_profile") if isinstance(raw.get("channel_profile"), dict) else {}
        wyckoff = raw.get("wyckoff") if isinstance(raw.get("wyckoff"), dict) else {}
        structure_score = self._number(channel.get("structure_score")) or 45.0
        signal = str(wyckoff.get("primary_signal") or "")
        structure_bonus = (structure_score - 50) * 0.8
        if signal in {"SPRING_LITE", "SOS_LITE", "LPS_LITE", "COMPRESSION"}:
            structure_bonus += 12
        if signal == "OVERHEATED" or channel.get("primary_channel") == "OVERHEATED":
            structure_bonus -= 35
        chase_penalty = 45 if self._is_pre_market_chase_risk(record.change_pct) else 0
        return (
            (self._number(record.change_pct) or 0) * 8
            + (self._number(record.volume_ratio) or 1) * 4
            + (self._number(record.turnover_rate) or 0) * 2
            + (self._number(record.turnover_amount) or 0) / 100000000 * 5
            + max((self._number(record.main_net_inflow) or 0) / 100000000 * 8, -20)
            + structure_bonus
            - chase_penalty
        )

    def _is_pre_market_chase_risk(self, change_pct: Any) -> bool:
        value = self._number(change_pct)
        return value is not None and value >= 9.5

    def _structure_evidence(self, record: MarketDailyQuoteRecord, trade_date: date) -> dict[str, Any]:
        normalized = {
            "latest_price": record.latest_price,
            "close": record.latest_price,
            "volume": record.volume,
            "amount": record.turnover_amount,
            "turnover_amount": record.turnover_amount,
            "change_pct": record.change_pct,
            "turnover_rate": record.turnover_rate,
            "volume_ratio": record.volume_ratio,
            "raw_data": dict(record.raw_data_json or {}),
        }
        enriched = self.feature_window_service.enrich_normalized(
            symbol=record.symbol,
            asset_type=AssetType(record.asset_type),
            trade_date=trade_date,
            normalized=normalized,
            persist=True,
        )
        enriched = self.wyckoff_funnel_service.enrich_normalized(
            symbol=record.symbol,
            asset_type=AssetType(record.asset_type),
            trade_date=trade_date,
            normalized=enriched,
        )
        raw = enriched.get("raw_data") if isinstance(enriched.get("raw_data"), dict) else {}
        return {
            "feature_window": raw.get("feature_window"),
            "wyckoff": raw.get("wyckoff"),
            "channel_profile": raw.get("channel_profile"),
            "signal_summary": raw.get("signal_summary"),
            "wyckoff_funnel": raw.get("wyckoff_funnel"),
            "market_regime": raw.get("market_regime"),
            "raw_data": raw,
        }

    def _structure_score_from_evidence(self, evidence: dict[str, Any]) -> float:
        channel = evidence.get("channel_profile") if isinstance(evidence.get("channel_profile"), dict) else {}
        score = self._number(channel.get("structure_score"))
        return self._clamp(score if score is not None else 45.0)

    def _wyckoff_signal_from_evidence(self, evidence: dict[str, Any]) -> str:
        wyckoff = evidence.get("wyckoff") if isinstance(evidence.get("wyckoff"), dict) else {}
        return str(wyckoff.get("primary_signal") or "")

    def _mydata_score(self, payload: dict[str, Any] | None) -> float:
        if not payload:
            return 0.0
        return self._clamp(
            45
            + (self._number(payload.get("change_pct")) or 0) * 4
            + (10 if payload.get("close_above_ma20") else 0)
            + max((self._number(payload.get("main_net_inflow")) or 0) / 100000000 * 20, -20)
        )

    def _quote_evidence(self, record: MarketDailyQuoteRecord) -> dict[str, Any]:
        return {
            "change_pct": record.change_pct,
            "turnover_amount": record.turnover_amount,
            "main_net_inflow": record.main_net_inflow,
            "volume_ratio": record.volume_ratio,
            "turnover_rate": record.turnover_rate,
        }

    def _has_quote_fields(self, payload: dict[str, Any]) -> bool:
        return bool(
            payload.get("latest_price") is not None
            and payload.get("volume") is not None
            and payload.get("amount") is not None
        )

    def _request_count(self, payload: dict[str, Any]) -> int:
        raw_data = payload.get("raw_data") if isinstance(payload.get("raw_data"), dict) else {}
        try:
            return max(1, int(raw_data.get("request_count") or 1))
        except (TypeError, ValueError):
            return 1

    def _quota_source(self, source: str, payload: dict[str, Any]) -> str:
        if source != "MAIRUI_MYDATA":
            return source
        raw_data = payload.get("raw_data") if isinstance(payload.get("raw_data"), dict) else {}
        slot = raw_data.get("mydata_token_slot")
        if slot in {"primary", "secondary", "tertiary"}:
            return f"{source}:{slot}"
        return source

    def _source(self, payload: dict[str, Any] | None) -> str | None:
        return str(payload.get("source")) if payload and payload.get("source") else None

    def _string_from_payload(self, payload: dict[str, Any] | None, key: str) -> str | None:
        value = payload.get(key) if payload else None
        return str(value) if value else None

    def _date_from_scope(self, value: Any) -> date | None:
        if isinstance(value, date):
            return value
        if isinstance(value, str) and value:
            return date.fromisoformat(value)
        return None

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _clamp(self, value: float, low: float = 0.0, high: float = 100.0) -> float:
        return min(high, max(low, value))

    def _fail_job(self, job: ScanJobRecord, message: str) -> dict[str, Any]:
        job.status = BatchStatus.FAILED.value
        job.failed_items = max(job.failed_items, 1)
        job.error_message = message
        job.finished_at = beijing_now()
        self.db.commit()
        return {"scan_id": job.scan_id, "status": job.status}
