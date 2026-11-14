"""Migration data, version 30: multi-messenger gravitational-wave follow-up.

``gw_events`` is one gravitational-wave candidate: external alert
identifier (unique, because two declarations of one alert are one
event), detection instant, false-alarm rate in micro-events per
year, network SNR in milli-units, luminosity distance and
uncertainty in milli-megaparsecs, the four classification
probabilities and has-remnant probability in basis points, the
candidate/confirmed/retracted lifecycle, and localisation area in
tenths of a square degree. The classification-sum CHECK repeats
the domain rule in the database itself, so a hand-edited row
cannot claim more than certainty between its classes.

``skymap_tiles`` is one discrete localisation tile: event, centre
in exact integer micro-arcseconds (the survey-field and transient
coordinate discipline), radius in tenths of a degree, probability
in basis points, and an active/superseded lifecycle so a revised
sky map replaces tiles without erasing them. The active-probability
sum across an event's tiles is a domain rule (it spans rows), but
each tile's own bounds and vocabulary are CHECKs here.

``counterpart_candidates`` links an event to a catalogue target
and/or a transient event -- at least one link, repeated as a CHECK
-- with offset in tenths of an arcminute, optional magnitude in
milli-magnitudes, host-galaxy text, optional host distance,
distance tolerance in basis points, optional fading rate in
milli-magnitudes per day, first-detection instant, and the
candidate/confirmed/rejected lifecycle. The vetting score derives
from these inputs and the event at read time; it is never stored,
so a corrected host distance re-scores honestly.

``gw_campaigns`` is one follow-up campaign per declaration against
one event, with a target covered probability and an optional
window. ``gw_campaign_telescopes`` assigns telescopes to a
campaign, one row per pair, stamped with who assigned it.
``gw_campaign_observations`` links an observing run into a
campaign, optionally naming the tile it was pointed at and the
follow-up request that produced it; a run joins at most one
campaign, repeated as a unique index, because a run's minutes
cannot cover two events' sky maps at once. Coverage and latency
derive from the linked runs and tiles at read time.

Upgrade behaviour: no backfill. No gravitational-wave event can be
inferred from existing transient rows -- a transient whose source
says gravitational-wave is a discovered counterpart candidate, not
the merger alert itself, and inventing distances or classification
probabilities for it would fabricate the record. An empty
multi-messenger section on an upgraded database is the truthful
state, and operators declare alerts explicitly, each act audited.

Index choices
-------------
Tiles index event, status, and probability because coverage reads
one event's active tiles in probability order. Candidates index
event and status because vetting lists enter through the event,
and target/transient because the reverse question -- which events
claim this transient -- is asked when a candidate is confirmed.
Campaigns index event and status; assignments index telescope so
"which campaigns claim this telescope tonight" is one lookup;
observations index campaign and tile for the coverage derivation.

Foreign keys point at codes, not row ids
---------------------------------------
Code-keyed tables reference each other by code throughout the
registry, and migration 30 follows suit: a tile names its event, a
candidate its target and transient, an observation its run and
tile, all by the codes operators type. The observation row itself
is id-keyed, matching how the CLI addresses link records.

Migration 30 is additive only
-----------------------------
No existing table changes shape; a version-29 database upgrades by
gaining tables, indexes, and nothing else. Append-only: released
migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

GW_MIGRATIONS: tuple[Migration, ...] = (
    (
        30,
        (
            """
            CREATE TABLE gw_events (
                code TEXT PRIMARY KEY,
                external_id TEXT NOT NULL UNIQUE,
                detected_at TEXT NOT NULL,
                false_alarm_rate_micro_per_year INTEGER NOT NULL,
                network_snr_milli INTEGER NOT NULL,
                distance_mpc_milli INTEGER NOT NULL,
                distance_uncertainty_mpc_milli INTEGER NOT NULL DEFAULT 0,
                prob_bbh_bps INTEGER NOT NULL DEFAULT 0,
                prob_bns_bps INTEGER NOT NULL DEFAULT 0,
                prob_nsbh_bps INTEGER NOT NULL DEFAULT 0,
                prob_terrestrial_bps INTEGER NOT NULL DEFAULT 0,
                has_remnant_bps INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'candidate',
                localisation_area_sq_deg_tenths INTEGER NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('candidate', 'confirmed', 'retracted')),
                CHECK (false_alarm_rate_micro_per_year >= 0
                       AND false_alarm_rate_micro_per_year <= 1000000000),
                CHECK (network_snr_milli >= 1 AND network_snr_milli <= 1000000),
                CHECK (distance_mpc_milli >= 1 AND distance_mpc_milli <= 100000000),
                CHECK (distance_uncertainty_mpc_milli >= 0
                       AND distance_uncertainty_mpc_milli <= 100000000),
                CHECK (prob_bbh_bps >= 0 AND prob_bbh_bps <= 10000),
                CHECK (prob_bns_bps >= 0 AND prob_bns_bps <= 10000),
                CHECK (prob_nsbh_bps >= 0 AND prob_nsbh_bps <= 10000),
                CHECK (prob_terrestrial_bps >= 0 AND prob_terrestrial_bps <= 10000),
                CHECK (prob_bbh_bps + prob_bns_bps + prob_nsbh_bps
                       + prob_terrestrial_bps <= 10000),
                CHECK (has_remnant_bps >= 0 AND has_remnant_bps <= 10000),
                CHECK (localisation_area_sq_deg_tenths >= 1
                       AND localisation_area_sq_deg_tenths <= 412530)
            )
            """,
            "CREATE INDEX gw_events_status_idx ON gw_events(status, detected_at, code)",
            "CREATE INDEX gw_events_detected_idx ON gw_events(detected_at, code)",
            """
            CREATE TABLE skymap_tiles (
                code TEXT PRIMARY KEY,
                gw_event_code TEXT NOT NULL REFERENCES gw_events(code),
                ra_microarcsec INTEGER NOT NULL,
                dec_microarcsec INTEGER NOT NULL,
                radius_deg_tenths INTEGER NOT NULL,
                probability_bps INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('active', 'superseded')),
                CHECK (ra_microarcsec BETWEEN 0 AND 1295999999999),
                CHECK (dec_microarcsec BETWEEN -324000000000 AND 324000000000),
                CHECK (radius_deg_tenths >= 1 AND radius_deg_tenths <= 1800),
                CHECK (probability_bps >= 1 AND probability_bps <= 10000)
            )
            """,
            "CREATE INDEX skymap_tiles_event_idx "
            "ON skymap_tiles(gw_event_code, status, probability_bps, code)",
            "CREATE INDEX skymap_tiles_status_idx ON skymap_tiles(status, code)",
            """
            CREATE TABLE counterpart_candidates (
                code TEXT PRIMARY KEY,
                gw_event_code TEXT NOT NULL REFERENCES gw_events(code),
                target_code TEXT REFERENCES targets(code),
                transient_code TEXT REFERENCES transient_events(code),
                detected_at TEXT NOT NULL,
                offset_arcmin_tenths INTEGER NOT NULL,
                magnitude_milli INTEGER,
                host_galaxy TEXT NOT NULL DEFAULT '',
                host_distance_mpc_milli INTEGER,
                distance_tolerance_bps INTEGER NOT NULL DEFAULT 3000,
                fading_milli_per_day INTEGER,
                status TEXT NOT NULL DEFAULT 'candidate',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('candidate', 'confirmed', 'rejected')),
                CHECK (target_code IS NOT NULL OR transient_code IS NOT NULL),
                CHECK (offset_arcmin_tenths >= 0 AND offset_arcmin_tenths <= 108000),
                CHECK (magnitude_milli IS NULL
                       OR (magnitude_milli >= -10000 AND magnitude_milli <= 30000)),
                CHECK (host_distance_mpc_milli IS NULL
                       OR (host_distance_mpc_milli >= 1
                           AND host_distance_mpc_milli <= 100000000)),
                CHECK (distance_tolerance_bps >= 0 AND distance_tolerance_bps <= 10000),
                CHECK (fading_milli_per_day IS NULL
                       OR (fading_milli_per_day >= -10000
                           AND fading_milli_per_day <= 10000))
            )
            """,
            "CREATE INDEX counterpart_event_idx "
            "ON counterpart_candidates(gw_event_code, status, code)",
            "CREATE INDEX counterpart_target_idx ON counterpart_candidates(target_code, code)",
            "CREATE INDEX counterpart_transient_idx "
            "ON counterpart_candidates(transient_code, code)",
            """
            CREATE TABLE gw_campaigns (
                code TEXT PRIMARY KEY,
                gw_event_code TEXT NOT NULL REFERENCES gw_events(code),
                name TEXT NOT NULL,
                target_probability_bps INTEGER NOT NULL DEFAULT 9000,
                starts_at TEXT,
                ends_at TEXT,
                status TEXT NOT NULL DEFAULT 'planned',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('planned', 'active', 'completed', 'cancelled')),
                CHECK (target_probability_bps >= 1 AND target_probability_bps <= 10000),
                CHECK ((starts_at IS NULL AND ends_at IS NULL)
                       OR (starts_at IS NOT NULL AND ends_at IS NOT NULL
                           AND ends_at > starts_at))
            )
            """,
            "CREATE INDEX gw_campaigns_event_idx ON gw_campaigns(gw_event_code, status, code)",
            "CREATE INDEX gw_campaigns_status_idx ON gw_campaigns(status, code)",
            """
            CREATE TABLE gw_campaign_telescopes (
                campaign_code TEXT NOT NULL REFERENCES gw_campaigns(code),
                telescope_code TEXT NOT NULL REFERENCES telescopes(code),
                assigned_by TEXT NOT NULL,
                assigned_at TEXT NOT NULL,
                PRIMARY KEY (campaign_code, telescope_code)
            )
            """,
            "CREATE INDEX gw_campaign_telescopes_telescope_idx "
            "ON gw_campaign_telescopes(telescope_code, campaign_code)",
            """
            CREATE TABLE gw_campaign_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_code TEXT NOT NULL REFERENCES gw_campaigns(code),
                run_code TEXT NOT NULL REFERENCES observing_runs(code),
                tile_code TEXT REFERENCES skymap_tiles(code),
                followup_code TEXT REFERENCES followup_requests(code),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE UNIQUE INDEX gw_campaign_observations_run_idx "
            "ON gw_campaign_observations(run_code)",
            "CREATE INDEX gw_campaign_observations_campaign_idx "
            "ON gw_campaign_observations(campaign_code, id)",
            "CREATE INDEX gw_campaign_observations_tile_idx "
            "ON gw_campaign_observations(tile_code, id)",
            "CREATE INDEX gw_campaign_observations_followup_idx "
            "ON gw_campaign_observations(followup_code, id)",
        ),
    ),
)
