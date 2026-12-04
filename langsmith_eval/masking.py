"""Observation boundary masking adds bare and partially masked PCI card formats."""
import re
from typing import Any

MASK_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\d{6}-[1-4]\d{6}"), "[REDACTED_ID]"),
    (re.compile(r"\b(?:\d{4}[- ]){3}\d{4}\b"), "[REDACTED_CARD]"),
    (re.compile(r"(?i)\b(cvc|cvv|보안코드)\s*[:=]?\s*\d{3,4}\b"), "[REDACTED_CVC]"),
    (re.compile(r"\b01[016789]-?\d{3,4}-?\d{4}\b"), "[REDACTED_PHONE]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[REDACTED_EMAIL]"),
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}"), "[REDACTED_KEY]"),
    (re.compile(r"(?i)((?:password|passwd|api[_-]?key|secret|비밀번호)\s*[:=]\s*)\S+"), r"\1[REDACTED_SECRET]"),
]

def core_mask_text(text: str) -> str:
    for pat, rep in MASK_RULES:
        text = pat.sub(rep, text)
    return text



def mask_text(text: str) -> str:
    """Mask core PII plus unformatted full PANs and conventional last-four PAN displays."""
    text = core_mask_text(text)
    text = re.sub(r"\b\d{13,19}\b", "[REDACTED_CARD]", text)
    return re.sub(r"(?i)(?:\*{4}|x{4})[- ]+(?:\*{4}|x{4})[- ]+(?:\*{4}|x{4})[- ]+\d{4}",
                  "[REDACTED_CARD]", text)


def masker(value: Any) -> Any:
    """Preserve JSON structure while redacting string leaves before SDK serialization."""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        sensitive = {"api_key", "password", "passwd", "secret", "authorization", "access_token", "refresh_token",
                     "token", "cvc", "cvv"}
        return {mask_text(key) if isinstance(key, str) else key:
                "[REDACTED_SECRET]" if isinstance(key, str) and key.lower().replace("-", "_") in sensitive
                else masker(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [masker(item) for item in value]
    return value


mask_any = masker

__all__ = ["masker", "mask_any", "mask_text", "MASK_RULES"]
