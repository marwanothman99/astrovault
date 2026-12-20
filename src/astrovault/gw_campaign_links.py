"""Linking observing runs into follow-up campaigns.

A linked run's minutes belong to the campaign's event. The run's
telescope must be assigned to the campaign, a named tile must
belong to the campaign's event, and a named follow-up request
must agree on telescope and, when it already scheduled a run, on
that run. A run links into at most one campaign, because its
minutes cannot cover two events' sky maps at once. Completed and
cancelled campaigns take no new links: history stands, new work
does not start.

The follow-up link is how the campaign meets the existing
target-of-opportunity machinery -- segregated approval, expiry,
scheduling against allocations -- without either registry
absorbing the other. The transient behind the request, and any
counterpart candidate naming it, become reachable from the
campaign through the link.
What linking proves, and what it does not
-----------------------------------------
Linking a run into a campaign states that the run's minutes
were spent on this event. It does not state that the run
covered any particular tile unless a tile is named, and it
does not state that the run succeeded: a linked run that was
interrupted by cloud still belongs to the campaign's history,
it simply earns no covered probability. Naming the tile is the
strong statement, made when the pointing was chosen from the
plan; leaving it unnamed lets coverage infer from the run's
planned targets under the documented approximation. Operators
who want the coverage figure to be exact name the tile.

Order of operations on the night
--------------------------------
The intended sequence is assignment first, then the run booked
against an allocation, then the link, then execution. Linking
before the run executes is what lets the coverage report show
scheduled latency while the night is still being planned, and
lets a second operator see that a tile is already spoken for.
Linking after completion is accepted -- the record should
reflect what happened even when the paperwork lagged -- but
the latency figures then describe a response that was
coordinated outside the registry, and the audit timestamps say
so plainly.

Notes on a link
---------------
A link may carry notes because the reason a run was chosen for
a tile is often known only to the person who linked it: the
field was already centred from an earlier program, the tile
overlapped a calibration target, the follow-up request named a
different telescope and this run replaced it. Recording that
reason beside the link keeps the coverage figure explainable
when the campaign is reviewed after the event, instead of
leaving a named tile that looks arbitrary beside the plan the
planner produced. Notes never affect coverage arithmetic; they
are the human margin on a machine-checked record.

"""

from __future__ import annotations

from typing import Any

from astrovault import validation_text as vt
from astrovault.errors import conflict, state
from astrovault.gw_campaigns import require_open_campaign
from astrovault.registry_list import page_bounds, paged_rows
from astrovault.registry_write import insert_audited_row
from astrovault.store import Row, Store


def link_observation(
    store: Store,
    *,
    actor: str,
    code: str,
    run_code: str,
    tile_code: str | None = None,
    followup_code: str | None = None,
    notes: str = "",
) -> Row:
    """Link an observing run into a campaign, audited.

    The run's telescope must be assigned, a named tile must belong
    to the campaign's event, and a named follow-up request must
    agree on telescope and, when scheduled, on the run itself.
    """
    actor, code, run_code = vt.require_actor_codes(actor, code=code, run_code=run_code)
    tile_code, followup_code = vt.optional_codes(tile_code=tile_code, followup_code=followup_code)
    values: dict[str, Any] = {
        "campaign_code": code,
        "run_code": run_code,
        "tile_code": tile_code,
        "followup_code": followup_code,
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        campaign = require_open_campaign(store, code)
        run = store.fetch("observing_runs", run_code, "run")
        assigned = store.query_one(
            "SELECT campaign_code FROM gw_campaign_telescopes "
            "WHERE campaign_code = ? AND telescope_code = ?",
            (code, run["telescope_code"]),
        )
        if assigned is None:
            raise state(
                "campaign_telescope_not_assigned",
                f"telescope {run['telescope_code']} is not assigned to campaign {code}",
            )
        already = store.query_one(
            "SELECT campaign_code FROM gw_campaign_observations WHERE run_code = ?", (run_code,)
        )
        if already is not None:
            raise conflict(
                "campaign_run_linked",
                f"run {run_code} is already linked to campaign {already['campaign_code']}",
            )
        if tile_code is not None:
            tile = store.fetch("skymap_tiles", tile_code, "skymap_tile")
            if tile["gw_event_code"] != campaign["gw_event_code"]:
                raise conflict(
                    "campaign_tile_event_mismatch",
                    f"tile {tile_code} belongs to {tile['gw_event_code']}, "
                    f"not {campaign['gw_event_code']}",
                )
        if followup_code is not None:
            followup = store.fetch("followup_requests", followup_code, "followup_request")
            if followup["telescope_code"] != run["telescope_code"]:
                raise conflict(
                    "campaign_followup_telescope_mismatch",
                    f"follow-up {followup_code} is for telescope "
                    f"{followup['telescope_code']}, not {run['telescope_code']}",
                )
            if followup["run_code"] is not None and followup["run_code"] != run_code:
                raise conflict(
                    "campaign_followup_run_mismatch",
                    f"follow-up {followup_code} scheduled run {followup['run_code']}, "
                    f"not {run_code}",
                )
        return insert_audited_row(
            store,
            "gw_campaign_observations",
            values,
            actor,
            "gw_campaign.link_observation",
            campaign=code,
            run=run_code,
            tile=tile_code,
            followup=followup_code,
        )


def list_observations(
    store: Store, code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    """Runs linked into one campaign, paged, with run status joined."""
    code = vt.require_code(code)
    store.fetch("gw_campaigns", code, "gw_campaign")
    limit, offset = page_bounds(limit, offset)
    return paged_rows(
        store,
        select=(
            "o.*, r.status AS run_status, r.telescope_code AS telescope_code, "
            "r.starts_at AS run_starts_at, r.ends_at AS run_ends_at"
        ),
        from_sql=("FROM gw_campaign_observations o JOIN observing_runs r ON r.code = o.run_code"),
        equals={"o.campaign_code": code},
        order_by="r.starts_at, o.id",
        page=(limit, offset),
    )
