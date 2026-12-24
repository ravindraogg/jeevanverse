import json
import logging
import re
from contextvars import ContextVar

correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="-")

_SENSITIVE_PATTERNS = [
    (re.compile(r'("password"\s*:\s*)"[^"]*"', re.I), r'\1"[REDACTED]"'),
    (re.compile(r'("session_token"\s*:\s*)"[^"]*"', re.I), r'\1"[REDACTED]"'),
    (re.compile(r"(SessionToken>)[^<]+(<)", re.I), r"\1[REDACTED]\2"),
    (re.compile(r"(Password>)[^<]+(<)", re.I), r"\1[REDACTED]\2"),
]


def redact_sensitive(text: str) -> str:
    for pattern, repl in _SENSITIVE_PATTERNS:
        text = pattern.sub(repl, text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": correlation_id_ctx.get(),
            "message": redact_sensitive(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
