"""Declared reference line catalogue: standard air wavelengths.

These are the strong, commonly used arc lines an operator
identifies first, stated as standard air wavelengths in exact
milli-angstrom with approximate relative intensities (per-myriad
of the strongest line of that lamp type). Intensities vary with
lamp current, age, and spectrograph throughput, so they rank
candidates; they are not photometry. Wavelengths are rounded to
the milli-angstrom the storage carries and are planning-grade:
verify against the lamp manufacturer's atlas (or NIST) before
publishing a wavelength solution that cites them. For ThAr the
catalogue lists the strong argon-component lines that dominate
the red; the dense thorium forest in the blue is deliberately
not catalogued here, because a partial thorium list presented
as complete would mislead identifications — operators add the
thorium lines their atlas gives as custom lines.

``ASTRO_REFERENCE_LINES`` is the matching rest-frame list for
feature identification: the nebular and stellar lines a
reduction meets nightly, with the kind (emission/absorption)
they usually present as. It is declared data, not database
rows, because rest wavelengths do not belong to a lamp.
"""

from __future__ import annotations

# (lamp_type, wavelength_milli_angstrom, relative_intensity, species)
REFERENCE_LINES: tuple[tuple[str, int, int, str], ...] = (
    ("ThAr", 6_965_431, 4200, "Ar I"),
    ("ThAr", 7_067_218, 2600, "Ar I"),
    ("ThAr", 7_147_042, 3100, "Ar I"),
    ("ThAr", 7_383_980, 1800, "Ar I"),
    ("ThAr", 7_514_652, 10000, "Ar I"),
    ("ThAr", 7_635_106, 8600, "Ar I"),
    ("ThAr", 7_723_761, 2400, "Ar I"),
    ("ThAr", 7_948_176, 3900, "Ar I"),
    ("ThAr", 8_006_156, 1500, "Ar I"),
    ("ThAr", 8_014_786, 4700, "Ar I"),
    ("ThAr", 8_103_693, 2800, "Ar I"),
    ("ThAr", 8_264_522, 6100, "Ar I"),
    ("ThAr", 8_408_210, 2200, "Ar I"),
    ("ThAr", 8_424_648, 5400, "Ar I"),
    ("ThAr", 8_521_442, 3300, "Ar I"),
    ("ThAr", 8_667_944, 1900, "Ar I"),
    ("ThAr", 9_122_967, 2600, "Ar I"),
    ("Ne", 5_400_562, 1200, "Ne I"),
    ("Ne", 5_852_488, 10000, "Ne I"),
    ("Ne", 5_881_895, 2100, "Ne I"),
    ("Ne", 5_944_834, 1600, "Ne I"),
    ("Ne", 5_975_534, 1400, "Ne I"),
    ("Ne", 6_074_338, 2300, "Ne I"),
    ("Ne", 6_096_163, 1800, "Ne I"),
    ("Ne", 6_143_063, 3200, "Ne I"),
    ("Ne", 6_163_594, 2700, "Ne I"),
    ("Ne", 6_217_281, 1500, "Ne I"),
    ("Ne", 6_266_495, 1900, "Ne I"),
    ("Ne", 6_304_789, 1100, "Ne I"),
    ("Ne", 6_334_428, 2400, "Ne I"),
    ("Ne", 6_382_992, 2900, "Ne I"),
    ("Ne", 6_402_246, 3600, "Ne I"),
    ("Ne", 6_506_528, 4200, "Ne I"),
    ("Ne", 6_532_882, 1700, "Ne I"),
    ("Ne", 6_598_953, 1300, "Ne I"),
    ("Ne", 6_652_093, 1600, "Ne I"),
    ("Ne", 6_717_044, 3800, "Ne I"),
    ("Ne", 6_929_468, 4500, "Ne I"),
    ("Ne", 7_032_413, 5100, "Ne I"),
    ("Ne", 7_173_938, 2800, "Ne I"),
    ("Ne", 7_245_167, 3400, "Ne I"),
    ("Ne", 7_438_899, 2200, "Ne I"),
    ("Ne", 7_488_872, 1900, "Ne I"),
    ("Ne", 7_535_774, 2600, "Ne I"),
    ("Ne", 8_082_458, 3100, "Ne I"),
    ("Ne", 8_136_406, 2400, "Ne I"),
    ("Ne", 8_300_326, 2000, "Ne I"),
    ("Ne", 8_377_608, 1700, "Ne I"),
    ("Ne", 8_418_426, 2300, "Ne I"),
    ("Ne", 8_495_359, 1800, "Ne I"),
    ("Ne", 8_634_641, 1500, "Ne I"),
    ("Ne", 8_780_622, 2100, "Ne I"),
    ("Ne", 8_865_753, 1600, "Ne I"),
    ("Ne", 9_148_674, 1900, "Ne I"),
    ("Ne", 9_201_756, 1400, "Ne I"),
    ("Ar", 6_965_431, 4600, "Ar I"),
    ("Ar", 7_067_218, 2900, "Ar I"),
    ("Ar", 7_147_042, 3400, "Ar I"),
    ("Ar", 7_514_652, 10000, "Ar I"),
    ("Ar", 7_635_106, 8900, "Ar I"),
    ("Ar", 7_948_176, 4100, "Ar I"),
    ("Ar", 8_014_786, 5000, "Ar I"),
    ("Ar", 8_264_522, 6400, "Ar I"),
    ("Ar", 8_424_648, 5700, "Ar I"),
    ("Ar", 8_521_442, 3600, "Ar I"),
    ("Xe", 4_671_230, 2800, "Xe I"),
    ("Xe", 4_734_150, 1900, "Xe I"),
    ("Xe", 4_807_020, 2400, "Xe I"),
    ("Xe", 4_843_300, 3100, "Xe I"),
    ("Xe", 4_916_510, 1700, "Xe I"),
    ("Xe", 5_028_280, 2200, "Xe I"),
    ("Xe", 5_292_220, 2600, "Xe I"),
    ("Xe", 5_419_150, 2000, "Xe I"),
    ("Xe", 8_231_630, 4300, "Xe I"),
    ("Xe", 8_280_120, 3800, "Xe I"),
    ("Xe", 8_346_820, 5200, "Xe I"),
    ("Xe", 8_409_190, 6100, "Xe I"),
    ("Xe", 8_819_410, 10000, "Xe I"),
    ("Xe", 8_952_250, 4700, "Xe I"),
    ("Xe", 9_045_450, 3900, "Xe I"),
    ("Xe", 9_162_650, 3400, "Xe I"),
    ("Xe", 9_512_270, 2800, "Xe I"),
    ("Xe", 9_799_700, 4500, "Xe I"),
    ("HgCd", 4_046_563, 7200, "Hg I"),
    ("HgCd", 4_077_835, 2600, "Hg I"),
    ("HgCd", 4_358_334, 10000, "Hg I"),
    ("HgCd", 4_678_149, 3800, "Cd I"),
    ("HgCd", 4_799_912, 2900, "Cd I"),
    ("HgCd", 5_085_822, 6100, "Cd I"),
    ("HgCd", 5_460_735, 9400, "Hg I"),
    ("HgCd", 5_769_598, 5600, "Hg I"),
    ("HgCd", 5_790_659, 6800, "Hg I"),
    ("HgCd", 6_234_374, 1800, "Hg I"),
    ("HgCd", 6_438_469, 8400, "Cd I"),
    ("HgCd", 6_907_463, 1500, "Hg I"),
    ("He", 3_888_646, 3200, "He I"),
    ("He", 3_964_727, 1800, "He I"),
    ("He", 4_026_191, 2400, "He I"),
    ("He", 4_120_809, 1100, "He I"),
    ("He", 4_143_761, 1500, "He I"),
    ("He", 4_387_928, 2900, "He I"),
    ("He", 4_471_478, 7600, "He I"),
    ("He", 4_713_145, 3400, "He I"),
    ("He", 4_921_931, 2600, "He I"),
    ("He", 5_015_678, 4200, "He I"),
    ("He", 5_047_736, 1300, "He I"),
    ("He", 5_875_621, 10000, "He I"),
    ("He", 6_678_151, 4800, "He I"),
    ("He", 7_065_191, 5600, "He I"),
    ("He", 7_281_349, 2100, "He I"),
)

# (species, rest_wavelength_milli_angstrom, relative_intensity, usual kind)
ASTRO_REFERENCE_LINES: tuple[tuple[str, int, int, str], ...] = (
    ("Ca II K", 3_933_663, 8000, "absorption"),
    ("Ca II H", 3_968_468, 7000, "absorption"),
    ("H-delta", 4_101_734, 3000, "absorption"),
    ("H-gamma", 4_340_472, 4500, "absorption"),
    ("He I", 4_471_478, 2500, "absorption"),
    ("H-beta", 4_861_333, 7000, "emission"),
    ("[O III]", 4_958_911, 6000, "emission"),
    ("[O III]", 5_006_843, 10000, "emission"),
    ("Mg I b", 5_167_321, 4000, "absorption"),
    ("Mg I b", 5_172_684, 4500, "absorption"),
    ("Mg I b", 5_183_604, 3500, "absorption"),
    ("He I", 5_875_621, 3000, "emission"),
    ("Na I D", 5_889_950, 6000, "absorption"),
    ("Na I D", 5_895_924, 5000, "absorption"),
    ("[O I]", 6_300_304, 4000, "emission"),
    ("[N II]", 6_548_050, 3500, "emission"),
    ("H-alpha", 6_562_819, 10000, "emission"),
    ("[N II]", 6_583_454, 7000, "emission"),
    ("He I", 6_678_151, 2500, "emission"),
    ("[S II]", 6_716_440, 4500, "emission"),
    ("[S II]", 6_730_816, 4000, "emission"),
    ("[Ar III]", 7_135_778, 3000, "emission"),
    ("Ca II", 8_498_020, 5000, "absorption"),
    ("Ca II", 8_542_091, 6000, "absorption"),
    ("Ca II", 8_664_520, 4500, "absorption"),
)
