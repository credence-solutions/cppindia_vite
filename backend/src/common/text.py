import re
import unicodedata

_URL_RE = re.compile(r"https?://|www\.|\S\.(com|in|org|net|io|xyz|co|ly|me|app)\b", re.IGNORECASE)
# ZWNJ/ZWJ shape conjuncts in Indic scripts, so they are part of real names.
_KEEP = {"\u200c", "\u200d"}
_EMAIL_RE = re.compile(r"\S+@\S+")


def normalize_email(raw: str) -> str:
    return raw.strip().lower()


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
