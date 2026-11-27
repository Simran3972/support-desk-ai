import json
import logging
from typing import Iterable


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        data = {"time": self.formatTime(r), "level": r.levelname, "logger": r.name, "msg": r.getMessage()}
        data.update(getattr(r, "extra_fields", {}))
        return json.dumps(data, default=str)


class RedactingFilter(logging.Filter):
    """Last line of defence: replaces any configured secret that reaches a log line with ***."""

    def __init__(self, secrets: Iterable[str] = ()):
        super().__init__()
        self._secrets = sorted({s for s in secrets if s and len(s) >= 6}, key=len, reverse=True)

    def redact(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.redact(record.getMessage())
        record.args = ()
        fields = getattr(record, "extra_fields", None)
        if fields:
            record.extra_fields = {k: self.redact(v) if isinstance(v, str) else v for k, v in fields.items()}
        return True


def setup(level: str = "INFO", secrets: Iterable[str] = ()) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter(secrets))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
