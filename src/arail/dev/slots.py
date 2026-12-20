"""Model slots for ``arailctl dev`` (``arail.dev-slots/v1``).

``config/dev-slots.yaml`` (committed, empty) is overlaid by
``lab/data/dev/slots.yaml`` (machine-local, git-ignored). One entry per tier.
S1's loader refuses every shape that could leave the machine: the ``frontier``
tier, a backend that is not ``ollama_native`` or ``openai_compat``, and an
endpoint that is not loopback. Slots deliberately do not follow the chat
resolver's ``model_registry.json``, which boot rewrites.
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional
import re
from urllib.parse import urlparse

SCHEMA = "arail.dev-slots/v1"
S1_TIERS = ("local-small", "local-code")
S1_BACKENDS = ("ollama_native", "openai_compat")
_LOOPBACK = {"localhost", "127.0.0.1", "::1", "[::1]"}
# QA-M1: one strict shape, so two URL parsers cannot read two hosts. No userinfo, backslash, query, fragment, space or control character.
_ENDPOINT = re.compile(r"\Ahttps?://(?P<host>localhost|127\.0\.0\.1|\[::1\])(?::(?P<port>[0-9]{1,5}))?(?P<path>(?:/[A-Za-z0-9._~%-]*)*)\Z")


def _client_host(endpoint: str) -> str:
    """The host the HTTP client (urllib3, under ``requests``) will connect to, lower-cased and without brackets."""
    from urllib3.util import parse_url
    return (parse_url(endpoint).host or "").lower().strip("[]")


class SlotError(ValueError):
    """A slot entry S1 refuses, with the field named."""


@dataclass(frozen=True)
class Slot:
    tier: str
    backend: str
    endpoint: str
    model: str
    usable_context: int = 32768
    max_output_tokens: int = 2048
    deadline_s: float = 120.0
    temperature: float = 0.0
    think: bool = False
    enabled: bool = True

    def key(self) -> dict:
        return {"backend": self.backend, "endpoint": self.endpoint, "model": self.model}

    def to_dict(self) -> dict:
        return asdict(self)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def dev_data_dir() -> Path:
    """``lab/data/dev`` (or ``ARAIL_DEV_DATA_DIR``): ledger, records, probes, bench."""
    env = os.getenv("ARAIL_DEV_DATA_DIR")
    if env:
        return Path(env).resolve()
    from arail import config
    return (Path(config.DATA_DIR) / "dev").resolve()


def _parse_entry(tier: str, raw: dict) -> Slot:
    if tier not in S1_TIERS:
        raise SlotError(f"slots.{tier}: tier refused in S1 (allowed: {', '.join(S1_TIERS)}; "
                        "the frontier tier needs S2's budget gate)")
    if not isinstance(raw, dict):
        raise SlotError(f"slots.{tier}: must be a mapping")
    backend = str(raw.get("backend") or "")
    if backend not in S1_BACKENDS:
        raise SlotError(f"slots.{tier}.backend: {backend!r} refused in S1 (allowed: {', '.join(S1_BACKENDS)}; "
                        "no cloud backend)")
    endpoint = str(raw.get("endpoint") or "")
    host = (urlparse(endpoint).hostname or "").lower()
    if host not in _LOOPBACK and f"[{host}]" not in _LOOPBACK:
        raise SlotError(f"slots.{tier}.endpoint: {endpoint!r} is not a loopback address (S1 is local only)")
    if not _ENDPOINT.match(endpoint):
        raise SlotError(f"slots.{tier}.endpoint: {endpoint!r} is not of the form http://127.0.0.1:<port>/<path> (host localhost, 127.0.0.1 or "
                        "[::1]; no userinfo, backslash, query, fragment or space: parsers disagree on those, and S1 is local only)")
    port = _ENDPOINT.match(endpoint).group("port")
    if port is not None and not 1 <= int(port) <= 65535:
        raise SlotError(f"slots.{tier}.endpoint: port {port} is out of range (1 to 65535)")
    try:
        client_host = _client_host(endpoint)
    except Exception as exc:  # noqa: BLE001 - urllib3's LocationParseError and anything else its parser raises: a refusal, not a traceback
        raise SlotError(f"slots.{tier}.endpoint: the HTTP client cannot parse {endpoint!r} ({type(exc).__name__})") from exc
    if client_host not in {h.strip("[]") for h in _LOOPBACK}:
        raise SlotError(f"slots.{tier}.endpoint: the HTTP client would connect to {client_host!r}, not a loopback address")
    model = str(raw.get("model") or "")
    if not model:
        raise SlotError(f"slots.{tier}.model: required")
    try:
        slot = Slot(
            tier=tier, backend=backend, endpoint=endpoint, model=model,
            usable_context=int(raw.get("usable_context", 32768)),
            max_output_tokens=int(raw.get("max_output_tokens", 2048)),
            deadline_s=float(raw.get("deadline_s", 120.0)),
            temperature=float(raw.get("temperature", 0.0)),
            think=bool(raw.get("think", False)),
            enabled=bool(raw.get("enabled", True)))
    except (TypeError, ValueError) as exc:
        raise SlotError(f"slots.{tier}: bad number ({exc})") from exc
    if slot.usable_context < 2048 or slot.max_output_tokens < 64 or slot.deadline_s <= 0:
        raise SlotError(f"slots.{tier}: usable_context >= 2048, max_output_tokens >= 64, deadline_s > 0")
    return slot


def load_slots(config_path: Optional[Path] = None, local_path: Optional[Path] = None) -> dict[str, Slot]:
    """Both files merged (local wins per tier). Raises ``SlotError`` on any refused entry,
    including one in the committed file, so a bad slot never half-loads."""
    import yaml
    config_path = config_path or (_repo_root() / "config" / "dev-slots.yaml")
    local_path = local_path or (dev_data_dir() / "slots.yaml")
    merged: dict = {}
    for path in (config_path, local_path):
        if not path.exists():
            continue
        try:
            doc = yaml.safe_load(path.read_text()) or {}
        except yaml.YAMLError as exc:
            raise SlotError(f"{path.name}: not valid YAML ({exc})") from exc
        if doc.get("schema") != SCHEMA:
            raise SlotError(f"{path.name}: schema must be {SCHEMA}")
        merged.update(doc.get("slots") or {})
    return {tier: _parse_entry(tier, raw) for tier, raw in merged.items()}


def pick_slot(slots: dict[str, Slot], tier: Optional[str] = None) -> Slot:
    """The requested tier, else ``local-small``, else ``local-code``. Raises ``SlotError``."""
    order = [tier] if tier else ["local-small", "local-code"]
    for t in order:
        s = slots.get(t)
        if s is not None and s.enabled:
            return s
    raise SlotError("no enabled slot" + (f" for tier {tier!r}" if tier else "") +
                    ": create lab/data/dev/slots.yaml (see docs/dev-agent.md)")


def build_router(slot: Slot):
    """A ``ModelRouter`` around this slot's backend, built the way the registry builds
    one (``registry.binding._build_openai_compat``) so there is one construction path."""
    from arail.registry.core import ModelEntry
    from arail.registry.binding import _build_openai_compat
    from arail.router.core import ModelRouter
    entry = ModelEntry(id=f"dev-{slot.tier}", display_name=slot.model, provider_type="local",
                       backend=slot.backend, endpoint=slot.endpoint, model_id=slot.model)
    backend = _build_openai_compat(entry)
    backend._num_ctx = slot.usable_context
    return ModelRouter.from_backend(backend, slot.backend)
