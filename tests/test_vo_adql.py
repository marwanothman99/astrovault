"""ADQL subset: grammar matrix, typed refusals, injection, fuzz.

The parser is pure, so most cases need no database; compiler cases
seed three targets (m31 galaxy mag 3.4 at 10/40, m42 nebula mag 4.0
at 83/-5, faint-1 star mag 18.5 at 200/-30, plus a magnitude-less
dark-1) and assert exact record sets per construct.
"""

import contextlib
import random
import string

import pytest

from astrovault.errors import EnvironmentProblemError, ValidationError
from astrovault.store import Store
from astrovault.vo_adql import AdqlError, tokenize
from astrovault.vo_adql_parse import parse_adql
from astrovault.vo_query import _math_available, execute_query, validate_adql
from tests.conftest import make_target, raises_code


def seed_targets(store: Store) -> None:
    make_target(
        store,
        "m31",
        ra_deg=10.0,
        dec_deg=40.0,
        ra_sexagesimal=None,
        dec_sexagesimal=None,
        magnitude=3.4,
    )
    make_target(
        store,
        "m42",
        name="Orion Nebula",
        object_type="nebula",
        ra_deg=83.0,
        dec_deg=-5.0,
        ra_sexagesimal=None,
        dec_sexagesimal=None,
        magnitude=4.0,
    )
    make_target(
        store,
        "faint-1",
        name="Faint",
        object_type="star",
        ra_deg=200.0,
        dec_deg=-30.0,
        ra_sexagesimal=None,
        dec_sexagesimal=None,
        magnitude=18.5,
    )
    make_target(
        store,
        "dark-1",
        name="Dark",
        object_type="star",
        ra_deg=201.0,
        dec_deg=-31.0,
        ra_sexagesimal=None,
        dec_sexagesimal=None,
        magnitude=None,
    )


def codes(store: Store, adql: str, **kwargs: object) -> list[str]:
    result = execute_query(store, adql, **kwargs)  # type: ignore[arg-type]
    return [str(row["code"]) for row in result["records"]]  # type: ignore[attr-defined]


# --- grammar matrix: each construct, exact outcome -----------------------

CASES = [
    ("SELECT code FROM targets", ["dark-1", "faint-1", "m31", "m42"]),
    ("select CODE from TARGETS where MAGNITUDE < 5", ["m31", "m42"]),
    ("SELECT * FROM targets WHERE code = 'm31'", ["m31"]),
    ("SELECT targets.code FROM targets WHERE targets.magnitude >= 4.0", ["faint-1", "m42"]),
    ("SELECT code FROM targets WHERE magnitude <> 4.0", ["faint-1", "m31"]),
    ("SELECT code FROM targets WHERE magnitude != 4.0", ["faint-1", "m31"]),
    ("SELECT code FROM targets WHERE 5 > magnitude", ["m31", "m42"]),
    ("SELECT code FROM targets WHERE ra_deg < dec_deg", ["m31"]),
    ("SELECT code FROM targets WHERE object_type IN ('galaxy', 'nebula')", ["m31", "m42"]),
    (
        "SELECT code FROM targets WHERE object_type NOT IN ('galaxy', 'nebula')",
        ["dark-1", "faint-1"],
    ),
    ("SELECT code FROM targets WHERE name LIKE 'Orion%'", ["m42"]),
    ("SELECT code FROM targets WHERE name NOT LIKE 'A%'", ["dark-1", "faint-1", "m42"]),
    ("SELECT code FROM targets WHERE magnitude BETWEEN 3.0 AND 10.0", ["m31", "m42"]),
    ("SELECT code FROM targets WHERE magnitude NOT BETWEEN 3.0 AND 10.0", ["faint-1"]),
    ("SELECT code FROM targets WHERE magnitude IS NULL", ["dark-1"]),
    ("SELECT code FROM targets WHERE magnitude IS NOT NULL", ["faint-1", "m31", "m42"]),
    (
        "SELECT code FROM targets WHERE magnitude < 5 OR object_type = 'star' AND dec_deg < -30.5",
        ["dark-1", "m31", "m42"],
    ),
    ("SELECT code FROM targets WHERE NOT (magnitude < 5)", ["faint-1"]),
    ("SELECT code FROM targets WHERE NOT magnitude < 5", ["faint-1"]),
    ("SELECT code FROM targets ORDER BY magnitude DESC", ["faint-1", "m42", "m31", "dark-1"]),
    (
        "SELECT code FROM targets ORDER BY magnitude ASC, code DESC",
        ["dark-1", "m31", "m42", "faint-1"],
    ),
    ("SELECT TOP 2 code FROM targets ORDER BY code", ["dark-1", "faint-1"]),
    ("SELECT code FROM targets ORDER BY code LIMIT 0", []),
    ("SELECT code FROM targets WHERE dec_deg <= -5 AND dec_deg >= -5", ["m42"]),
    ("SELECT code FROM targets WHERE magnitude < .5e1", ["m31", "m42"]),
    ("SELECT code FROM targets WHERE name = 'Orion Nebula';", ["m42"]),
    ("-- a comment\nSELECT code FROM targets /* block */ WHERE code = 'm31'", ["m31"]),
    ('SELECT "code" FROM "targets" WHERE "code" = \'m42\'', ["m42"]),
    (
        "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
        "CIRCLE('ICRS', 10, 40, 1)) = 1",
        ["m31"],
    ),
    (
        "SELECT code FROM targets WHERE CONTAINS(POINT('icrs', ra_deg, dec_deg), "
        "CIRCLE('ICRS', 10, 40, 1))",
        ["m31"],
    ),
    (
        "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
        "CIRCLE('ICRS', 10, 40, 1)) = 0",
        ["dark-1", "faint-1", "m42"],
    ),
    (
        "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
        "CIRCLE('ICRS', 10, 40, 1)) <> 1",
        ["dark-1", "faint-1", "m42"],
    ),
    (
        "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
        "CIRCLE('ICRS', 10, 40, 1)) <> 0",
        ["m31"],
    ),
    ("SELECT code FROM targets WHERE magnitude > -1", ["faint-1", "m31", "m42"]),
]


@pytest.mark.parametrize(("adql", "expected"), CASES)
def test_grammar_matrix(store: Store, adql: str, expected: list[str]) -> None:
    seed_targets(store)
    assert codes(store, adql) == expected


def test_select_star_columns_and_validate_summary(store: Store) -> None:
    seed_targets(store)
    result = execute_query(store, "SELECT * FROM targets WHERE code = 'm31'")
    assert [c["name"] for c in result["columns"]] == [  # type: ignore[attr-defined]
        "code",
        "name",
        "ra_deg",
        "dec_deg",
        "magnitude",
        "object_type",
        "catalogue",
        "status",
    ]
    assert validate_adql("SELECT code, name FROM targets LIMIT 3") == {
        "table": "targets",
        "columns": ["code", "name"],
        "limit": 3,
    }


def test_truncation_cap_semantics(store: Store) -> None:
    seed_targets(store)
    capped = execute_query(store, "SELECT code FROM targets", max_rows=2)
    assert capped["truncated"] is True and capped["row_count"] == 2
    limited = execute_query(store, "SELECT code FROM targets LIMIT 2", max_rows=2)
    assert limited["truncated"] is False and limited["row_count"] == 2
    over = execute_query(store, "SELECT code FROM targets LIMIT 3", max_rows=2)
    assert over["truncated"] is True and over["row_count"] == 2
    exact = execute_query(store, "SELECT code FROM targets", max_rows=4)
    assert exact["truncated"] is False
    with raises_code(ValidationError, "out_of_range"):
        execute_query(store, "SELECT code FROM targets", max_rows=0)
    with raises_code(ValidationError, "out_of_range"):
        execute_query(store, "SELECT code FROM targets", max_rows=10001)


# --- refusals -------------------------------------------------------------

UNSUPPORTED = [
    "SELECT code FROM targets JOIN exposures ON 1 = 1",
    "SELECT code FROM targets GROUP BY object_type",
    "SELECT code FROM targets UNION SELECT code FROM targets",
    "SELECT DISTINCT code FROM targets",
    "SELECT count(*) FROM targets",
    "SELECT code AS c FROM targets",
    "SELECT code FROM (SELECT code FROM targets) t",
    "SELECT code FROM targets WHERE code IN (SELECT code FROM targets)",
    "SELECT code FROM targets WHERE EXISTS (SELECT 1 FROM targets)",
    "SELECT code FROM targets WHERE (SELECT code FROM targets) = 'm31'",
    "SELECT code FROM join",
    "SELECT code FROM targets WHERE magnitude + 1 < 5",
    "SELECT code FROM targets WHERE magnitude < 5 - 1",
    "SELECT code FROM targets WHERE magnitude / 2 < 5",
    "SELECT code FROM targets WHERE magnitude % 2 = 0",
    "SELECT code FROM targets ORDER BY 1",
    "SELECT code FROM targets LIMIT 2 OFFSET 1",
    "SELECT code FROM tap_schema.targets",
    "DELETE FROM targets",
    "INSERT INTO targets VALUES (1)",
    "SELECT code FROM targets; SELECT code FROM targets",
    "SELECT code FROM targets WHERE magnitude = TRUE",
    "SELECT code FROM targets WHERE CONTAINS(POINT('GALACTIC', ra_deg, dec_deg), "
    "CIRCLE('GALACTIC', 10, 40, 1)) = 1",
]

PARSE_ERRORS = [
    "",
    "   ",
    "SELEC code FROM targets",
    "SELECT FROM targets",
    "SELECT code targets",
    "SELECT code FROM",
    "SELECT code FROM targets WHERE",
    "SELECT code FROM targets WHERE magnitude <",
    "SELECT code FROM targets WHERE magnitude = NULL",
    "SELECT code FROM targets WHERE 1 = 1",
    "SELECT code FROM targets WHERE magnitude IN ()",
    "SELECT code FROM targets WHERE magnitude IN (magnitude)",
    "SELECT code FROM targets WHERE name LIKE 5",
    "SELECT code FROM targets WHERE magnitude LIKE '3%'",
    "SELECT code FROM targets WHERE code = 5",
    "SELECT code FROM targets WHERE magnitude = 'bright'",
    "SELECT code FROM targets WHERE ra_deg = name",
    "SELECT code FROM targets WHERE code BETWEEN 'a' AND 5",
    "SELECT code FROM targets WHERE magnitude BETWEEN magnitude AND 5",
    "SELECT code FROM targets WHERE magnitude NOT = 5",
    "SELECT code FROM targets WHERE (magnitude < 5",
    "SELECT code FROM targets WHERE magnitude < 5)",
    "SELECT code FROM targets WHERE code = 'unterminated",
    'SELECT "code FROM targets',
    "SELECT code FROM targets /* unterminated",
    "SELECT code FROM targets WHERE code = 'm31' garbage",
    "SELECT TOP 1.5 code FROM targets",
    "SELECT TOP -1 code FROM targets",
    "SELECT code FROM targets LIMIT 'two'",
    "SELECT TOP 2 code FROM targets LIMIT 2",
    "SELECT code, code FROM targets",
    "SELECT nope FROM targets",
    "SELECT code FROM nowhere",
    "SELECT other.code FROM targets",
    "SELECT code FROM targets WHERE CONTAINS(CIRCLE('ICRS', 10, 40, 1), "
    "POINT('ICRS', ra_deg, dec_deg)) = 1",
    "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
    "CIRCLE('ICRS', 400, 40, 1)) = 1",
    "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
    "CIRCLE('ICRS', 10, 40, 0)) = 1",
    "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
    "CIRCLE('ICRS', 10, 40, 1)) = 2",
    "SELECT code FROM targets WHERE CONTAINS(POINT(ICRS, ra_deg, dec_deg), "
    "CIRCLE('ICRS', 10, 40, 1)) = 1",
    "SELECT code FROM products WHERE CONTAINS(POINT('ICRS', size_bytes, size_bytes), "
    "CIRCLE('ICRS', 10, 40, 1)) = 1",
    "SELECT code FROM targets WHERE magnitude = 9999999999999999999",
    "SELECT code FROM targets WHERE magnitude = 1e999",
    "SELECT code FROM targets WHERE magnitude < -x",
    "SELECT code FROM targets WHERE 5 IS NULL",
    "SELECT code FROM targets WHERE magnitude 5",
    "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
    "POINT('ICRS', ra_deg, dec_deg)) = 1",
    "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
    "CIRCLE('ICRS', 'x', 40, 1)) = 1",
    "SELECT code FROM targets WHERE code = 'm31' # comment",
]


@pytest.mark.parametrize("adql", UNSUPPORTED)
def test_unsupported_constructs_refused_by_name(adql: str) -> None:
    with pytest.raises(AdqlError) as caught:
        parse_adql(adql)
    assert caught.value.code == "adql_unsupported", adql
    assert caught.value.exit_code == 2
    assert caught.value.position >= 1


@pytest.mark.parametrize("adql", PARSE_ERRORS)
def test_malformed_queries_refused_typed(store: Store, adql: str) -> None:
    with pytest.raises(ValidationError) as caught:
        execute_query(store, adql)
    assert caught.value.exit_code == 2, adql


def test_error_positions_point_at_the_token() -> None:
    with pytest.raises(AdqlError) as caught:
        parse_adql("SELECT code FROM targets WHERE magnitude =")
    assert caught.value.position == len("SELECT code FROM targets WHERE magnitude =") + 1
    with pytest.raises(AdqlError) as joined:
        parse_adql("SELECT code FROM targets JOIN x")
    assert joined.value.position == 26


def test_depth_and_size_bounds() -> None:
    deep = "SELECT code FROM targets WHERE " + "(" * 40 + "magnitude < 5" + ")" * 40
    with raises_code(ValidationError, "adql_parse_error"):
        parse_adql(deep)
    negated = "SELECT code FROM targets WHERE " + "NOT " * 40 + "magnitude < 5"
    with raises_code(ValidationError, "adql_parse_error"):
        parse_adql(negated)
    with raises_code(ValidationError, "adql_parse_error"):
        parse_adql("SELECT code FROM targets WHERE name = '" + "x" * 10001 + "'")
    many = "".join(("SELECT code FROM targets WHERE ", " OR ".join(["magnitude < 5"] * 300)))
    with raises_code(ValidationError, "adql_parse_error"):
        parse_adql(many)
    long_chain = "".join(
        ("SELECT code FROM targets WHERE ", " AND ".join(["magnitude < 99"] * 100))
    )
    assert parse_adql(long_chain).table == "targets"  # balanced tree, no stack blowup


def test_tokenizer_shapes() -> None:
    tokens = tokenize("SELECT 'it''s', \"quo\"\"ted\", .5, 2e3, -7 FROM t WHERE a<>'x'")
    kinds = [(t.kind, t.value) for t in tokens]
    assert ("string", "it's") in kinds
    assert ("qident", 'quo"ted') in kinds
    assert ("number", 0.5) in kinds and ("number", 2000.0) in kinds
    assert tokens[-1].kind == "eof"


# --- injection: values bound, identifiers allowlisted ---------------------


def test_injection_attempts_are_bound_or_refused(store: Store) -> None:
    seed_targets(store)
    assert codes(store, "SELECT code FROM targets WHERE name = 'x'' OR ''1''=''1'") == []
    assert (
        codes(store, "SELECT code FROM targets WHERE code = 'm31''; DROP TABLE targets; --'") == []
    )
    assert codes(store, "SELECT code FROM targets WHERE name LIKE '%'' OR 1=1 --'") == []
    assert store.query_one("SELECT COUNT(*) AS n FROM targets")["n"] == 4  # type: ignore[index]
    for hostile in [
        "SELECT code FROM targets WHERE code = 'm31' OR 1 = 1 --",
        "SELECT code FROM targets WHERE code = 'm31'; DROP TABLE targets",
        'SELECT "code; DROP TABLE targets" FROM targets',
        "SELECT code FROM targets WHERE code = 'm31' UNION SELECT code FROM targets",
    ]:
        with pytest.raises(ValidationError):
            execute_query(store, hostile)
    assert store.query_one("SELECT COUNT(*) AS n FROM targets")["n"] == 4  # type: ignore[index]


def test_query_execution_is_read_only(store: Store) -> None:
    seed_targets(store)
    execute_query(store, "SELECT code FROM targets")
    pragma = store.conn.execute("PRAGMA query_only").fetchone()[0]
    assert pragma == 0  # restored after execution


def test_contains_without_sqlite_math_is_typed(store: Store, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    seed_targets(store)
    monkeypatch.setattr("astrovault.vo_query._math_available", lambda _store: False)
    with raises_code(EnvironmentProblemError, "vo_math_unavailable", exit_code=2):
        execute_query(
            store,
            "SELECT code FROM targets WHERE CONTAINS(POINT('ICRS', ra_deg, dec_deg), "
            "CIRCLE('ICRS', 10, 40, 1)) = 1",
        )


def test_math_probe_reports_missing_functions() -> None:
    import sqlite3
    from types import SimpleNamespace

    class BrokenConnection:
        def execute(self, _sql: str) -> None:
            raise sqlite3.OperationalError("no such function: asin")

    assert _math_available(SimpleNamespace(conn=BrokenConnection())) is False  # type: ignore[arg-type]


def test_fuzz_parser_never_tracebacks(store: Store) -> None:
    seed_targets(store)
    rng = random.Random(20261223)  # noqa: S311 - deterministic fuzz seed, not security
    alphabet = string.ascii_letters + string.digits + " '\"(),.;=<>+-*/%_"
    fragments = [
        "SELECT",
        "FROM",
        "WHERE",
        "targets",
        "code",
        "AND",
        "OR",
        "NOT",
        "CONTAINS",
        "POINT",
        "CIRCLE",
        "'ICRS'",
        "IN",
        "LIKE",
        "NULL",
        "1",
        "'m31'",
    ]
    for _ in range(600):
        if rng.random() < 0.5:
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 80)))
        else:
            text = " ".join(rng.choice(fragments) for _ in range(rng.randint(1, 14)))
        with contextlib.suppress(ValidationError):
            execute_query(store, text)  # typed refusal is the only acceptable failure
    assert store.query_one("SELECT COUNT(*) AS n FROM targets")["n"] == 4  # type: ignore[index]
