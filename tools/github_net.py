"""Small connectivity helper for GitHub API requests.

Some ISPs/hosts return a poisoned or unreachable address for api.github.com while
github.com itself works. For each GitHub host independently: if the system-resolved
address is not reachable over TLS, fall back to a known edge IP (TLS SNI/Host headers
stay unchanged for that host). ``uploads.github.com`` normally resolves to its own
edge (e.g. 140.82.121.13); it must NOT be redirected to the API edge, which answers
asset uploads with HTTP 400.

Can be forced for the API with BYEBYEDIMA_GITHUB_API_IP=<ip>.
"""

from __future__ import annotations

import os
import socket
import ssl

_FALLBACK_IPS: dict[str, tuple[str, ...]] = {
    "api.github.com": ("140.82.121.6", "140.82.121.5", "140.82.113.6", "140.82.112.6"),
    "uploads.github.com": ("140.82.121.13", "140.82.121.6", "140.82.121.5"),
}
_HOSTS = tuple(_FALLBACK_IPS.keys())


def _tls_ok(ip: str, host: str, timeout: float = 3.0) -> bool:
    """True only if a TLS handshake with a valid certificate for *host* succeeds.

    A plain TCP connect is not enough: poisoned DNS answers may accept TCP but
    reset/close the TLS connection (SSL UNEXPECTED_EOF).
    """
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((ip, 443), timeout=timeout) as raw:
            with ctx.wrap_socket(raw, server_hostname=host):
                return True
    except Exception:
        return False


def _system_host_ok(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    seen: set[str] = set()
    for info in infos:
        ip = str(info[4][0])
        if ip in seen:
            continue
        seen.add(ip)
        if _tls_ok(ip, host):
            return True
    return False


def install_github_dns_fallback() -> None:
    if getattr(install_github_dns_fallback, "_done", False):
        return
    install_github_dns_fallback._done = True  # type: ignore[attr-defined]
    forced = os.environ.get("BYEBYEDIMA_GITHUB_API_IP", "").strip()
    override: dict[str, str] = {}

    for host in _HOSTS:
        if host == "api.github.com" and forced:
            if _tls_ok(forced, host):
                override[host] = forced
            continue
        if _system_host_ok(host):
            continue
        for cand in _FALLBACK_IPS[host]:
            if _tls_ok(cand, host):
                override[host] = cand
                break

    if not override:
        return
    original = socket.getaddrinfo

    def getaddrinfo(host, port, *args, **kwargs):  # type: ignore[no-untyped-def]
        if host in override:
            host = override[host]
        return original(host, port, *args, **kwargs)

    socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]
    try:
        for host, ip in override.items():
            print(f"[github-net] {host} -> {ip} (DNS fallback)", flush=True)
    except Exception:
        pass
