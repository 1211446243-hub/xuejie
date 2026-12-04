from __future__ import annotations

import re

_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{6,}", re.IGNORECASE),
    re.compile(r"Bearer\s+\S+", re.IGNORECASE),
    re.compile(r"(api[_-]?key[\"'\s:=]+)\S+", re.IGNORECASE),
)


def scrub(text: str, limit: int = 400) -> str:
    cleaned = _PATTERNS[0].sub("[已隐藏]", text)
    cleaned = _PATTERNS[1].sub("Bearer [已隐藏]", cleaned)
    cleaned = _PATTERNS[2].sub(r"\1[已隐藏]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > limit:
        return cleaned[:limit] + "…"
    return cleaned


class RedactFilter:
    def filter(self, record) -> bool:
        if isinstance(record.msg, str):
            record.msg = scrub(record.msg, limit=1000)
        if isinstance(record.args, tuple):
            record.args = tuple(scrub(item, limit=200) if isinstance(item, str) else item for item in record.args)
        return True
