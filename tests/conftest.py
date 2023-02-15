from collections.abc import Iterator
from pathlib import Path

import pytest

from astrovault.store import Store

ACTOR = "ops-lead"


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    with Store(tmp_path / "astrovault.db") as opened:
        yield opened
