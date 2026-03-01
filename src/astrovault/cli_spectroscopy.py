"""CLI declarations for spectroscopy: ``lamp``/``wavesol``/``feature``.

The three groups mirror the operator's three questions and live
at their seams in ``cli_lamps``, ``cli_wavesol``, and
``cli_features``, composing the shared argument shapes in
``cli_spectroscopy_args``. This module only registers them, in
calibration order: the hardware, the solution fitted from it,
then the science lines measured under that solution. Partial
answers exit 1 with the full payload: drift beyond tolerance, a
redshift group with outliers or truncation, and an identification
list truncated at its limit.
"""

from __future__ import annotations

from typing import Any

from astrovault.cli_features import feature_group
from astrovault.cli_lamps import lamp_group
from astrovault.cli_wavesol import wavesol_group


def register_spectroscopy(subparsers: Any) -> None:
    """Register the three spectroscopy command groups."""
    lamp_group(subparsers)
    wavesol_group(subparsers)
    feature_group(subparsers)
