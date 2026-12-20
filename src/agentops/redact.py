"""Keep secrets and personal data out of traces."""
import re

_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), "[api-key]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), "[api-key]"),
    (re.compile(r"\b(?:pk|sk)-lf-[A-Za-z0-9-]{8,}"), "[api-key]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
    (re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)"), "[phone]"),
]


def redact(text: str) -> str:
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text
