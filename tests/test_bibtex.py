"""BibTeX parser/renderer: subset, nested braces, escapes, fuzz.

The parser is pure and never raises: malformed entries become entry
errors with line numbers and the scanner resynchronises, which the
seeded fuzz loop proves over random byte soup.
"""

import random
import string

from astrovault import bibtex, latex_text

SAMPLE = r"""
% a comment
@string{joe = {Journal of Examples}}
@comment{ignored {nested} block}
@article{doe2027transits,
  author = {Doe, Jane and Smith, John and {Smith and Wesson Consortium}},
  title = {Transits of {a} Distant {W}orld \& Other Tales},
  journal = joe # { (special issue)},
  year = 2027,
  month = aug,
  doi = {10.12345/example.1},
  eprint = {2401.01234},
  archivePrefix = {arXiv},
}
@inproceedings(lee2026,
  author = "Lee, Kim",
  title = "Caf\'e \"Uber Alles -- a Study",
  booktitle = {Proceedings of Examples},
  year = {2026}
)
"""


def test_parse_sample_entries() -> None:
    entries, errors = bibtex.parse_bibtex(SAMPLE)
    assert errors == []
    assert [entry.key for entry in entries] == ["doe2027transits", "lee2026"]
    first = entries[0]
    assert first.entry_type == "article" and first.index == 1
    assert first.authors == ("Doe, Jane", "Smith, John", "Smith and Wesson Consortium")
    assert first.fields["title"] == "Transits of a Distant World & Other Tales"
    assert first.fields["journal"] == "Journal of Examples (special issue)"
    assert first.fields["year"] == "2027" and first.fields["month"] == "8"
    second = entries[1]
    assert second.fields["title"] == "Café Über Alles \u2013 a Study"
    assert second.authors == ("Lee, Kim",)


def test_parse_errors_resynchronise() -> None:
    text = (
        "@article{good-1, title = {One}, year = {2027}}\n"
        "@article{bad-1, title {Missing equals}}\n"
        "@article{, title = {No key}}\n"
        "@book{good-2, title = {Two}}\n"
        "@article{dup-1, title = {A}, title = {B}}\n"
        "@article{open-1, title = {Never closed}\n"
    )
    entries, errors = bibtex.parse_bibtex(text)
    assert [entry.key for entry in entries] == ["good-1", "good-2"]
    codes = [error["error"] for error in errors]
    assert codes == [
        "bibtex_field_malformed",
        "bibtex_key_missing",
        "bibtex_field_duplicate",
        "bibtex_entry_unterminated",
    ]
    assert all(isinstance(error["line"], int) for error in errors)


def test_parse_never_raises_on_garbage() -> None:
    entries, errors = bibtex.parse_bibtex(b"\xff\xfe\x00@article{")
    assert entries == [] and errors[0]["error"] == "bibtex_not_text"
    rng = random.Random(20271223)  # noqa: S311 - seeded fuzz
    alphabet = string.printable + '@{}"=#,%\\'
    for _ in range(300):
        soup = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 400)))
        entries, errors = bibtex.parse_bibtex(soup)
        assert isinstance(entries, list) and isinstance(errors, list)
        for entry in entries:
            assert entry.key and entry.entry_type
    for soup in ("", "@", "@{", "@article", "@article{", "@string{x", "@string{x="):
        entries, errors = bibtex.parse_bibtex(soup)
        assert isinstance(entries, list)


def test_escape_and_render_round_trip() -> None:
    title = "Braces {here} & 100% of $5 #tag under_score ~tilde ^caret \\ slash é"
    rendered = latex_text.render_entry(
        "article", "pub-1", [("author", "Doe, Jane"), ("title", title), ("year", "2027")]
    )
    entries, errors = bibtex.parse_bibtex(rendered)
    assert errors == []
    assert entries[0].fields["title"] == title
    assert entries[0].authors == ("Doe, Jane",)
    assert latex_text.clean_value(r"Jalape\~no \aa \ae \oe \o \ss") == "Jalapeño å æ œ ø ß"
    assert latex_text.split_authors("A and B and C") == ("A", "B", "C")
