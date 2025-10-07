"""Declared vocabularies: Virtual Observatory style data access.

The VO layer exposes a fixed catalogue of queryable tables over the
operational database. Each table is declared once here: its VO name,
the source table it reads, a description, the access rule in words,
the access predicate as literal SQL (``t`` is the source alias; each
``?`` binds the as-of date), and its columns as
``(name, datatype, unit, ucd, description)`` tuples. Datatypes are
the VOTable subset Astrovault emits: ``char``, ``int``, and ``double``.

Access rule, enforced in the query layer for every VO read (cone
search, ADQL, saved-query runs): only public data is exposed. A data
product is public once it is validated or archived and its
proprietary embargo has passed (``proprietary_until`` is null or
before the as-of date; the embargo covers that date inclusively, as
in data rights). Exposures and classification subjects are exposed
only through a public product, publications only once published,
targets only while active, and facilities only while not
decommissioned. Internal columns never enter the catalogue: product
file paths and checksums, subject gold answers and expert fields,
proposal abstracts, and actor data are absent by construction, so no
query can select them.
"""

from __future__ import annotations

# Export formats for query and cone results. ``json`` is the row
# payload as a JSON document; the CLI's global ``--json`` keeps its
# usual meaning for the non-export commands.
VO_FORMATS = ("votable", "csv", "json")

# Saved-query sharing: public queries are visible to every actor,
# private ones only to their owner (see vo_saved).
VO_VISIBILITIES = ("public", "private")

# Row cap for one VO query: results beyond the cap are truncated and
# reported as a partial answer (exit 1), never silently dropped.
VO_DEFAULT_MAX_ROWS = 1000
VO_MAX_ROWS = 10000

# ADQL text limits: a saved or ad-hoc query is a statement, not a
# program; these bounds keep the parser's work proportional and small.
VO_MAX_ADQL_CHARS = 10000
VO_MAX_ADQL_TOKENS = 1000
VO_MAX_ADQL_DEPTH = 32

# (vo name, source table, description, access rule, access SQL, columns)
CATALOGUE_TABLES = (
    (
        "targets",
        "targets",
        "Catalogue observing targets with sky positions.",
        "active targets only; retired targets are withdrawn from the catalogue",
        "t.status = 'active'",
        (
            ("code", "char", "", "meta.id", "stable target code"),
            ("name", "char", "", "meta.id", "target display name"),
            ("ra_deg", "double", "deg", "pos.eq.ra", "right ascension, ICRS degrees"),
            ("dec_deg", "double", "deg", "pos.eq.dec", "declination, ICRS degrees"),
            ("magnitude", "double", "mag", "phot.mag", "catalogue magnitude, if recorded"),
            ("object_type", "char", "", "src.class", "object classification"),
            ("catalogue", "char", "", "meta.id", "source catalogue name, if recorded"),
            ("status", "char", "", "meta.code", "lifecycle status (active in this view)"),
        ),
    ),
    (
        "exposures",
        "exposures",
        "Captured exposures that produced public data products.",
        "captured exposures with at least one public product only",
        "t.status = 'captured' AND EXISTS (SELECT 1 FROM data_products p "
        "WHERE p.exposure_id = t.id AND p.status IN ('validated', 'archived') "
        "AND (p.proprietary_until IS NULL OR p.proprietary_until < ?))",
        (
            ("id", "int", "", "meta.id", "exposure identifier"),
            ("run_code", "char", "", "meta.id", "observing run code"),
            ("target_code", "char", "", "meta.id", "target code, if pointed at one"),
            ("instrument_code", "char", "", "meta.id", "instrument code"),
            ("started_at", "char", "", "time.epoch", "exposure start, UTC ISO text"),
            ("duration_seconds", "int", "s", "time.duration", "exposure duration"),
            ("filter_name", "char", "", "instr.filter", "filter name"),
            ("status", "char", "", "meta.code", "lifecycle status (captured in this view)"),
            ("seeing_milli_arcsec", "int", "mas", "instr.obsty.seeing", "seeing, thousandths"),
            ("airmass_milli", "int", "", "obs.airMass", "airmass, thousandths"),
        ),
    ),
    (
        "products",
        "data_products",
        "Public data products: validated or archived, embargo passed.",
        "validated/archived products whose proprietary embargo has passed",
        "t.status IN ('validated', 'archived') "
        "AND (t.proprietary_until IS NULL OR t.proprietary_until < ?)",
        (
            ("code", "char", "", "meta.id", "stable product code"),
            ("product_type", "char", "", "meta.code", "raw/reduced/calibrated/stack/..."),
            ("pipeline_name", "char", "", "meta.software", "producing pipeline name"),
            ("pipeline_version", "char", "", "meta.software", "producing pipeline version"),
            ("size_bytes", "int", "byte", "phys.size", "exact size in bytes"),
            ("status", "char", "", "meta.code", "validated or archived in this view"),
            ("proprietary_until", "char", "", "time", "embargo end date, if any"),
            ("run_code", "char", "", "meta.id", "observing run code"),
            ("exposure_id", "int", "", "meta.id", "source exposure identifier, if any"),
            ("derived_from_code", "char", "", "meta.id", "parent product code, if derived"),
            ("created_at", "char", "", "time.epoch", "creation time, UTC ISO text"),
        ),
    ),
    (
        "publications",
        "publications",
        "Published scholarly record of work the network enabled.",
        "published publications only; drafts and in-review work are not exposed",
        "t.status = 'published'",
        (
            ("code", "char", "", "meta.id", "stable publication code"),
            ("title", "char", "", "meta.title", "publication title"),
            ("kind", "char", "", "meta.code", "journal-article/preprint/thesis/..."),
            ("status", "char", "", "meta.code", "editorial status (published in this view)"),
            ("journal", "char", "", "meta.bib.journal", "journal or venue text"),
            ("year", "int", "yr", "time", "publication year, if recorded"),
            ("doi", "char", "", "meta.ref.doi", "digital object identifier, if recorded"),
            ("arxiv_id", "char", "", "meta.ref", "arXiv identifier, if recorded"),
            ("citation_count", "int", "", "meta.bib", "latest recorded citation count"),
            ("published_on", "char", "", "time", "publication date, if recorded"),
        ),
    ),
    (
        "subjects",
        "classification_subjects",
        "Citizen-science subjects cut from public products.",
        "subjects whose source product is public; gold answers never exposed",
        "EXISTS (SELECT 1 FROM data_products p "
        "WHERE p.code = t.product_code AND p.status IN ('validated', 'archived') "
        "AND (p.proprietary_until IS NULL OR p.proprietary_until < ?))",
        (
            ("code", "char", "", "meta.id", "stable subject code"),
            ("project_code", "char", "", "meta.id", "classification project code"),
            ("product_code", "char", "", "meta.id", "source product code"),
            ("status", "char", "", "meta.code", "classification lifecycle status"),
            ("consensus_answer", "char", "", "meta.code", "consensus answer, if reached"),
            ("consensus_bps", "int", "bp", "stat", "consensus share, basis points"),
            ("classification_count", "int", "", "meta.number", "classifications received"),
        ),
    ),
    (
        "telescopes",
        "telescopes",
        "Telescopes of the network that are not decommissioned.",
        "telescopes not decommissioned; hourly rates are not exposed",
        "t.status != 'decommissioned'",
        (
            ("code", "char", "", "meta.id", "stable telescope code"),
            ("site_code", "char", "", "meta.id", "host site code"),
            ("name", "char", "", "meta.id", "telescope display name"),
            ("aperture_m", "double", "m", "instr.tel", "aperture in metres"),
            ("focal_ratio", "double", "", "instr.tel", "focal ratio"),
            ("mount_type", "char", "", "instr.tel", "mount type"),
            ("status", "char", "", "meta.code", "operational lifecycle status"),
        ),
    ),
    (
        "sites",
        "sites",
        "Observatory sites that are not decommissioned.",
        "sites not decommissioned",
        "t.status != 'decommissioned'",
        (
            ("code", "char", "", "meta.id", "stable site code"),
            ("name", "char", "", "meta.id", "site display name"),
            ("country", "char", "", "meta.id", "host country"),
            ("latitude_deg", "double", "deg", "pos.earth.lat", "geographic latitude"),
            ("longitude_deg", "double", "deg", "pos.earth.lon", "geographic longitude"),
            ("elevation_m", "double", "m", "pos.earth.altitude", "elevation in metres"),
            ("timezone", "char", "", "time", "site timezone name"),
            ("status", "char", "", "meta.code", "operational lifecycle status"),
        ),
    ),
)


# Constructs refused by name wherever they appear as a clause.
UNSUPPORTED_CLAUSES = {
    "JOIN": "joins",
    "INNER": "joins",
    "LEFT": "joins",
    "RIGHT": "joins",
    "FULL": "joins",
    "CROSS": "joins",
    "GROUP": "GROUP BY aggregation",
    "HAVING": "HAVING",
    "UNION": "set operations (UNION/INTERSECT/EXCEPT)",
    "INTERSECT": "set operations (UNION/INTERSECT/EXCEPT)",
    "EXCEPT": "set operations (UNION/INTERSECT/EXCEPT)",
    "DISTINCT": "DISTINCT",
    "CASE": "CASE expressions",
    "CAST": "CAST expressions",
    "EXISTS": "EXISTS subqueries",
    "OFFSET": "OFFSET paging (use LIMIT)",
    "FETCH": "FETCH FIRST paging (use LIMIT)",
    "INTO": "SELECT INTO",
    "WINDOW": "window functions",
    "OVER": "window functions",
}
