import io
import json
import logging

from app.logging_conf import JsonFormatter, RedactingFilter


def _logger(secrets):
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter(secrets))
    log = logging.getLogger(f"redaction-test-{id(buf)}")
    log.handlers, log.propagate = [handler], False
    log.setLevel(logging.INFO)
    return log, buf


def test_secrets_are_redacted_in_message_args_and_extra_fields():
    log, buf = _logger(["SuperSecretJwtKey-123", "DbPassw0rd!"])
    log.info("token %s used", "SuperSecretJwtKey-123", extra={"extra_fields": {"url": "postgresql://u:DbPassw0rd!@h/x", "n": 5}})
    out = buf.getvalue()
    assert "SuperSecretJwtKey-123" not in out and "DbPassw0rd!" not in out
    data = json.loads(out)
    assert data["msg"] == "token *** used" and data["url"] == "postgresql://u:***@h/x" and data["n"] == 5


def test_short_values_are_not_redacted_to_avoid_mangling_logs():
    log, buf = _logger(["abc"])
    log.info("abc stays")
    assert json.loads(buf.getvalue())["msg"] == "abc stays"


def test_normal_logging_still_works_without_secrets():
    log, buf = _logger([])
    log.info("hello", extra={"extra_fields": {"k": "v"}})
    assert json.loads(buf.getvalue())["k"] == "v"
