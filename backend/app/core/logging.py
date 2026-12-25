import json
import logging
import re
from contextvars import ContextVar

correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="-")

_SENSITIVE_PATTERNS = [
    (re.compile(r'("(?:password|passwd|pwd)"\s*:\s*)"[^"]*"', re.I), r'\1"[REDACTED]"'),
    (re.compile(r'("(?:session_token|access_token|token|secret|secret_key|api_key|authorization)"\s*:\s*)"[^"]*"', re.I), r'\1"[REDACTED]"'),
    (re.compile(r'("(?:patient_name|member_name|date_of_birth|dob|diagnosis|address|phone)"\s*:\s*)"[^"]*"', re.I), r'\1"[REDACTED]"'),
    (re.compile(r"(SessionToken>)[^<]+(<)", re.I), r"\1[REDACTED]\2"),
    (re.compile(r"(Password>)[^<]+(<)", re.I), r"\1[REDACTED]\2"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.I), r"\1[REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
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
