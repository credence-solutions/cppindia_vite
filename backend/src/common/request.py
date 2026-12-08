from fastapi import Request

from src.settings import get_settings


def client_ip(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    if host in get_settings().trusted_proxies:
        xff = request.headers.get("x-forwarded-for", "")
        first = xff.split(",")[0].strip()
        if first:
            return first
    return host
