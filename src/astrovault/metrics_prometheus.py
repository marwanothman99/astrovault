"""Prometheus text exposition for ``astrovault metrics --format prometheus``.

Astrovault has no HTTP server and this module does not add one: the
exposition is text an operator writes to a file on a cron schedule
(``--output`` writes atomically) for a node-exporter textfile
collector or any scraper that reads files. That scrape-by-cron model
is the honest ceiling of a CLI; the format itself follows the
Prometheus exposition spec — ``HELP``/``TYPE`` per family, label
values escaped, families and samples in deterministic sorted order.

Gauges carry current state (entity counts by status, the headline
summary figures metrics already computes, schema version, recent
errors). Counters carry only monotonic totals the database actually
records: audit actions and recorded error events, by their labels.
There are no histograms: a CLI invocation measures no request
latencies worth bucketing, and inventing them would be decoration.

Spectroscopy gauges use the same exposition discipline as
the rest: stable metric names, labels only where the
cardinality is bounded by a vocabulary, and no per-object
series.  A gauge per lamp code would grow with every
replacement lamp the network ever buys; a count of lamps
near lifetime answers the alerting question -- order a
lamp soon -- without turning the textfile into a registry
dump.  Active-solution count is the calibration coverage
signal an alert can watch for a drop to zero.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from astrovault.error_events import recent_error_count
from astrovault.errors import unusable
from astrovault.metrics import metrics
from astrovault.store import Store

# Summary sections whose integer values become gauges. Nested values
# (the optics last-night block) and nulls are skipped, never coerced.
_SUMMARY_SECTIONS = (
    "safety",
    "billing",
    "staffing",
    "pipeline",
    "tac",
    "engineering",
    "surveys",
    "funding",
    "releases",
    "preservation",
    "facilities",
    "optics",
    "publications",
    "vo",
    "exoplanets",
    "spectroscopy",
    "photometry",
    "astrometry",
    "minor_planets",
    "microlensing",
    "radio",
    "ao",
    "gw",
)


def escape_label_value(value: str) -> str:
    """Prometheus label-value escaping: backslash, quote, newline."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _sample(name: str, labels: dict[str, str], value: int) -> str:
    if not labels:
        return f"{name} {value}"
    rendered = ",".join(f'{key}="{escape_label_value(labels[key])}"' for key in sorted(labels))
    return f"{name}{{{rendered}}} {value}"


class _Exposition:
    """Collects metric families, then renders them in sorted order."""

    def __init__(self) -> None:
        self._families: dict[str, tuple[str, str, list[str]]] = {}

    def declare(self, name: str, help_text: str, kind: str) -> None:
        """Register a family even when it has no samples yet.

        A scraper keying on HELP/TYPE presence should see the same
        families on an empty database as on a populated one.
        """
        self._families.setdefault(name, (help_text, kind, []))

    def add(self, name: str, help_text: str, kind: str, labels: dict[str, str], value: int) -> None:
        family = self._families.setdefault(name, (help_text, kind, []))
        family[2].append(_sample(name, labels, value))

    def render(self) -> str:
        lines: list[str] = []
        for name in sorted(self._families):
            help_text, kind, samples = self._families[name]
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} {kind}")
            lines.extend(sorted(samples))
        return "\n".join(lines) + "\n"


def render_prometheus(store: Store) -> str:
    """The full exposition for the current database state."""
    payload = metrics(store)
    exposition = _Exposition()
    exposition.declare("astrovault_entity_records", "Records by entity and status.", "gauge")
    exposition.declare("astrovault_audit_actions_total", "Audited mutations by action.", "counter")
    exposition.declare(
        "astrovault_error_events_total", "Recorded error events by error code.", "counter"
    )
    by_status = payload["by_status"]
    assert isinstance(by_status, dict)  # noqa: S101 - metrics contract
    for entity in sorted(by_status):
        counts = by_status[entity]
        assert isinstance(counts, dict)  # noqa: S101 - metrics contract
        for status in sorted(counts):
            exposition.add(
                "astrovault_entity_records",
                "Records by entity and status.",
                "gauge",
                {"entity": entity, "status": status},
                int(counts[status]),
            )
    totals = payload["totals"]
    assert isinstance(totals, dict)  # noqa: S101 - metrics contract
    for entity in sorted(totals):
        exposition.add(
            "astrovault_entity_total",
            "Total records by entity.",
            "gauge",
            {"entity": entity},
            int(totals[entity]),
        )
    for key, help_text in (
        ("reviews", "Total peer reviews."),
        ("audit_entries", "Total audit trail entries."),
        ("archive_used_bytes", "Archive bytes in use."),
        ("archive_capacity_bytes", "Archive capacity in bytes."),
    ):
        value = payload[key]
        assert isinstance(value, int)  # noqa: S101 - metrics contract
        exposition.add(f"astrovault_{key}", help_text, "gauge", {}, value)
    for section in _SUMMARY_SECTIONS:
        values = payload[section]
        assert isinstance(values, dict)  # noqa: S101 - metrics contract
        for key in sorted(values):
            value = values[key]
            if isinstance(value, bool) or not isinstance(value, int):
                continue
            exposition.add(
                f"astrovault_{section}_{key}",
                f"Headline {section} figure: {key}.",
                "gauge",
                {},
                value,
            )
    for row in store.query(
        "SELECT action, COUNT(*) AS n FROM audit_log GROUP BY action ORDER BY action"
    ):
        exposition.add(
            "astrovault_audit_actions_total",
            "Audited mutations by action.",
            "counter",
            {"action": str(row["action"])},
            int(row["n"]),
        )
    for row in store.query(
        "SELECT error_code, COUNT(*) AS n FROM error_events "
        "GROUP BY error_code ORDER BY error_code"
    ):
        exposition.add(
            "astrovault_error_events_total",
            "Recorded error events by error code.",
            "counter",
            {"error_code": str(row["error_code"])},
            int(row["n"]),
        )
    exposition.add(
        "astrovault_error_events_last_24h",
        "Recorded error events in the last 24 hours.",
        "gauge",
        {},
        recent_error_count(store),
    )
    exposition.add(
        "astrovault_schema_version",
        "Applied schema migration version.",
        "gauge",
        {},
        store.schema_version(),
    )
    exposition.add("astrovault_up", "The metrics command answered.", "gauge", {}, 1)
    return exposition.render()


def write_text_atomic(path: str, text: str) -> int:
    """Write ``text`` to ``path`` atomically (0600), returning byte count.

    The temporary file lives in the destination directory so the
    rename never crosses filesystems, and a reader (the textfile
    collector) sees either the old exposition or the new one, never a
    torn half. A failure removes the temporary and raises a typed
    environment error naming the destination.
    """
    target = Path(path)
    temporary = target.parent / f".{target.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temporary, target)
        os.chmod(target, 0o600)
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise unusable(
            "metrics_output_unusable", f"cannot write metrics output {path}: {exc}"
        ) from exc
    return len(text.encode("utf-8"))
