"""Status replay for import: declared transitions, in dependency-safe order.

See ``portability_import`` for the import semantics this serves. States
that encode other records (proposal decisions, program fullness) downgrade
with a warning rather than being fabricated.
"""

from __future__ import annotations

from collections import deque

from astrovault import cycles as cycles_module
from astrovault import instruments, proposals
from astrovault.errors import ValidationError
from astrovault.portability_specs import EntitySpec
from astrovault.store import Row, Store

_DECISION_STATES = ("under_review", "accepted", "rejected")


def _transition_path(
    transitions: dict[str, tuple[str, ...]], start: str, target: str
) -> list[str] | None:
    """Shortest declared path start -> target (excluding start), or None."""
    if start == target:
        return []
    queue: deque[tuple[str, list[str]]] = deque([(start, [])])
    seen = {start}
    while queue:
        current, path = queue.popleft()
        for nxt in transitions.get(current, ()):
            if nxt in seen:
                continue
            if nxt == target:
                return [*path, nxt]
            seen.add(nxt)
            queue.append((nxt, [*path, nxt]))
    return None


def apply_status(
    store: Store, actor: str, spec: EntitySpec, values: Row, warnings: list[str]
) -> None:
    """Replay one row's status through domain transitions."""
    target = values.get("status") or spec.initial_status
    code = str(values["code"])
    if spec.name == "proposals":
        _apply_proposal_status(store, actor, code, str(target), warnings)
        return
    if spec.name == "visitor_programs" and target == "full":
        warnings.append(f"visitor_programs {code}: full imports as open (bookings not in bundle)")
        target = "open"
    if spec.name == "instruments" and target == "mounted":
        current = store.fetch(spec.table, code, spec.label)
        if current["status"] == "mounted" and current["telescope_code"] == values["telescope_code"]:
            return
        if current["status"] == "mounted":
            instruments.unmount_instrument(store, actor=actor, code=code)
        elif current["status"] != "available":
            path = _transition_path(spec.transitions, str(current["status"]), "available")
            if path is None:
                raise ValidationError(
                    f"instrument {code} cannot return to available to mount",
                    code="status_unreachable",
                )
            for step in path:
                instruments.set_instrument_status(store, actor=actor, code=code, status=step)
        instruments.mount_instrument(
            store, actor=actor, code=code, telescope_code=str(values["telescope_code"])
        )
        return
    current = store.fetch(spec.table, code, spec.label)
    if spec.name == "instruments" and current["status"] == "mounted":
        instruments.unmount_instrument(store, actor=actor, code=code)
        current = store.fetch(spec.table, code, spec.label)
    path = _transition_path(spec.transitions, str(current["status"]), str(target))
    if path is None:
        raise ValidationError(
            f"{spec.label} {code} cannot move from {current['status']} to {target}",
            code="status_unreachable",
        )
    if spec.status_setter is None:  # pragma: no cover - every spec declares one
        raise ValidationError(f"no status setter for {spec.name}", code="status_unreachable")
    for step in path:
        if spec.name == "visitor_programs":
            spec.status_setter(
                store,
                actor=actor,
                code=code,
                status=step,
                at=str(values["ends_at"]),
                override_reason="import",
            )
        else:
            spec.status_setter(store, actor=actor, code=code, status=step)


def _apply_proposal_status(
    store: Store, actor: str, code: str, target: str, warnings: list[str]
) -> None:
    current = str(store.fetch("proposals", code, "proposal")["status"])
    if current == target:
        return
    if target == "withdrawn" and current in ("draft", "submitted", "under_review"):
        proposals.withdraw_proposal(store, actor=actor, code=code)
        return
    if target in _DECISION_STATES:
        warnings.append(f"proposals {code}: {target} imports as submitted (reviews not in bundle)")
        target = "submitted"
    if target == "submitted" and current == "draft":
        proposals.submit_proposal(store, actor=actor, code=code)
        return
    raise ValidationError(
        f"proposal {code} cannot move from {current} to {target}", code="status_unreachable"
    )


def open_cycles_for_submission(
    store: Store, actor: str, pending: list[tuple[EntitySpec, Row]]
) -> None:
    """Open draft cycles whose proposals must submit during status replay."""
    codes = {
        str(values["cycle_code"])
        for spec, values in pending
        if spec.name == "proposals" and values.get("status") not in (None, "draft", "withdrawn")
    }
    for code in sorted(codes):
        cycle = store.query_one("SELECT status FROM observing_cycles WHERE code = ?", (code,))
        if cycle is not None and cycle["status"] == "draft":
            cycles_module.set_cycle_status(store, actor=actor, code=code, status="open")
