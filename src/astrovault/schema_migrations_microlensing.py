"""Migration data, version 27: alert streams and microlensing.

``alert_streams`` is one declared alert feed with its dedupe
window/radius and triage filter rules on the row, so triage
decisions replay deterministically from stored state.
``alert_packets`` is every packet that arrived, duplicates
included: a duplicate points at the packet it duplicates
instead of vanishing, and a promoted packet points at the
transient event it became. ``microlensing_events`` states the
point-lens model in exact integers (t0 micro-days MJD, u0
micro-units, tE milli-days, source milli-magnitude, blend
basis points) with optional target and transient links.
``microlensing_observations`` links photometry points into an
event's light curve, one link per point per event.
Vocabulary columns carry CHECK constraints mirroring
``vocab_microlensing``. Append-only: released migrations are
never edited. See ``schema.py``.

Upgrade behaviour: no backfill. No alert feed, packet, or
microlensing event can be inferred from existing rows; an
empty alert section on an upgraded database is the truthful
state, and operators declare streams and events explicitly,
each act audited.
Why the checks live in the schema too
-------------------------------------
Domain validation refuses bad statements with typed errors,
but the CHECK constraints repeat the vocabularies and bounds
in the database itself, so a hand-edited row or a future
import path cannot store a packet whose status and duplicate
pointer disagree. The promoted-implies-transient check is the
load-bearing one: the link is the provenance, and a promoted
packet without it would be an unexplained transient. There is
deliberately no unique constraint on stream plus external id,
because duplicates are stored evidence, not constraint
violations waiting to abort an ingest file.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

MICROLENSING_MIGRATIONS: tuple[Migration, ...] = (
    (
        27,
        (
            """
            CREATE TABLE alert_streams (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                source TEXT NOT NULL,
                format TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                dedupe_window_hours INTEGER NOT NULL DEFAULT 24,
                dedupe_radius_arcsec INTEGER NOT NULL DEFAULT 120,
                min_score_bps INTEGER,
                magnitude_min_milli INTEGER,
                magnitude_max_milli INTEGER,
                galactic_latitude_min_milli_deg INTEGER,
                dec_min_microarcsec INTEGER,
                dec_max_microarcsec INTEGER,
                auto_promote INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (source IN ('survey', 'broker', 'manual', 'satellite')),
                CHECK (format IN ('json-lines', 'csv')),
                CHECK (status IN ('active', 'paused', 'retired')),
                CHECK (dedupe_window_hours >= 1 AND dedupe_window_hours <= 8760),
                CHECK (dedupe_radius_arcsec >= 1 AND dedupe_radius_arcsec <= 3600),
                CHECK (min_score_bps IS NULL
                       OR (min_score_bps >= 0 AND min_score_bps <= 10000)),
                CHECK (magnitude_min_milli IS NULL
                       OR (magnitude_min_milli >= -10000
                           AND magnitude_min_milli <= 40000)),
                CHECK (magnitude_max_milli IS NULL
                       OR (magnitude_max_milli >= -10000
                           AND magnitude_max_milli <= 40000)),
                CHECK (magnitude_min_milli IS NULL OR magnitude_max_milli IS NULL
                       OR magnitude_min_milli <= magnitude_max_milli),
                CHECK (galactic_latitude_min_milli_deg IS NULL
                       OR (galactic_latitude_min_milli_deg >= 0
                           AND galactic_latitude_min_milli_deg <= 90000)),
                CHECK (dec_min_microarcsec IS NULL
                       OR (dec_min_microarcsec >= -324000000000
                           AND dec_min_microarcsec <= 324000000000)),
                CHECK (dec_max_microarcsec IS NULL
                       OR (dec_max_microarcsec >= -324000000000
                           AND dec_max_microarcsec <= 324000000000)),
                CHECK (dec_min_microarcsec IS NULL OR dec_max_microarcsec IS NULL
                       OR dec_min_microarcsec <= dec_max_microarcsec),
                CHECK (auto_promote IN (0, 1))
            )
            """,
            "CREATE INDEX alert_streams_status_idx ON alert_streams(status, code)",
            "CREATE INDEX alert_streams_source_idx ON alert_streams(source, code)",
            """
            CREATE TABLE alert_packets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stream_code TEXT NOT NULL REFERENCES alert_streams(code),
                external_id TEXT NOT NULL,
                received_at TEXT NOT NULL,
                ra_microarcsec INTEGER NOT NULL,
                dec_microarcsec INTEGER NOT NULL,
                magnitude_milli INTEGER,
                classification TEXT NOT NULL DEFAULT '',
                score_bps INTEGER NOT NULL DEFAULT 0,
                payload_sha256 TEXT NOT NULL,
                payload_truncated TEXT NOT NULL DEFAULT '',
                payload_bytes INTEGER NOT NULL DEFAULT 0,
                payload_was_truncated INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'new',
                duplicate_of_id INTEGER REFERENCES alert_packets(id),
                duplicate_kind TEXT,
                transient_code TEXT REFERENCES transient_events(code),
                triage_reasons TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('new', 'triaged', 'promoted',
                                  'rejected', 'duplicate')),
                CHECK (score_bps >= 0 AND score_bps <= 10000),
                CHECK (magnitude_milli IS NULL
                       OR (magnitude_milli >= -10000 AND magnitude_milli <= 40000)),
                CHECK (ra_microarcsec >= 0 AND ra_microarcsec <= 1295999999999),
                CHECK (dec_microarcsec >= -324000000000
                       AND dec_microarcsec <= 324000000000),
                CHECK (payload_bytes >= 0),
                CHECK (payload_was_truncated IN (0, 1)),
                CHECK ((status = 'duplicate' AND duplicate_of_id IS NOT NULL
                        AND duplicate_kind IN ('external-id', 'position'))
                       OR (status != 'duplicate' AND duplicate_of_id IS NULL
                           AND duplicate_kind IS NULL)),
                CHECK (status != 'promoted' OR transient_code IS NOT NULL)
            )
            """,
            "CREATE INDEX alert_packets_stream_external_idx "
            "ON alert_packets(stream_code, external_id, id)",
            "CREATE INDEX alert_packets_received_idx " "ON alert_packets(received_at, id)",
            "CREATE INDEX alert_packets_status_idx " "ON alert_packets(status, received_at, id)",
            "CREATE INDEX alert_packets_dec_idx "
            "ON alert_packets(dec_microarcsec, received_at, id)",
            "CREATE INDEX alert_packets_transient_idx " "ON alert_packets(transient_code, id)",
            """
            CREATE TABLE microlensing_events (
                code TEXT PRIMARY KEY,
                target_code TEXT REFERENCES targets(code),
                transient_code TEXT REFERENCES transient_events(code),
                alert_packet_id INTEGER REFERENCES alert_packets(id),
                ra_microarcsec INTEGER NOT NULL,
                dec_microarcsec INTEGER NOT NULL,
                t0_micro_day INTEGER NOT NULL,
                u0_micro INTEGER NOT NULL,
                te_milli_days INTEGER NOT NULL,
                source_magnitude_milli INTEGER NOT NULL,
                blend_bps INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ongoing',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('ongoing', 'peak-passed',
                                  'completed', 'false-alarm')),
                CHECK (ra_microarcsec >= 0 AND ra_microarcsec <= 1295999999999),
                CHECK (dec_microarcsec >= -324000000000
                       AND dec_microarcsec <= 324000000000),
                CHECK (t0_micro_day >= 0 AND t0_micro_day <= 200000000000),
                CHECK (u0_micro >= 1000 AND u0_micro <= 2000000),
                CHECK (te_milli_days >= 100 AND te_milli_days <= 1000000),
                CHECK (source_magnitude_milli >= -10000
                       AND source_magnitude_milli <= 40000),
                CHECK (blend_bps >= 0 AND blend_bps <= 9999)
            )
            """,
            "CREATE INDEX microlensing_events_status_idx "
            "ON microlensing_events(status, t0_micro_day, code)",
            "CREATE INDEX microlensing_events_target_idx "
            "ON microlensing_events(target_code, code)",
            "CREATE INDEX microlensing_events_transient_idx "
            "ON microlensing_events(transient_code, code)",
            """
            CREATE TABLE microlensing_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_code TEXT NOT NULL REFERENCES microlensing_events(code),
                photometry_point_id INTEGER NOT NULL
                    REFERENCES photometry_points(id),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (event_code, photometry_point_id)
            )
            """,
            "CREATE INDEX microlensing_observations_event_idx "
            "ON microlensing_observations(event_code, id)",
            "CREATE INDEX microlensing_observations_point_idx "
            "ON microlensing_observations(photometry_point_id, id)",
        ),
    ),
)
