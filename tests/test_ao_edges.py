"""Coverage edges for AO updates that state only one field at a time.

Name-only updates exercise the branches where every quantity is
absent: the update must still apply, audit, and leave the exact
integers untouched.

Edge tests exist for coverage of single-field updates and name-only
changes: paths that are behaviourally dull but must not rot. Each
asserts the changed field and the untouched neighbours, because an
update that silently resets a sibling field is the classic failure
of partial-update code.

Single-field update tests guard the partial-update branches where
every quantity is absent and only a name or note changes.
"""

from __future__ import annotations

from astrovault import ao_budgets, ao_systems, guide_stars
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_ao_budgets import make_budget
from tests.test_guide_stars import seed_guide_stars


def test_name_only_updates(store: Store) -> None:
    seed_guide_stars(store)
    make_budget(store)
    budget = ao_budgets.update_ao_budget(store, actor=ACTOR, code="budget-1", name="As-built")
    assert budget["name"] == "As-built" and budget["total_rss_nm"] == 50
    system = ao_systems.update_ao_system(store, actor=ACTOR, code="ao-1", wfs_kind="pyramid")
    assert system["wfs_kind"] == "pyramid" and system["actuators"] == 1000
    natural = guide_stars.update_guide_star(store, actor=ACTOR, code="ngs-1", name="Guide Uno")
    assert natural["name"] == "Guide Uno" and natural["magnitude_milli"] == 8250
    laser = guide_stars.update_guide_star(store, actor=ACTOR, code="lgs-1", name="Sodium Two")
    assert laser["name"] == "Sodium Two" and laser["laser_power_tenths_w"] == 225
