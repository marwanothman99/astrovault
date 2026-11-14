"""Searchable and filterable column allowlists for list queries.

The registry helpers' data seam: the only columns a
list endpoint may search or equality-filter by. A column joins a
set here in the same commit that first lists by it, so the generic
list helper can never interpolate a name no reviewer approved.

Search and equality are different promises
-----------------------------------------
A search column is matched by substring against operator text --
names, titles, descriptions -- and is therefore a column whose
contents are prose a human might half-remember. An equality
column is matched exactly against a code or a vocabulary word,
and is therefore a column whose values come from a declared
set. Keeping the two sets separate prevents the quiet category
error of substring-searching a code column (where ``cam-1``
would also match ``cam-10``) or equality-filtering prose (where
nobody can guess the exact string). A column may be in both
sets only when both promises are honestly kept.

Why columns are allowlisted at all
---------------------------------
The generic list helper interpolates the column name into the
WHERE clause; the value is bound, but the name cannot be. These
sets are the reviewed names, and the helper refuses anything
else before building SQL. That refusal is also a usability
feature: a misspelled filter in a script fails loudly with the
column named, instead of returning an empty page that looks
like "no such records" and sends an operator hunting for data
that exists under a slightly different spelling.

Adding a column
---------------
A column joins a set in the commit that first lists by it,
beside the list declaration that uses it, so the reviewer sees
the new query surface and the new permission together. Columns
holding secrets or free-form notes that may contain them are
never search columns, however convenient that would be: search
is a read path, and read paths are where data leaves.

Filter surface is API surface
----------------------------
Every column admitted here becomes a filter scripts may depend
on, so admission is a compatibility commitment: removing a
column later breaks those scripts loudly, by design, rather
than silently returning different rows. That is why columns
join when a command first needs them and not speculatively --
each one is a promise the system then keeps.

Substring search escapes its wildcards
-------------------------------------
Search text containing ``%`` or ``_`` matches those characters
literally, because an operator searching for a detector named
``cam_1`` does not mean ``cam`` followed by anything. The
escaping lives in the list helper beside the column allowlist,
so every search endpoint inherits it and none reimplements it
slightly differently.

Equality columns include codes
-----------------------------
Code columns are equality-filterable wherever children point at
parents, which is what makes "points of this target" and
"magnitudes of this standard" the same shape of question. The
column joins the set when the child list is declared, beside
the parent declaration it depends on.

Search columns are prose columns
-------------------------------
Names, titles, and descriptions are searchable because humans
half-remember them. Codes and vocabulary words are
equality-filtered because machines state them exactly. The
two sets encode that difference, and a column's set membership
is a claim about how its values are known.
"""

from __future__ import annotations

_SEARCH_COLUMNS = frozenset(
    {
        "code",
        "name",
        "full_name",
        "email",
        "country",
        "detector",
        "title",
        "catalogue",
        "pipeline_name",
        "file_path",
        "description",
        "reason",
        "scope_code",
        "visitor_name",
        "visitor_email",
        "summary",
        "notes",
        "grating",
        "subject",
        "recipient_email",
        "dedupe_key",
        "unit",
        "resolution",
        "payee",
        "contact_email",
        "credit_terms",
        "evidence_reference",
        "version_label",
        "doi",
        "question",
        "source_description",
        "image_reference",
        "classifier_id",
        "option_code",
        "kind",
        "provider",
        "cause",
        "journal",
        "arxiv_id",
        "species",
        "element",
        "reference_catalogue",
        "designation",
        "external_id",
        "host_galaxy",
    }
)


_EQUALITY_COLUMNS = frozenset(
    {
        "site_code",
        "telescope_code",
        "institution_code",
        "cycle_code",
        "pi_code",
        "object_type",
        "instrument_code",
        "kind",
        "product_type",
        "run_code",
        "medium",
        "scope_type",
        "scope_code",
        "severity",
        "interlock_type",
        "assigned_to",
        "program_code",
        "guide_code",
        "role",
        "staff_role",
        "home_site_code",
        "staff_code",
        "shift_kind",
        "shift_code",
        "requested_by",
        "replacement_staff_code",
        "outgoing_staff_code",
        "incoming_staff_code",
        "assigned_staff_code",
        "priority",
        "claimed_by",
        "pipeline_name",
        "panel_code",
        "proposal_code",
        "reviewer_code",
        "science_category",
        "chair_code",
        "product_code",
        "investigator_code",
        "channel_code",
        "unit",
        "quality",
        "breach_level",
        "model_code",
        "filter_name",
        "target_code",
        "field_code",
        "event_code",
        "source",
        "classification",
        "config_code",
        "source_code",
        "grant_code",
        "category",
        "agreement_code",
        "project_code",
        "release_code",
        "subject_code",
        "classifier_id",
        "answer_option",
        "archive_location_code",
        "copy_role",
        "fixity_status",
        "policy_code",
        "cause",
        "from_location_code",
        "to_location_code",
        "is_gold",
        "coating",
        "substrate",
        "mirror_code",
        "operator_staff_code",
        "method",
        "publication_code",
        "year",
        "corresponding",
        "author_order",
        "discovery_method",
        "candidate_code",
        "observer_code",
        "lamp_type",
        "lamp_code",
        "solution_code",
        "standard_code",
        "comp_target_code",
        "exposure_id",
        "minor_planet_code",
        "outcome",
        "stream_code",
        "transient_code",
        "format",
        "mount",
        "array_code",
        "antenna_code",
        "ao_system_code",
        "guide_star_code",
        "wfs_kind",
        "guide_star_kind",
        "event",
        "gw_event_code",
        "campaign_code",
        "tile_code",
        "followup_code",
    }
)
