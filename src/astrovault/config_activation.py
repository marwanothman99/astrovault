"""Configuration activation, retirement, and run compatibility.

Activation is the atomic swap: the incumbent active configuration for
the same instrument and kind retires in the same transaction that
activates its successor, so the pair is never both active and never
both inactive after a successful activation. The partial unique index
in migration 10 backstops the rule under any writer.
"""

from __future__ import annotations

from astrovault.errors import conflict, missing, state
from astrovault.instrument_configs import enrich_config
from astrovault.registry_status import check_transition
from astrovault.registry_write import update_row
from astrovault.store import Row, Store
from astrovault.validation_text import require_actor_code, require_choice, require_code
from astrovault.vocab_coordination import CONFIG_KINDS, CONFIG_TRANSITIONS


def _set_status(
    store: Store, actor: str, code: str, status: str, detail: dict[str, object]
) -> None:
    """Move one config to ``status`` and audit it under config.<verb>."""
    update_row(store, "instrument_configs", code, status=status)
    verb = "activate" if status == "active" else "retire"
    store.audit_action(actor, f"config.{verb}", code, detail)


def activate_config(store: Store, *, actor: str, code: str) -> Row:
    """Activate a config, retiring the incumbent for instrument+kind."""
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        config = store.fetch("instrument_configs", code, "config")
        check_transition(str(config["status"]), "active", CONFIG_TRANSITIONS, "config")
        incumbent = store.query_one(
            "SELECT code FROM instrument_configs WHERE instrument_code = ? "
            "AND kind = ? AND status = 'active' AND code != ?",
            (config["instrument_code"], config["kind"], code),
        )
        retired_code = str(incumbent["code"]) if incumbent else None
        if retired_code is not None:
            _set_status(store, actor, retired_code, "retired", {"reason": "superseded", "by": code})
        _set_status(
            store,
            actor,
            code,
            "active",
            {
                "instrument": config["instrument_code"],
                "kind": config["kind"],
                "retired": retired_code,
            },
        )
        row = enrich_config(store.fetch("instrument_configs", code, "config"))
        row["retired_config_code"] = retired_code
        return row


def retire_config(store: Store, *, actor: str, code: str) -> Row:
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        config = store.fetch("instrument_configs", code, "config")
        check_transition(str(config["status"]), "retired", CONFIG_TRANSITIONS, "config")
        _set_status(store, actor, code, "retired", {"from": config["status"]})
        return enrich_config(store.fetch("instrument_configs", code, "config"))


def active_config(store: Store, *, instrument_code: str, kind: str) -> Row:
    """The active configuration for an instrument and kind, or NotFound."""
    instrument_code = require_code(instrument_code, "instrument_code")
    kind = require_choice(kind, CONFIG_KINDS, "kind")
    store.fetch("instruments", instrument_code, "instrument")
    row = store.query_one(
        "SELECT * FROM instrument_configs WHERE instrument_code = ? "
        "AND kind = ? AND status = 'active'",
        (instrument_code, kind),
    )
    if row is None:
        raise missing(
            "active_config_not_found", f"no active {kind} config for instrument {instrument_code}"
        )
    return enrich_config(row)


def fetch_config_for_instrument(store: Store, config_code: str, instrument_code: str) -> Row:
    """The config, if it belongs to ``instrument_code`` (shared check)."""
    config = store.fetch("instrument_configs", config_code, "config")
    if config["instrument_code"] != instrument_code:
        raise conflict(
            "config_instrument_mismatch",
            f"config {config_code} belongs to instrument "
            f"{config['instrument_code']}, not {instrument_code}",
        )
    return config


def require_usable_config(store: Store, config_code: str, instrument_code: str) -> Row:
    """Validate an exposure's config: exists, matches, and is active."""
    config = fetch_config_for_instrument(store, config_code, instrument_code)
    if config["status"] != "active":
        raise state(
            "config_not_active",
            f"config {config_code} is {config['status']}; exposures need an " "active config",
        )
    return config


def check_config_for_run(store: Store, *, code: str, run_code: str) -> dict[str, object]:
    """Whether a config is compatible with a run's booked instrument."""
    code = require_code(code)
    run_code = require_code(run_code, "run_code")
    config = store.fetch("instrument_configs", code, "config")
    run = store.fetch("observing_runs", run_code, "run")
    reasons: list[str] = []
    if run["instrument_code"] is None:
        reasons.append("run_has_no_instrument")
    elif run["instrument_code"] != config["instrument_code"]:
        reasons.append("config_instrument_mismatch")
    if config["status"] != "active":
        reasons.append("config_not_active")
    if run["status"] in ("cancelled", "weather_lost", "interrupted"):
        reasons.append("run_not_active")
    return {
        "config_code": code,
        "run_code": run_code,
        "instrument_code": config["instrument_code"],
        "run_instrument_code": run["instrument_code"],
        "config_status": config["status"],
        "run_status": run["status"],
        "compatible": not reasons,
        "reasons": reasons,
    }
