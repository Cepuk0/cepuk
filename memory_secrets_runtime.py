"""Hides passwords, tokens and keys in a text before it is stored or shown."""

import re


def redact_secrets(text: str) -> str:
    """Replace secrets in text with [СКРЫТО]."""
    if not isinstance(text, str):
        return text

    # Match various secret patterns
    patterns = [
        r"(?i)(password|passwd|pass|pin)\s*[:=]\s*[^\s]+",  # password: value
        r"(?i)(token|api[-_]?key|secret|key)\s*[:=]\s*[^\s]+",
        r"(?i)(sk-)[a-zA-Z0-9]{20,}",  # OpenAI-like secret keys
        r"(?i)(ghp_|gho_|ghu_|ghs_|gho_)[a-zA-Z0-9]{36}",  # GitHub tokens
        r"[a-zA-Z0-9+/]{32,}(?:={0,2})\b",  # Base64 strings (at least 32 chars)
        r"(?i)-----BEGIN.*?KEY-----[\s\S]*?-----END.*?KEY-----",  # Private keys
        # keyword, up to 40 chars of words, then a separator (: = — – or spaced -), then the value
        r"(?i)\b(пароль|парол[яеюи]|password|passwd|пин-?код|pin|токен|token|секрет|secret|api[ _-]?key|ключ)\b"
        r"[^\n:=—–]{0,40}?(?::|=|—|–|\s-\s)\s*[^\s\n]+",
    ]

    result = text
    for pattern in patterns:
        result = re.sub(pattern, "[СКРЫТО]", result, flags=re.IGNORECASE)

    return result
