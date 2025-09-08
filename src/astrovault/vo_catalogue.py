"""VO catalogue registry: declared table/column specs and access.

The specs live in :mod:`astrovault.vocab_vo`; this module turns them
into typed objects the query layer compiles against and answers the
``vo tables`` / ``vo columns`` listings. The access predicate of each
table is literal SQL declared beside its spec — identifiers come
only from the declaration, and the single bound value is the as-of
date the embargo rule is evaluated against.
"""

from __future__ import annotations

from dataclasses import dataclass

from astrovault.errors import refuse
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date, utc_now
from astrovault.vocab_vo import CATALOGUE_TABLES


@dataclass(frozen=True)
class ColumnSpec:
    """One queryable column: name, VOTable datatype, unit, UCD, gloss."""

    name: str
    datatype: str
    unit: str
    ucd: str
    description: str

    def as_row(self) -> Row:
        return {
            "name": self.name,
            "datatype": self.datatype,
            "unit": self.unit or None,
            "ucd": self.ucd,
            "description": self.description,
        }


@dataclass(frozen=True)
class TableSpec:
    """One queryable VO table over an operational source table."""

    name: str
    source: str
    description: str
    access_rule: str
    access_sql: str
    columns: tuple[ColumnSpec, ...]

    def column(self, name: str) -> ColumnSpec | None:
        for spec in self.columns:
            if spec.name == name:
                return spec
        return None

    def column_names(self) -> tuple[str, ...]:
        return tuple(spec.name for spec in self.columns)

    def access_params(self, as_of: str) -> tuple[str, ...]:
        """Bound values for the access predicate: the as-of date per ``?``."""
        return (as_of,) * self.access_sql.count("?")


def _build() -> dict[str, TableSpec]:
    catalogue: dict[str, TableSpec] = {}
    for name, source, description, rule, access_sql, columns in CATALOGUE_TABLES:
        catalogue[name] = TableSpec(
            name=name,
            source=source,
            description=description,
            access_rule=rule,
            access_sql=access_sql,
            columns=tuple(ColumnSpec(*column) for column in columns),
        )
    return catalogue


CATALOGUE: dict[str, TableSpec] = _build()


def resolve_as_of(value: str | None) -> str:
    """The date embargoes are judged against: given, else today (UTC)."""
    if value is None:
        return utc_now().date().isoformat()
    return parse_date(value, "as_of").isoformat()


def get_table(name: str) -> TableSpec:
    """Resolve a VO table name (case-insensitive) or refuse, listing choices."""
    spec = CATALOGUE.get(name.strip().lower())
    if spec is None:
        raise refuse(
            "unknown_vo_table",
            f"unknown VO table {name!r}; queryable tables: {', '.join(sorted(CATALOGUE))}",
        )
    return spec


def list_tables(store: Store, *, as_of: str | None = None) -> tuple[list[Row], int]:
    """Every catalogue table with its visible row count as of the date."""
    judged = resolve_as_of(as_of)
    rows: list[Row] = []
    for name in sorted(CATALOGUE):
        spec = CATALOGUE[name]
        sql = "".join(("SELECT COUNT(*) AS n FROM ", spec.source, " t WHERE ", spec.access_sql))
        counted = store.query_one(sql, spec.access_params(judged))
        rows.append(
            {
                "name": spec.name,
                "description": spec.description,
                "access_rule": spec.access_rule,
                "columns": len(spec.columns),
                "visible_rows": int(counted["n"]) if counted is not None else 0,
                "as_of": judged,
            }
        )
    return rows, len(rows)


def list_columns(_store: Store, table: str) -> tuple[list[Row], int]:
    """Column specs of one catalogue table, in declared order."""
    spec = get_table(table)
    rows = [{"table": spec.name, **column.as_row()} for column in spec.columns]
    return rows, len(rows)
