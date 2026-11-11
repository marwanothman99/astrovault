"""AO sessions: one correction interval and its exact aggregates.

A session is the interval one AO system spent correcting, optionally
inside an observing run and optionally closing on a named guide
star. The guide-star kind is stated even when it is ``none``, so an
open-loop session is a declaration rather than an omission; when a
guide star is named its kind must match the stated kind, and a run
link must name a run on the same telescope the AO system serves --
a session correcting one telescope's beam during another's run is a
declaration error. Sessions on one system may not overlap: one
deformable mirror closes one loop at a time, and overlapping
sessions would double-count the performance rows their aggregates
share. Adjacency is not overlap; a session may start at the minute
the previous one ended.

A session is created open, or completed in one statement when both
bounds are stated for a historical interval. Ending stamps the end
and completes it; cancelling an open session withdraws it without
an end, and its performance rows remain the system's history even
though the session claim is withdrawn. Aggregates derive from
performance rows in the half-open window ``[starts_at, ends_at)``
-- open sessions aggregate from their start -- so a row at the
boundary minute belongs to the later session, never both. Mean
Strehl and loop-closure fraction are the exact aggregates the
performance module defines; the session stores none of them.

Overlap is refused per system, not per telescope
-------------------------------------------------
Two AO systems on one telescope -- a ground-layer system and a
multi-conjugate system, say -- may legitimately run interleaved
sessions as the instrument configuration changes, and the registry
has no basis to forbid it. One system, however, has one deformable
mirror and one loop; two overlapping sessions on it would split the
same performance rows between two aggregates and make both means
meaningless. The refusal is therefore scoped to the system, and
adjacency is allowed because back-to-back sessions with different
guide stars are the normal shape of an AO night: the half-open
window convention makes the boundary row belong to exactly one
session.

Open sessions block the future on purpose
-----------------------------------------
An open session has no end, so any later session on the same system
would overlap it for all the code knows. Refusing forces the
operator to close or cancel the forgotten session first, which is
the moment its aggregate gets computed and looked at. The alternative
-- silently ending the previous session when a new one starts --
would fabricate an end time, and fabricated times in a performance
record are worse than an inconvenient refusal.

Kind is stated even when there is no star
-----------------------------------------
A session with no guide star -- open-loop engineering, daytime
calibration -- states kind "none" explicitly rather than leaving the
field empty. An empty field cannot distinguish "no star was used"
from "nobody recorded which star was used", and that distinction is
the difference between an engineering session and a data-quality
problem. Explicit none keeps aggregates over guide-star kinds
honest: every session is counted exactly once.

Aggregates are computed, never stored
-------------------------------------
A session row stores its window and links; its mean Strehl, residual
mean, extremes, and loop-closure share derive from performance rows
inside the window on every read. Storing them would freeze an
aggregate that a late-arriving performance row -- imported from the
real-time computer after the night -- should legitimately change.
Deriving means the session view, the system summary, and a manual
recomputation from the rows always agree, and disagreement between
reports becomes impossible rather than merely unlikely.

Empty windows report nulls, not zeroes
--------------------------------------
A session with no performance rows has no mean Strehl, and printing
zero would claim a measurement of total failure. Null means say the
honest thing -- nothing was recorded -- and force consumers to
handle the empty case explicitly instead of averaging a fabricated
zero into a season summary. The row count is always present, so the
distinction between "no rows" and "rows averaging to nothing" is
never ambiguous.

Run linkage is optional, telescope agreement is not
---------------------------------------------------
A session may run without an observing run -- engineering time,
daytime calibration, a commissioning afternoon -- so the run link
is optional. When a run is named, its telescope must be the AO
system's telescope, because a session correcting one telescope's
beam cannot belong to another telescope's run, and allowing the
link would attribute correction quality across instruments that
never shared light. The check happens at creation, the only moment
the link is stated.

Cancellation keeps the session visible
-------------------------------------
A cancelled session remains listed with its window and guide-star
kind, because it explains a gap in the night and frees its window
for a replacement session without erasing the plan that was stood
down. Overlap checks ignore cancelled sessions, so standing one
down and declaring its successor is a clean two-step sequence.

Guide-star kind is copied onto the session
------------------------------------------
The session states its guide-star kind beside the optional star
code, so kind-filtered lists and aggregates never join back to the
registry to learn what a historical session used. The copy cannot
drift, because a guide star's kind never changes after creation.

Ending a session computes its aggregate immediately
---------------------------------------------------
The end command returns the finished aggregate, so the operator
closing the session sees the night's numbers at the moment of
closing, while the context to question them is still present.

Open sessions aggregate to the present window end
-------------------------------------------------
An open session's aggregate covers rows from its start with no end
bound, so the running mean is visible during the night, not only
after closing.

Session codes are operator-chosen
---------------------------------
Codes like the night and target make logs readable; uniqueness is
the registry's only demand on the choice.

Kind mismatch names both kinds
------------------------------
The refusal states the declared kind and the star's actual kind,
so the correction is obvious.

Adjacency is legal, overlap is not
-----------------------------------
Back-to-back sessions are the normal AO night.

Explicit none beats an empty field
----------------------------------
No star used is a fact; unrecorded is a problem.

Sessions on sibling systems may overlap freely, because each
system has its own mirror and loop; only same-system overlap is
refused, since only there would two aggregates split one set of
performance rows between them.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault import vocab_ao as va
from astrovault.ao_common import parse_window
from astrovault.ao_performance import performance_aggregate
from astrovault.errors import conflict, refuse, state
from astrovault.registry_shapes import inserter, read_shapes
from astrovault.registry_write import coded_values, update_row
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, require_minute_aligned

_insert = inserter("ao_sessions", "ao_session")
_get_session, list_ao_sessions = read_shapes(
    "ao_sessions",
    "ao_session",
    va.SESSION_STATUSES,
    ("code", "notes"),
    filters=(
        ("ao_system_code", None),
        ("run_code", None),
        ("guide_star_code", None),
        ("guide_star_kind", va.SESSION_GUIDE_KINDS),
    ),
)


def _check_overlap(
    store: Store, ao_system_code: str, starts_at: str, ends_at: str | None, exclude: str
) -> None:
    """Refuse a session window overlapping another on the same system."""
    clash = store.query_one(
        "SELECT code FROM ao_sessions WHERE ao_system_code = ? AND code <> ? "
        "AND status <> 'cancelled' "
        "AND (? IS NULL OR starts_at < ?) AND (ends_at IS NULL OR ends_at > ?) "
        "ORDER BY starts_at, code LIMIT 1",
        (ao_system_code, exclude, ends_at, ends_at, starts_at),
    )
    if clash is not None:
        raise conflict(
            "ao_session_overlap",
            f"ao system {ao_system_code} already has session {clash['code']} "
            "overlapping this window",
        )


def create_ao_session(
    store: Store,
    *,
    actor: str,
    code: str,
    ao_system_code: str,
    starts_at: str,
    ends_at: str | None = None,
    run_code: str | None = None,
    guide_star_code: str | None = None,
    guide_star_kind: str = "none",
    notes: str = "",
) -> Row:
    """Open one AO session, or declare a completed historical one."""
    actor, code = vt.require_actor_code(actor, code)
    ao_system_code = vt.require_code(ao_system_code, "ao_system_code")
    run_code = vt.optional_code(run_code, "run_code")
    guide_star_code = vt.optional_code(guide_star_code, "guide_star_code")
    guide_star_kind = vt.require_choice(guide_star_kind, va.SESSION_GUIDE_KINDS, "guide_star_kind")
    if guide_star_kind == "none" and guide_star_code is not None:
        raise refuse(
            "guide_star_kind_mismatch",
            "a session with guide_star_kind none states no guide star",
        )
    if ends_at is not None:
        starts_text, ends_text, _minutes = parse_window(
            starts_at, ends_at, max_minutes=va.MAX_SESSION_MINUTES, noun="ao session"
        )
        status = "completed"
    else:
        starts_text = format_datetime(
            require_minute_aligned(parse_datetime(starts_at, "starts_at"), "starts_at")
        )
        ends_text = None
        status = "open"
    values = coded_values(
        code,
        status=status,
        ao_system_code=ao_system_code,
        run_code=run_code,
        guide_star_code=guide_star_code,
        guide_star_kind=guide_star_kind,
        starts_at=starts_text,
        ends_at=ends_text,
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        system = store.fetch("ao_systems", ao_system_code, "ao_system")
        if run_code is not None:
            run = store.fetch("observing_runs", run_code, "observing_run")
            if run["telescope_code"] != system["telescope_code"]:
                raise conflict(
                    "ao_session_run_mismatch",
                    f"run {run_code} is on telescope {run['telescope_code']}, "
                    f"ao system {ao_system_code} serves {system['telescope_code']}",
                )
        if guide_star_code is not None:
            star = store.fetch("guide_stars", guide_star_code, "guide_star")
            if star["kind"] != guide_star_kind:
                raise refuse(
                    "guide_star_kind_mismatch",
                    f"guide star {guide_star_code} is {star['kind']}, " f"not {guide_star_kind}",
                )
        _check_overlap(store, ao_system_code, starts_text, ends_text, code)
        row = _insert(store, values, actor, ao_system_code=ao_system_code, status=status)
        return _with_aggregate(store, row)


def _with_aggregate(store: Store, row: Row) -> Row:
    row["aggregate"] = performance_aggregate(
        store,
        str(row["ao_system_code"]),
        starts_at=str(row["starts_at"]),
        ends_at=str(row["ends_at"]) if row["ends_at"] is not None else None,
    )
    return row


def get_ao_session(store: Store, code: str) -> Row:
    """One session with its exact performance aggregate."""
    return _with_aggregate(store, _get_session(store, code))


def _open_session(store: Store, code: str, verb: str) -> Row:
    """One session, refused unless open, naming the attempted verb."""
    session = store.fetch("ao_sessions", code, "ao_session")
    if session["status"] != "open":
        raise state(
            "ao_session_not_open",
            f"ao session {code} is {session['status']}; only an open session can {verb}",
        )
    return session


def end_ao_session(store: Store, *, actor: str, code: str, ends_at: str) -> Row:
    """Complete an open session at a stated minute, audited."""
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        session = _open_session(store, code, "end")
        _starts, ends_text, minutes = parse_window(
            str(session["starts_at"]),
            ends_at,
            max_minutes=va.MAX_SESSION_MINUTES,
            noun="ao session",
        )
        update_row(store, "ao_sessions", code, ends_at=ends_text, status="completed")
        store.audit_action(actor, "ao_session.end", code, ends_at=ends_text, minutes=minutes)
        return get_ao_session(store, code)


def cancel_ao_session(store: Store, *, actor: str, code: str) -> Row:
    """Withdraw an open session without an end, audited."""
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        _open_session(store, code, "cancel")
        update_row(store, "ao_sessions", code, status="cancelled")
        store.audit_action(actor, "ao_session.cancel", code)
        return get_ao_session(store, code)
