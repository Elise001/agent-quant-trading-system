import os
import sys

from app.core.config import get_settings

PROXY_ENV_VARS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "FTP_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "ftp_proxy",
)
BRIDGED_PROXY_MARKER = "AGENT_QUANT_WINDOWS_PROXY_BRIDGED"


def should_disable_process_proxy() -> bool:
    return bool(get_settings().disable_process_proxy)


def disable_process_proxy_settings(*, force: bool = False) -> bool:
    """Clear proxies when requested; otherwise bridge Windows system proxy into env."""
    if not force and not should_disable_process_proxy():
        apply_windows_system_proxy_settings()
        return False
    for key in PROXY_ENV_VARS:
        os.environ.pop(key, None)
    os.environ.pop(BRIDGED_PROXY_MARKER, None)
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"
    return True


def apply_windows_system_proxy_settings() -> bool:
    if sys.platform != "win32":
        return False
    bridged_by_us = os.environ.get(BRIDGED_PROXY_MARKER) == "1"
    if not bridged_by_us and (os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")):
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        ) as key:
            enabled = int(winreg.QueryValueEx(key, "ProxyEnable")[0])
            proxy_server = str(winreg.QueryValueEx(key, "ProxyServer")[0] or "").strip()
            try:
                proxy_override = str(winreg.QueryValueEx(key, "ProxyOverride")[0] or "").strip()
            except FileNotFoundError:
                proxy_override = ""
    except (OSError, ValueError):
        return False
    if not enabled or not proxy_server:
        if bridged_by_us:
            _clear_bridged_proxy_settings()
        return False
    proxy_url = _proxy_url(proxy_server)
    os.environ["HTTP_PROXY"] = proxy_url
    os.environ["HTTPS_PROXY"] = proxy_url
    os.environ[BRIDGED_PROXY_MARKER] = "1"
    if proxy_override:
        no_proxy = ",".join(part.strip() for part in proxy_override.split(";") if part.strip())
        if no_proxy:
            os.environ["NO_PROXY"] = no_proxy
            os.environ["no_proxy"] = no_proxy
    return True


def _clear_bridged_proxy_settings() -> None:
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "no_proxy"):
        os.environ.pop(key, None)
    os.environ.pop(BRIDGED_PROXY_MARKER, None)


def _proxy_url(proxy_server: str) -> str:
    if "=" in proxy_server:
        parts = {}
        for segment in proxy_server.split(";"):
            if "=" in segment:
                key, value = segment.split("=", 1)
                parts[key.strip().lower()] = value.strip()
        proxy_server = parts.get("https") or parts.get("http") or next(iter(parts.values()), "")
    if proxy_server.startswith(("http://", "https://", "socks5://")):
        return proxy_server
    return f"http://{proxy_server}"
