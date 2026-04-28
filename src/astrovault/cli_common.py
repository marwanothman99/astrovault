"""Declared boundary for declarative CLI registration.

This module is the public import surface the per-entity CLI
modules use (``from astrovault import cli_common as cc``); the
implementations live at their seams in ``cli_args`` (argument
specs and shared flag shapes), ``cli_command`` (the ``Command``
spec and its factories), and ``cli_groups`` (parser registration
and the entity trio). The boundary is documented here rather than
being a silent facade: new code may import a seam module
directly, and nothing but re-exports may ever live in this file.

A declared boundary for CLI declarations
---------------------------------------
This module re-exports the argument shapes, command builders,
and group registration helpers from the seam modules they were
split into, because every CLI declaration module imports them
through this name. As with the registry boundary, the homes
are decided -- arguments, commands, groups -- and this module
is the documented meeting point, not a place where new
behaviour accumulates. New declaration helpers are written in
their seam module and re-exported here in the same commit, so
the boundary list and the implementation cannot drift apart;
the list is computed from the imports to make that structural.

Declarations, not logic
-----------------------
Nothing reachable from here contains domain rules. The command
builders know how to turn a declaration into argparse wiring,
payload rendering, and exit codes; they do not know what a
photometry point is. That separation is what lets the command
reference be generated from declarations and guard-tested
against them: the reference cannot promise a command the
parser does not have, because both are read from the same
specs.

The boundary is read-only surface
--------------------------------
Nothing is defined in this module; it only re-exports. That
emptiness is the guarantee that the split is real: behaviour
lives in arguments, commands, and groups, each reviewable
alone, and this file is a table of contents. A future helper
that seems to belong here belongs in one of the seams, and the
review question is which one, asked while the helper is new.

Computed exports, same discipline
---------------------------------
The export list here is computed from the imports for the same
reason as the registry boundary: one source of truth, no
second list to drift. What is imported is what is exported,
and review reads the imports.
"""

from __future__ import annotations

from astrovault.cli_args import (
    CODE as CODE,
)
from astrovault.cli_args import (
    DESCRIPTION as DESCRIPTION,
)
from astrovault.cli_args import (
    ENDS_AT as ENDS_AT,
)
from astrovault.cli_args import (
    ID as ID,
)
from astrovault.cli_args import (
    LIMIT_OFFSET_ARGS as LIMIT_OFFSET_ARGS,
)
from astrovault.cli_args import (
    NAME as NAME,
)
from astrovault.cli_args import (
    NOTES as NOTES,
)
from astrovault.cli_args import (
    PAGE_ARGS as PAGE_ARGS,
)
from astrovault.cli_args import (
    REASON as REASON,
)
from astrovault.cli_args import (
    SKY_POSITION_ARGS as SKY_POSITION_ARGS,
)
from astrovault.cli_args import (
    STARTS_AT as STARTS_AT,
)
from astrovault.cli_args import (
    Arg as Arg,
)
from astrovault.cli_args import (
    arg as arg,
)
from astrovault.cli_args import (
    choice as choice,
)
from astrovault.cli_args import (
    date_arg as date_arg,
)
from astrovault.cli_args import (
    instrument_arg as instrument_arg,
)
from astrovault.cli_args import (
    int_arg as int_arg,
)
from astrovault.cli_args import (
    opt as opt,
)
from astrovault.cli_args import (
    req as req,
)
from astrovault.cli_args import (
    site_arg as site_arg,
)
from astrovault.cli_args import (
    staff_arg as staff_arg,
)
from astrovault.cli_args import (
    target_arg as target_arg,
)
from astrovault.cli_args import (
    telescope_arg as telescope_arg,
)
from astrovault.cli_args import (
    text_arg as text_arg,
)
from astrovault.cli_command import (
    Command as Command,
)
from astrovault.cli_command import (
    code_mutate as code_mutate,
)
from astrovault.cli_command import (
    code_read as code_read,
)
from astrovault.cli_command import (
    exit_if as exit_if,
)
from astrovault.cli_command import (
    exit_unless as exit_unless,
)
from astrovault.cli_command import (
    list_command as list_command,
)
from astrovault.cli_command import (
    mutate as mutate,
)
from astrovault.cli_command import (
    mutate_report as mutate_report,
)
from astrovault.cli_command import (
    mutate_rows as mutate_rows,
)
from astrovault.cli_command import (
    page_from_args as page_from_args,
)
from astrovault.cli_command import (
    paged_command as paged_command,
)
from astrovault.cli_command import (
    partial_report as partial_report,
)
from astrovault.cli_command import (
    read_command as read_command,
)
from astrovault.cli_command import (
    reading_commands as reading_commands,
)
from astrovault.cli_command import (
    report_command as report_command,
)
from astrovault.cli_command import (
    row_command as row_command,
)
from astrovault.cli_command import (
    rows_command as rows_command,
)
from astrovault.cli_command import (
    show_command as show_command,
)
from astrovault.cli_command import (
    status_command as status_command,
)
from astrovault.cli_groups import (
    Entity as Entity,
)
from astrovault.cli_groups import (
    add_command as add_command,
)
from astrovault.cli_groups import (
    add_group as add_group,
)
from astrovault.cli_groups import (
    admin_group as admin_group,
)
from astrovault.cli_groups import (
    backup_group as backup_group,
)
from astrovault.cli_groups import (
    billing_group as billing_group,
)
from astrovault.cli_groups import (
    entity_commands as entity_commands,
)
from astrovault.cli_groups import (
    registry_group as registry_group,
)
from astrovault.cli_groups import (
    safety_group as safety_group,
)
from astrovault.cli_groups import (
    scheduling_group as scheduling_group,
)
from astrovault.cli_groups import (
    system_group as system_group,
)

__all__ = sorted(name for name in globals() if not name.startswith("__"))
