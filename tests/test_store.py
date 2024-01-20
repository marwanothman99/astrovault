import os
import stat

import pytest

from astrovault.errors import EnvironmentProblemError, NotFoundError, ValidationError
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from tests.conftest import raises_code


def assert_tables_exist(store: Store, tables: tuple[str, ...]) -> None:
    for table in tables:
        row = store.query_one(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        )
        assert row is not None, table


def test_migrations_apply_and_reopen(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "db.sqlite3"
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION
    mode = stat.S_IMODE(os.stat(path).st_mode)
    assert mode == 0o600
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION


def test_transaction_rolls_back_on_error(store: Store) -> None:
    with pytest.raises(RuntimeError), store.transaction():
        store.conn.execute(
            "INSERT INTO institutions(code, name, created_at, updated_at) "
            "VALUES ('x-inst', 'X', 't', 't')"
        )
        raise RuntimeError("crash mid-write")
    assert store.query_one("SELECT code FROM institutions WHERE code = 'x-inst'") is None


def test_nested_transaction_joins_outer(store: Store) -> None:
    with pytest.raises(RuntimeError), store.transaction():
        with store.transaction():
            store.conn.execute(
                "INSERT INTO institutions(code, name, created_at, updated_at) "
                "VALUES ('y-inst', 'Y', 't', 't')"
            )
        raise RuntimeError("outer fails after inner succeeded")
    assert not store.exists("institutions", "y-inst")


def test_fetch_missing_raises_typed(store: Store) -> None:
    with raises_code(NotFoundError, "site_not_found", exit_code=1):
        store.fetch("sites", "nowhere", "site")


def test_audit_requires_actor(store: Store) -> None:
    with store.transaction(), pytest.raises(ValidationError):
        store.audit("", "create", "site", "s1")


def test_failed_migration_leaves_no_cached_connection(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import astrovault.store as store_module
    from astrovault.errors import EnvironmentProblemError

    monkeypatch.setattr(store_module, "MIGRATIONS", ((1, ("CREATE TABLE broken (",)),))
    monkeypatch.setattr(store_module, "LATEST_VERSION", 1)
    store = Store(tmp_path / "broken.db")
    with raises_code(EnvironmentProblemError, "migration_failed"):
        store.connect()
    assert store._conn is None
    # A retry re-attempts (and re-fails) instead of reusing the dead handle.
    with pytest.raises(EnvironmentProblemError):
        store.connect()
    assert store._conn is None


def test_preexisting_loose_database_is_tightened(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "restored.db"
    path.touch()
    os.chmod(path, 0o644)
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        for suffix in ("-wal", "-shm"):
            sidecar = tmp_path / f"restored.db{suffix}"
            if sidecar.exists():
                assert stat.S_IMODE(os.stat(sidecar).st_mode) == 0o600


def test_migration_3_backfills_minutes_and_rates(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A v0.2.0 database (float hours) upgrades to exact integer minutes."""
    import astrovault.store as store_module
    from astrovault.schema import MIGRATIONS

    path = tmp_path / "legacy.db"
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:2])
    monkeypatch.setattr(store_module, "LATEST_VERSION", 2)
    with Store(path) as store:
        conn = store.conn
        conn.execute(
            "INSERT INTO sites(code, name, latitude_deg, longitude_deg, elevation_m, "
            "created_at, updated_at) VALUES ('s1', 'S', 0, 0, 0, 't', 't')"
        )
        conn.execute(
            "INSERT INTO telescopes(code, site_code, name, aperture_m, focal_ratio, "
            "mount_type, created_at, updated_at) "
            "VALUES ('tel-1', 's1', 'T', 2.0, 8.0, 'equatorial', 't', 't')"
        )
        conn.execute(
            "INSERT INTO institutions(code, name, created_at, updated_at) "
            "VALUES ('inst-1', 'I', 't', 't')"
        )
        conn.execute(
            "INSERT INTO investigators(code, institution_code, full_name, email, "
            "created_at, updated_at) VALUES "
            "('pi-1', 'inst-1', 'P', 'p@example.org', 't', 't')"
        )
        conn.execute(
            "INSERT INTO observing_cycles(code, name, starts_on, ends_on, "
            "max_requested_hours, created_at, updated_at) VALUES "
            "('c1', 'C', '2027-01-01', '2027-06-30', 100.5, 't', 't')"
        )
        conn.execute(
            "INSERT INTO proposals(code, cycle_code, pi_code, title, "
            "science_category, requested_hours, created_at, updated_at) VALUES "
            "('p1', 'c1', 'pi-1', 'T', 'stellar', 40.25, 't', 't')"
        )
        conn.execute(
            "INSERT INTO allocations(proposal_code, telescope_code, "
            "allocated_hours, created_at, updated_at) VALUES "
            "('p1', 'tel-1', 10.5, 't', 't')"
        )
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:3])
    monkeypatch.setattr(store_module, "LATEST_VERSION", 3)
    with Store(path) as store:
        assert store.schema_version() == 3
        cycle = store.query_one("SELECT * FROM observing_cycles WHERE code = 'c1'")
        assert cycle is not None and cycle["max_requested_minutes"] == 6030
        assert "max_requested_hours" not in cycle  # float column is gone
        proposal = store.query_one("SELECT * FROM proposals WHERE code = 'p1'")
        assert proposal is not None and proposal["requested_minutes"] == 2415
        allocation = store.query_one("SELECT * FROM allocations")
        assert allocation is not None and allocation["allocated_minutes"] == 630
        telescope = store.query_one("SELECT * FROM telescopes WHERE code = 'tel-1'")
        assert telescope is not None and telescope["hourly_rate_cents"] == 0
        assert_tables_exist(store, ("targets", "observing_runs", "run_targets"))


def test_migration_4_upgrades_v03_database(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A v0.3.0 database (schema 3, with data) upgrades to schema 4 intact."""
    import astrovault.store as store_module
    from astrovault.schema import MIGRATIONS

    path = tmp_path / "v03.db"
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:3])
    monkeypatch.setattr(store_module, "LATEST_VERSION", 3)
    with Store(path) as store:
        store.conn.execute(
            "INSERT INTO sites(code, name, latitude_deg, longitude_deg, elevation_m, "
            "created_at, updated_at) VALUES ('s1', 'S', 0, 0, 0, 't', 't')"
        )
        store.conn.execute(
            "INSERT INTO instruments(code, name, kind, created_at, updated_at) "
            "VALUES ('cam-1', 'Camera', 'imager', 't', 't')"
        )
        assert store.schema_version() == 3
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS)
    monkeypatch.setattr(store_module, "LATEST_VERSION", LATEST_VERSION)
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION
        site = store.query_one("SELECT code FROM sites WHERE code = 's1'")
        assert site is not None  # pre-existing data survives the upgrade
        assert_tables_exist(
            store,
            (
                "calibration_plans",
                "calibration_frames",
                "exposures",
                "data_products",
                "archive_locations",
            ),
        )
        assert store.conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_registry_helpers_reject_unknown_identifiers(store: Store) -> None:
    from astrovault.registry_common import fetch_by_id, insert_row

    with raises_code(ValidationError, "unknown_table"):
        fetch_by_id(store, "sites", 1, "site")
    with raises_code(ValidationError, "unknown_table"):
        insert_row(store, "audit_log", {"actor": "x"})
    with raises_code(ValidationError, "unknown_column"):
        insert_row(store, "sites", {"code; DROP TABLE sites": "x"})


def test_migration_5_upgrades_v04_database(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A v0.4.0 database (schema 4, with data) upgrades to schema 5 intact."""
    import astrovault.store as store_module
    from astrovault.schema import MIGRATIONS

    path = tmp_path / "v04.db"
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:4])
    monkeypatch.setattr(store_module, "LATEST_VERSION", 4)
    with Store(path) as store:
        store.conn.execute(
            "INSERT INTO sites(code, name, latitude_deg, longitude_deg, elevation_m, "
            "created_at, updated_at) VALUES ('s1', 'S', 0, 0, 0, 't', 't')"
        )
        assert store.schema_version() == 4
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS)
    monkeypatch.setattr(store_module, "LATEST_VERSION", LATEST_VERSION)
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION
        assert store.exists("sites", "s1")  # pre-existing data survives
        assert_tables_exist(
            store,
            (
                "maintenance_windows",
                "safety_interlocks",
                "incidents",
                "environmental_readings",
                "site_conditions",
                "asset_maintenance_config",
            ),
        )
        assert store.conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_migrations_upgrade_v05_database(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A v0.5.0 database (schema 5, with data) upgrades to latest intact."""
    import astrovault.store as store_module
    from astrovault.schema import MIGRATIONS

    path = tmp_path / "v05.db"
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:5])
    monkeypatch.setattr(store_module, "LATEST_VERSION", 5)
    with Store(path) as store:
        store.conn.execute(
            "INSERT INTO institutions(code, name, created_at, updated_at) "
            "VALUES ('astro-inst', 'Institute', 't', 't')"
        )
        assert store.schema_version() == 5
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS)
    monkeypatch.setattr(store_module, "LATEST_VERSION", LATEST_VERSION)
    with Store(path) as store:
        assert store.schema_version() == 7 == LATEST_VERSION
        assert store.exists("institutions", "astro-inst")
        assert_tables_exist(
            store,
            (
                "visitor_programs",
                "bookings",
                "credit_accounts",
                "credit_transactions",
                "invoices",
                "invoice_lines",
                "invoice_payments",
                "actors",
            ),
        )
        columns = {row["name"] for row in store.query("PRAGMA table_info(allocations)")}
        assert {"credit_institution_code", "charged_minutes", "charge_unfunded"} <= columns
        assert store.conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_registry_write_and_list_guards(store: Store) -> None:
    from astrovault import registry_common as rc

    with raises_code(ValidationError, "unknown_table"):
        rc.update_row(store, "audit_log", 1, {"actor": "x"})
    with raises_code(ValidationError, "unknown_column"):
        rc.update_row(store, "sites", "s1", {"name; DROP TABLE sites": "x"})
    with raises_code(ValidationError, "unknown_table"):
        rc.paged_table(store, "schema_migrations", order_by="version")
    with raises_code(ValidationError, "unknown_table"):
        rc.list_child_rows(store, "bookings", "pub-night")


def test_savepoint_rolls_back_one_row_only(store: Store) -> None:
    with store.transaction():
        store.conn.execute(
            "INSERT INTO institutions(code, name, created_at, updated_at) "
            "VALUES ('keep', 'Keep', 't', 't')"
        )
        try:
            with store.savepoint():
                store.conn.execute(
                    "INSERT INTO institutions(code, name, created_at, updated_at) "
                    "VALUES ('drop', 'Drop', 't', 't')"
                )
                raise RuntimeError("row failed")
        except RuntimeError:
            pass
    assert store.exists("institutions", "keep")
    assert not store.exists("institutions", "drop")
    with pytest.raises(EnvironmentProblemError):
        with store.savepoint():
            pass
