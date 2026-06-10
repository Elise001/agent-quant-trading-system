import os
import sys

from app.core.config import get_settings
from app.core.network import (
    BRIDGED_PROXY_MARKER,
    _proxy_url,
    apply_windows_system_proxy_settings,
    disable_process_proxy_settings,
)


def test_disable_process_proxy_settings_keeps_proxy_by_default(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:7890")
    monkeypatch.delenv("DISABLE_PROCESS_PROXY", raising=False)
    get_settings.cache_clear()

    cleared = disable_process_proxy_settings()

    assert cleared is False
    assert os.environ["HTTP_PROXY"] == "http://127.0.0.1:7890"
    assert os.environ["https_proxy"] == "http://127.0.0.1:7890"
    get_settings.cache_clear()


def test_disable_process_proxy_settings_clears_common_proxy_env_when_forced(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:7890")

    cleared = disable_process_proxy_settings(force=True)

    assert cleared is True
    assert "HTTP_PROXY" not in os.environ
    assert "https_proxy" not in os.environ
    assert os.environ["NO_PROXY"] == "*"


def test_apply_windows_system_proxy_settings_reads_enabled_registry(monkeypatch):
    if sys.platform != "win32":
        return
    monkeypatch.delenv("HTTP_PROXY", raising=False)
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("http_proxy", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)

    applied = apply_windows_system_proxy_settings()

    if applied:
        assert os.environ["HTTP_PROXY"].startswith(("http://", "https://", "socks5://"))
        assert os.environ["HTTPS_PROXY"] == os.environ["HTTP_PROXY"]


def test_proxy_url_parses_windows_multi_protocol_proxy():
    assert _proxy_url("http=proxy-a:8080;https=proxy-b:8443") == "http://proxy-b:8443"
    assert _proxy_url("proxy-c:8080") == "http://proxy-c:8080"


def test_disable_process_proxy_settings_removes_bridge_marker_when_forced(monkeypatch):
    monkeypatch.setenv(BRIDGED_PROXY_MARKER, "1")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy-a:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy-a:8080")

    disable_process_proxy_settings(force=True)

    assert BRIDGED_PROXY_MARKER not in os.environ
    assert "HTTP_PROXY" not in os.environ
    assert "HTTPS_PROXY" not in os.environ
