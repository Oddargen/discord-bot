"""Format of the ``GITHUB_WEBHOOK_SECRETS`` entries.

Each entry packs the two things one webhook endpoint needs, so a secret cannot
be paired with the wrong port by mistake::

    s3cretA:@:8080, s3cretB:@:8081

The separator is matched from the right, so a secret may contain ``:@:`` as long
as it does not end with ``:@:<digits>``.
"""

from __future__ import annotations

from dataclasses import dataclass

SEPARATOR = ":@:"
MIN_PORT = 1
MAX_PORT = 65535


@dataclass(frozen=True, slots=True)
class WebhookEndpoint:
    """One listening endpoint: the secret GitHub signs with and the port to bind."""

    secret: str
    port: int


def parse_endpoints(value: str | None) -> list[WebhookEndpoint]:
    """Parse comma- or semicolon-separated ``secret:@:port`` entries.

    Raises ``ValueError`` on a malformed entry. Error messages mask the secret.
    """
    if not value or not value.strip():
        return []

    endpoints: list[WebhookEndpoint] = []
    ports: set[int] = set()
    for raw in value.replace(";", ",").split(","):
        entry = raw.strip()
        if not entry:
            continue
        secret, separator, port_text = entry.rpartition(SEPARATOR)
        if not separator:
            raise ValueError(f"Webhook entry '{mask_entry(entry)}' must end with {SEPARATOR}<port>")
        secret = secret.strip()
        if not secret:
            raise ValueError(f"Webhook entry '{mask_entry(entry)}' has no secret")
        port = _parse_port(port_text.strip(), entry)
        if port in ports:
            raise ValueError(f"Webhook port {port} is declared twice")
        ports.add(port)
        endpoints.append(WebhookEndpoint(secret=secret, port=port))
    return endpoints


def mask_entry(entry: str) -> str:
    """Hide the secret of an entry so it can appear in an error message or a log."""
    _, separator, port = entry.rpartition(SEPARATOR)
    return f"***{SEPARATOR}{port.strip()}" if separator else "***"


def _parse_port(text: str, entry: str) -> int:
    if not text.isdigit():
        raise ValueError(f"Webhook entry '{mask_entry(entry)}' has no numeric port")
    port = int(text)
    if not MIN_PORT <= port <= MAX_PORT:
        raise ValueError(f"Webhook port must be between {MIN_PORT} and {MAX_PORT}")
    return port
