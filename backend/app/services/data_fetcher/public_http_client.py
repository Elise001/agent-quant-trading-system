from __future__ import annotations

from typing import Any

import requests

from app.core.network import disable_process_proxy_settings, should_disable_process_proxy


class PublicHttpClient:
    def __init__(self, *, timeout: float = 10):
        disable_process_proxy_settings()
        self.timeout = timeout
        self.session = requests.Session()
        self.session.trust_env = not should_disable_process_proxy()
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
            ),
            "Accept": "application/json,text/plain,*/*",
        }

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        referer: str | None = None,
        origin: str | None = None,
        extra_headers: dict[str, str] | None = None,
        connection_close: bool = True,
    ) -> Any:
        headers = dict(self.headers)
        if extra_headers:
            headers.update(extra_headers)
        if connection_close:
            headers["Connection"] = "close"
        if referer:
            headers["Referer"] = referer
        if origin:
            headers["Origin"] = origin
        response = self.session.get(url, params=params, headers=headers, timeout=self.timeout)
        response.raise_for_status()
        if not response.encoding or response.encoding.lower() == "iso-8859-1":
            response.encoding = "utf-8"
        return response.json()

    def get_text(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        referer: str | None = None,
        origin: str | None = None,
        extra_headers: dict[str, str] | None = None,
        connection_close: bool = True,
    ) -> str:
        headers = dict(self.headers)
        if extra_headers:
            headers.update(extra_headers)
        if connection_close:
            headers["Connection"] = "close"
        if referer:
            headers["Referer"] = referer
        if origin:
            headers["Origin"] = origin
        response = self.session.get(url, params=params, headers=headers, timeout=self.timeout)
        response.raise_for_status()
        response.encoding = response.encoding or "utf-8"
        return response.text
