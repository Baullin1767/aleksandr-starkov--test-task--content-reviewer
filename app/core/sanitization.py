import re


EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
SECRET_PAIR_RE = re.compile(
    r"(?i)\b(token|secret|api[_-]?key|access[_-]?key|signed[_-]?url|storage[_-]?key)"
    r"\s*[:=]\s*[^\s,;]+"
)
LONG_KEY_RE = re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")


def sanitize_value(value):
    if value is None:
        return None
    if isinstance(value, str):
        sanitized = EMAIL_RE.sub("[redacted-email]", value)
        sanitized = URL_RE.sub("[redacted-url]", sanitized)
        sanitized = SECRET_PAIR_RE.sub(lambda m: f"{m.group(1)}=[redacted-secret]", sanitized)
        sanitized = LONG_KEY_RE.sub("[redacted-secret]", sanitized)
        return sanitized
    if isinstance(value, list):
        return [sanitize_value(item) for item in value]
    if isinstance(value, dict):
        return {key: sanitize_value(item) for key, item in value.items()}
    return value

