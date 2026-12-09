import re
import unicodedata
from email.utils import getaddresses

from email_validator import EmailNotValidError, validate_email

_URL_RE = re.compile(r"https?://|www\.|\S\.(com|in|org|net|io|xyz|co|ly|me|app)\b", re.IGNORECASE)
# ZWNJ/ZWJ shape conjuncts in Indic scripts, so they are part of real names.
_KEEP = {"\u200c", "\u200d"}
_EMAIL_RE = re.compile(r"\S+@\S+")


def normalize_email(raw: str) -> str:
    return raw.strip().lower()


_NOT_IN_ADDRESS = re.compile(r'[\s,;<>"()\[\]\\]')


def single_address(raw: str) -> str | None:
    """The normalized address if `raw` is exactly one plain address, else None.

    Rejects lists (comma/semicolon), display names / angle brackets and any embedded
    whitespace (CR/LF included), so a value can never smuggle extra recipients or headers.
    """
    addr = normalize_email(raw or "")
    if not addr or _NOT_IN_ADDRESS.search(addr):
        return None
    parsed = getaddresses([addr])
    if len(parsed) != 1 or parsed[0][1] != addr:
        return None
    try:
        validate_email(addr, check_deliverability=False)
    except EmailNotValidError:
        return None
    return addr


def has_link(text: str) -> bool:
    """True when `text` contains anything that looks like a link (same rule as clean_name)."""
    return bool(_URL_RE.search(text or ""))


def strip_links(text: str) -> str:
    """Drop every whitespace-separated token that looks like a link or an address."""
    return " ".join(t for t in text.split() if not _URL_RE.search(t) and not _EMAIL_RE.search(t))


def clean_name(raw: str, max_len: int = 80) -> str:
    # Whitespace controls become spaces first so "a\nb" stays two words.
    spaced = re.sub(r"\s", " ", raw)
    # Drop only category C* (controls, format/bidi, surrogates, private use, unassigned).
    # Marks (M*) must stay: Devanagari/Tamil vowel signs are Mn/Mc.
    no_ctrl = "".join(ch for ch in spaced if ch in _KEEP or not unicodedata.category(ch).startswith("C"))
    kept = [t for t in no_ctrl.split() if not _URL_RE.search(t) and not _EMAIL_RE.search(t)]
    return " ".join(kept)[:max_len].strip()


def greeting_name(cleaned: str) -> str:
    return cleaned or "there"


def mask_email(email: str) -> str:
    local, _, domain = email.rpartition("@")
    keep = 1 if len(local) <= 2 else 2
    return f"{local[:keep]}***@{domain}"
