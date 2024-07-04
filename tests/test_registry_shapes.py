"""Registry shape factories: unknown list filters are refused."""

from astrovault.errors import ValidationError
from astrovault.sites import list_sites
from astrovault.store import Store
from astrovault.telescopes import list_telescopes
from tests.conftest import raises_code


def test_lister_unknown_filters_refused(store: Store) -> None:
    with raises_code(ValidationError, "unknown_filter", 2):
        list_sites(store, bogus="x")  # type: ignore[call-arg]
    with raises_code(ValidationError, "unknown_filter", 2):
        list_telescopes(store, bogus="x")  # type: ignore[call-arg]
    # The declared equality filter still works, as does no filter.
    assert list_telescopes(store, site_code="cerro-alto") == ([], 0)
    assert list_sites(store) == ([], 0)
