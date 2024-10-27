"""Long-term research programs (LTPs) spanning several cycles.

A program is led by one principal investigator, asks for a total
number of minutes across ``cycles_span`` cycles, and lives
``active -> completed|terminated``. Proposals optionally link to a
program (at creation or while still live via
:func:`link_proposal`); only an active program accepts new links, so
terminating or completing a program blocks further linking while
existing links and their history remain. The linked proposal's PI
must be the program PI — a program is one team's multi-cycle ask.

Progress is exact integer minutes: requested by linked proposals,
allocated (awarded allocations), and used (completed runs' actual
minutes, window duration when no actual was recorded), with
completion in basis points of the program's total request, capped at
10000.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import RESEARCH_PROGRAM_STATUSES, RESEARCH_PROGRAM_TRANSITIONS
from astrovault.errors import ConflictError, StateError
from astrovault.registry_shapes import getter, insert_audited, lister, status_setter
from astrovault.runs import DURATION_SQL
from astrovault.store import Row, Store

MAX_PROGRAM_MINUTES = 100_000 * 60
MAX_CYCLES_SPAN = 20


def create_research_program(
    store: Store,
    *,
    actor: str,
    code: str,
    pi_code: str,
    title: str,
    cycles_span: int,
    total_requested_hours: str | int | None = None,
    total_requested_minutes: int | None = None,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    pi_code = v.require_code(pi_code, "pi_code")
    values: dict[str, object] = {
        "code": code,
        "pi_code": pi_code,
        "title": v.require_text(title, "title", max_length=300),
        "total_requested_minutes": v.require_int(
            v.resolve_exact_unit(
                total_requested_hours,
                total_requested_minutes,
                v.parse_hours_to_minutes,
                "total_requested_hours",
            ),
            "total_requested_minutes",
            minimum=1,
            maximum=MAX_PROGRAM_MINUTES,
        ),
        "cycles_span": v.require_int(
            cycles_span, "cycles_span", minimum=1, maximum=MAX_CYCLES_SPAN
        ),
        "status": "active",
        "notes": v.optional_text(notes, "notes"),
    }
    with store.transaction():
        rc.ensure_absent(store, "research_programs", code, "research_program")
        pi = store.fetch("investigators", pi_code, "investigator")
        if pi["role"] != "principal-investigator":
            raise ConflictError(
                f"investigator {pi_code} has role {pi['role']}; "
                "only a principal-investigator may lead a long-term program",
                code="pi_role_required",
            )
        if pi["status"] != "active":
            raise ConflictError(
                f"principal investigator {pi_code} is {pi['status']}", code="pi_not_active"
            )
        return insert_audited(
            store,
            "research_programs",
            "research_program",
            values,
            actor=actor,
            detail={"pi": pi_code, "cycles_span": values["cycles_span"]},
        )


get_research_program = getter("research_programs", "research_program")

list_research_programs = lister(
    "research_programs",
    RESEARCH_PROGRAM_STATUSES,
    ("code", "title"),
    filters=(("pi_code", None),),
)

set_research_program_status = status_setter(
    "research_programs",
    "research_program",
    RESEARCH_PROGRAM_STATUSES,
    RESEARCH_PROGRAM_TRANSITIONS,
)


def require_linkable_program(store: Store, program_code: str, *, pi_code: str) -> Row:
    """An active program led by ``pi_code``, or the typed refusal."""
    program = store.fetch("research_programs", program_code, "research_program")
    if program["status"] != "active":
        raise StateError(
            f"long-term program {program_code} is {program['status']}; "
            "it accepts no new proposal links",
            code="program_not_active",
        )
    if program["pi_code"] != pi_code:
        raise ConflictError(
            f"long-term program {program_code} is led by {program['pi_code']}, " f"not {pi_code}",
            code="program_pi_mismatch",
        )
    return program


def link_proposal(store: Store, *, actor: str, proposal_code: str, program_code: str | None) -> Row:
    """Link (or with ``None``, unlink) a live proposal to a program."""
    actor = v.require_actor(actor)
    proposal_code = v.require_code(proposal_code, "proposal_code")
    program_code = v.optional_code(program_code, "program_code")
    with store.transaction():
        proposal = store.fetch("proposals", proposal_code, "proposal")
        if proposal["status"] not in ("draft", "submitted", "under_review"):
            raise StateError(
                f"proposal {proposal_code} is {proposal['status']}; "
                "program links change only while it is live",
                code="proposal_not_live",
            )
        if program_code is not None:
            require_linkable_program(store, program_code, pi_code=str(proposal["pi_code"]))
        rc.update_row(store, "proposals", proposal_code, {"program_code": program_code})
        store.audit(
            actor,
            "proposal.link_program",
            "proposal",
            proposal_code,
            {"program": program_code, "previous": proposal["program_code"]},
        )
        return store.fetch("proposals", proposal_code, "proposal")


def program_progress(store: Store, code: str) -> dict[str, object]:
    """Allocated/used minutes and completion across every linked cycle."""
    code = v.require_code(code)
    program = store.fetch("research_programs", code, "research_program")
    totals = store.query_one(
        "SELECT COUNT(DISTINCT p.code) AS proposals, "  # noqa: S608 - static duration SQL
        "COALESCE(SUM(p.requested_minutes), 0) AS requested_minutes, "
        "(SELECT COALESCE(SUM(a.allocated_minutes), 0) FROM allocations a "
        "JOIN proposals ap ON ap.code = a.proposal_code "
        "WHERE ap.program_code = :code AND a.status = 'awarded') AS allocated_minutes, "
        "(SELECT COALESCE(SUM(CASE WHEN r.status = 'completed' "
        f"THEN COALESCE(r.actual_minutes, {DURATION_SQL}) ELSE 0 END), 0) "
        "FROM observing_runs r JOIN allocations ra ON ra.id = r.allocation_id "
        "JOIN proposals rp ON rp.code = ra.proposal_code "
        "WHERE rp.program_code = :code) AS used_minutes, "
        "(SELECT COUNT(DISTINCT cycle_code) FROM proposals "
        "WHERE program_code = :code) AS cycles_seen "
        "FROM proposals p WHERE p.program_code = :code",
        {"code": code},
    )
    assert totals is not None  # noqa: S101 - aggregate always returns one row
    by_cycle = store.query(
        "SELECT p.cycle_code, COUNT(DISTINCT p.code) AS proposals, "
        "COALESCE(SUM(p.requested_minutes), 0) AS requested_minutes, "
        "(SELECT COALESCE(SUM(a.allocated_minutes), 0) FROM allocations a "
        "JOIN proposals ap ON ap.code = a.proposal_code "
        "WHERE ap.program_code = p.program_code AND ap.cycle_code = p.cycle_code "
        "AND a.status = 'awarded') AS allocated_minutes "
        "FROM proposals p WHERE p.program_code = ? "
        "GROUP BY p.cycle_code ORDER BY p.cycle_code",
        (code,),
    )
    by_status = store.query(
        "SELECT status, COUNT(*) AS n FROM proposals WHERE program_code = ? "
        "GROUP BY status ORDER BY status",
        (code,),
    )
    total_requested = int(program["total_requested_minutes"])
    used = int(totals["used_minutes"])
    allocated = int(totals["allocated_minutes"])
    return {
        "program": program,
        "proposals": int(totals["proposals"]),
        "cycles_seen": int(totals["cycles_seen"]),
        "cycles_span": int(program["cycles_span"]),
        "total_requested_minutes": total_requested,
        "proposal_requested_minutes": int(totals["requested_minutes"]),
        "allocated_minutes": allocated,
        "used_minutes": used,
        "remaining_minutes": max(total_requested - allocated, 0),
        "allocated_bps": min(10_000, allocated * 10_000 // total_requested),
        "completion_bps": min(10_000, used * 10_000 // total_requested),
        "by_cycle": by_cycle,
        "by_status": {str(row["status"]): int(row["n"]) for row in by_status},
    }
