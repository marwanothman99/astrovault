from astrovault.render import render_report, render_row, render_rows, render_table


def test_table_aligns_columns_and_blanks_none() -> None:
    text = render_table(
        [
            {"code": "tel-1", "minutes": 180, "note": None},
            {"code": "tel-22", "minutes": 45, "note": "ok", "extra": True},
        ]
    )
    lines = text.splitlines()
    assert lines[0].split() == ["code", "minutes", "note", "extra"]
    assert set(lines[1].replace(" ", "")) == {"-"}
    assert "tel-1" in lines[2] and "180" in lines[2]
    assert lines[3].rstrip().endswith("true")
    assert render_table([]) == "(no records)"


def test_rows_footer_and_empty() -> None:
    assert render_rows([], 0) == "no records (total 0)"
    text = render_rows([{"code": "a"}, {"code": "b"}], 5)
    assert text.endswith("showing 2 of 5")
    assert "\n---\n" not in text


def test_row_sorted_keys_and_nested_cell() -> None:
    assert render_row({"b": 2, "a": None}) == "a: \nb: 2"
    assert render_table([{"x": {"k": 1}, "y": [1, 2]}]).splitlines()[2].startswith('{"k": 1}')


def test_report_sections_scalars_and_nesting() -> None:
    payload = {
        "report": "utilisation",
        "filters": {"site_code": None, "from_date": "2027-03-01"},
        "totals": {"runs": 3},
        "by_telescope": {
            "records": [{"telescope_code": "tel-1", "runs": 3}],
            "total": 4,
            "limit": 1,
            "offset": 0,
        },
        "empty_section": {"records": [], "total": 0, "limit": 100, "offset": 0},
        "problems": [],
        "names": ["a", "b"],
        "rows": [{"code": "x"}],
        "blank": {},
    }
    text = render_report(payload)
    assert "report: utilisation" in text
    assert "site_code: " in text
    assert "telescope_code" in text and "showing 1 of 4" in text
    assert "(no records)" in text and "showing 0 of 0" in text
    assert "problems:\n  (none)" in text
    assert "- a" in text
    assert render_report({}) == "(empty report)"


def test_render_report_scalar_lists_and_empty_values() -> None:
    payload = {
        "report": "demo",
        "filters": {"site": None},
        "totals": {"runs": 2},
        "notes": ["first", "second"],
        "empty_list": [],
        "empty_map": {},
    }
    text = render_report(payload)
    assert "- first" in text
    assert "- second" in text
    assert text.count("(none)") == 2


def test_render_report_list_of_mappings() -> None:
    text = render_report({"rows": [{"code": "a", "n": 1}, {"code": "b", "n": 2}]})
    assert "code" in text and "a" in text and "b" in text
