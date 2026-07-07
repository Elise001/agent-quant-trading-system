from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from time import perf_counter
from typing import Any

import httpx

from app.core.config import get_settings


class IfindDataError(RuntimeError):
    """Raised when the iFinD HTTP research bridge cannot return usable data."""


@dataclass(frozen=True)
class IfindResponse:
    endpoint: str
    payload: dict[str, Any]
    duration_ms: int
    data_volume: Any = None


class IfindHttpClient:
    """iFinD HTTP API client for gated research-source workflows.

    The client deliberately keeps credentials in environment variables and never
    exposes token values in returned payloads or errors.
    """

    source_name = "IFIND_RESEARCH_SOURCE"
    default_timeout_seconds = 20.0

    def __init__(
        self,
        *,
        access_token: str | None = None,
        refresh_token: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
    ):
        settings = get_settings()
        self.access_token = access_token if access_token is not None else settings.ifind_access_token
        self.refresh_token = refresh_token if refresh_token is not None else settings.ifind_refresh_token
        self.base_url = (base_url or settings.ifind_base_url).rstrip("/")
        self.timeout_seconds = timeout_seconds or self.default_timeout_seconds

    def configured(self) -> bool:
        return bool(self.access_token or self.refresh_token)

    def get_current_access_token(self) -> dict[str, Any]:
        started = perf_counter()
        token = self._refresh_access_token()
        return {
            "status": "TOKEN_AVAILABLE" if token else "TOKEN_RESPONSE_WITHOUT_ACCESS_TOKEN",
            "access_token_present": bool(token),
            "duration_ms": int((perf_counter() - started) * 1000),
        }

    def smart_stock_picking(self, *, searchstring: str, searchtype: str = "stock") -> IfindResponse:
        return self._post(
            "smart_stock_picking",
            {
                "searchstring": searchstring,
                "searchtype": searchtype,
            },
        )

    def data_pool(
        self,
        *,
        reportname: str,
        functionpara: dict[str, Any],
        outputpara: str,
    ) -> IfindResponse:
        return self._post(
            "data_pool",
            {
                "reportname": reportname,
                "functionpara": functionpara,
                "outputpara": outputpara,
            },
        )

    def basic_data_service(self, *, codes: str, indipara: list[dict[str, Any]]) -> IfindResponse:
        return self._post(
            "basic_data_service",
            {
                "codes": codes,
                "indipara": indipara,
            },
        )

    def date_sequence(
        self,
        *,
        codes: str,
        indipara: list[dict[str, Any]],
        startdate: date | str,
        enddate: date | str,
        functionpara: dict[str, Any] | None = None,
    ) -> IfindResponse:
        return self._post(
            "date_sequence",
            {
                "codes": codes,
                "startdate": self._date_text(startdate),
                "enddate": self._date_text(enddate),
                "functionpara": functionpara or {"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
                "indipara": indipara,
            },
        )

    def report_query(
        self,
        *,
        codes: str = "",
        functionpara: dict[str, Any] | None = None,
        outputpara: str = "reportDate:Y,thscode:Y,secName:Y,ctime:Y,reportTitle:Y,pdfURL:Y,seq:Y",
    ) -> IfindResponse:
        return self._post(
            "report_query",
            {
                "codes": codes,
                "functionpara": functionpara or {},
                "outputpara": outputpara,
            },
        )

    def real_time_quotation(self, *, codes: str, indicators: str) -> IfindResponse:
        return self._post(
            "real_time_quotation",
            {
                "codes": codes,
                "indicators": indicators,
            },
        )

    def history_quotation(
        self,
        *,
        codes: str,
        indicators: str,
        startdate: date | str,
        enddate: date | str,
        functionpara: dict[str, Any] | None = None,
    ) -> IfindResponse:
        return self._post(
            "cmd_history_quotation",
            {
                "codes": codes,
                "indicators": indicators,
                "startdate": self._date_text(startdate),
                "enddate": self._date_text(enddate),
                "functionpara": functionpara or {"CPS": "2", "Fill": "Blank"},
            },
        )

    def trade_dates(
        self,
        *,
        startdate: date | str,
        enddate: date | str,
        marketcode: str = "212001",
        functionpara: dict[str, Any] | None = None,
    ) -> IfindResponse:
        return self._post(
            "get_trade_dates",
            {
                "marketcode": marketcode,
                "functionpara": functionpara
                or {
                    "mode": "1",
                    "dateType": "0",
                    "period": "D",
                    "dateFormat": "0",
                },
                "startdate": self._date_text(startdate),
                "enddate": self._date_text(enddate),
            },
        )

    def data_volume(self) -> IfindResponse:
        return self._post("get_data_volume", {})

    def _post(self, endpoint: str, payload: dict[str, Any]) -> IfindResponse:
        token = self._access_token()
        if not token:
            raise IfindDataError("IFIND_ACCESS_TOKEN is not configured")
        started = perf_counter()
        response = httpx.post(
            f"{self.base_url}/{endpoint}",
            json=payload,
            headers={"Content-Type": "application/json", "access_token": token},
            timeout=self.timeout_seconds,
        )
        result = self._checked_json(response, endpoint)
        return IfindResponse(
            endpoint=endpoint,
            payload=result,
            duration_ms=int((perf_counter() - started) * 1000),
            data_volume=result.get("dataVol"),
        )

    def _access_token(self) -> str:
        if self.access_token:
            return self.access_token
        return self._refresh_access_token()

    def _refresh_access_token(self) -> str:
        if not self.refresh_token:
            return ""
        response = httpx.post(
            f"{self.base_url}/get_access_token",
            headers={"Content-Type": "application/json", "refresh_token": self.refresh_token},
            timeout=self.timeout_seconds,
        )
        payload = self._checked_json(response, "get_access_token")
        token = str((payload.get("data") or {}).get("access_token") or payload.get("access_token") or "")
        if token:
            self.access_token = token
        return token

    def _checked_json(self, response: httpx.Response, endpoint: str) -> dict[str, Any]:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise IfindDataError(f"iFinD {endpoint} HTTP {exc.response.status_code}") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise IfindDataError(f"iFinD {endpoint} returned non-JSON response") from exc
        error_code = payload.get("errorcode")
        if error_code not in (None, "", 0, "0"):
            message = str(payload.get("errmsg") or "unknown iFinD error")[:240]
            raise IfindDataError(f"iFinD {endpoint} error {error_code}: {message}")
        return payload

    def _date_text(self, value: date | str) -> str:
        return value.isoformat() if isinstance(value, date) else str(value)

    @staticmethod
    def compact_response(response: IfindResponse) -> dict[str, Any]:
        payload = response.payload
        tables = payload.get("tables")
        table_count = len(tables) if isinstance(tables, list) else 0
        return {
            "endpoint": response.endpoint,
            "duration_ms": response.duration_ms,
            "data_volume": response.data_volume,
            "errorcode": payload.get("errorcode"),
            "table_count": table_count,
            "datatype": payload.get("datatype"),
            "perf": payload.get("perf"),
            "input_params_present": bool(payload.get("inputParams")),
            "out_params_present": bool(payload.get("outParams")),
        }
