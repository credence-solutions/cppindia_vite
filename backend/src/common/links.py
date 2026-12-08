import ipaddress
import re
from urllib.parse import urlparse

_HOST_RE = re.compile(r"[a-z0-9.-]+")
_LINK_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"']+", re.IGNORECASE)


def is_allowed_url(url: str, allowed_domains: list[str]) -> bool:
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        _ = parsed.port  # raises on a malformed port
    except ValueError:
        return False
    if parsed.scheme != "https" or not host:
        return False
    # Browsers treat "\\" as "/" and ignore control chars/whitespace, so reject them outright.
    if "\\" in url or any(ch.isspace() or not ch.isprintable() for ch in url):
        return False
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    host = host.lower().rstrip(".")
    if not _HOST_RE.fullmatch(host):
        return False
    return any(host == d.lower() or host.endswith("." + d.lower()) for d in allowed_domains)


def find_disallowed_links(text: str, allowed_domains: list[str]) -> list[str]:
    links = (m.group(0).rstrip(".,;:!?)]}") for m in _LINK_RE.finditer(text))
    return [link for link in links if not is_allowed_url(link, allowed_domains)]
