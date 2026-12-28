"""Small connectivity helper for GitHub API requests.

Some ISPs/hosts return a poisoned or unreachable address for api.github.com while
github.com itself works. If the system-resolved API address is not reachable over
TCP, fall back to known GitHub API edge IPs (TLS SNI/Host headers stay api.github.com).
Can be forced with BYEBYEDIMA_GITHUB_API_IP=<ip>.
"""

from __future__ import annotations

import os
import socket
import ssl

_HOSTS = {"api.github.com", "uploads.github.com"}
_FALLBACK_IPS = ("140.82.121.6", "140.82.121.5", "140.82.113.6", "140.82.112.6")


def _tls_ok(ip: str, timeout: float = 3.0) -> bool:
    """True only if a TLS handshake with a valid GitHub API certificate succeeds.

    A plain TCP connect is not enough: poisoned DNS answers may accept TCP but
    reset/close the TLS connection (SSL UNEXPECTED_EOF).
    """
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((ip, 443), timeout=timeout) as raw:
            with ctx.wrap_socket(raw, server_hostname="api.github.com"):
                return True
    except Exception:
        return False


def install_github_dns_fallback() -> None:
    if getattr(install_github_dns_fallback, "_done", False):
        return
    install_github_dns_fallback._done = True  # type: ignore[attr-defined]
    forced = os.environ.get("BYEBYEDIMA_GITHUB_API_IP", "").strip()
    if not forced:
        # Normal path: system DNS resolves api.github.com to a reachable IP.
        try:
            infos = socket.getaddrinfo("api.github.com", 443, type=socket.SOCK_STREAM)
            if infos and _tls_ok(infos[0][4][0]):
                return
        except OSError:
            pass
        for cand in _FALLBACK_IPS:
            if _tls_ok(cand):
                forced = cand
                break
    if not forced:
        return
    original = socket.getaddrinfo

    def getaddrinfo(host, port, *args, **kwargs):  # type: ignore[no-untyped-def]
        if host in _HOSTS:
            host = forced
        return original(host, port, *args, **kwargs)

    socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]
    try:
        print(f"[github-net] api.github.com -> {forced} (DNS fallback)", flush=True)
    except Exception:
        pass
