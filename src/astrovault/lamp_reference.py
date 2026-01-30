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

Catalogue provenance
--------------------
The lines below are the strong, isolated transitions an
operator reaches for first when checking a solution by eye:
the neon forest in the red, the argon lines that anchor the
blue, mercury and cadmium where a HgCd lamp is fitted.  They
are standard air wavelengths rounded to the milli-angstrom,
with relative intensities normalised per lamp type to the
strongest listed line.  Intensities are planning-grade: real
output depends on lamp age, current, and the spectrograph's
own throughput curve, none of which a table can know.

Thorium is represented by its argon fill gas.  A thorium
hollow-cathode lamp emits thousands of weak lines, and a
short declared list pretending to cover the blue forest
would be worse than none, because a fit would trust it.
Sites that work the thorium forest add their atlas lines as
custom rows, where the provenance says who measured them.

The astrophysical list is the identification counterpart:
transitions a spectroscopist names without looking them up.
Rest wavelengths are air values, matching the lamp catalogue
convention, so a delta computed between the two lists is
comparable without a vacuum correction sneaking in.

Using the catalogue responsibly
-------------------------------
Seed the lamp types the site actually owns.  A database
carrying all six types when the site runs thorium and neon
invites identification candidates from lamps that were never
struck, and a coincidental match against an absent lamp's
line is worse than no match, because it looks like evidence.
The seed command takes a type filter for exactly this
reason, and the audit record shows which types were loaded.

Intensities should be read as "strong, medium, weak" with
numbers attached.  Lamp ageing changes relative output --
the blue lines fade first in a thorium lamp -- so a line
listed at half the strongest may be a quarter of it after a
year of service.  Fits do not weight by intensity, so ageing
cannot bias a solution; it can only make a listed line hard
to find, which the operator sees immediately in the frame.

Air wavelengths are the convention throughout, matching
most optical atlases.  A site working in vacuum wavelengths
-- ultraviolet or high-resolution echelle work -- must not
mix the two: the offset at H-alpha is about 1.8 angstrom,
larger than most drift tolerances, and a solution fitted
against air lines applied to vacuum-measured features will
look like a systematic redshift.  Custom lines are the
place for a vacuum catalogue, labelled as such in species
text or notes so the convention travels with the data.

The astrophysical list stops at the lines a general
spectroscopist meets monthly.  Exotic transitions belong in
custom rows with the operator's source noted, where their
provenance is explicit, rather than in a declared list
whose authority would be borrowed by every site that seeds
it.  A short list that is right beats a long list that is
mostly right.

Extending the declared list
---------------------------
New declared lines arrive by editing this module in a
release, never by writing reference rows directly.  The
edit is reviewed like code, the changelog names the
addition, and sites pick the lines up by reseeding, with
the inserted count proving what changed.  A line removed
from the declared list is not removed from databases that
seeded it; it becomes a row whose provenance is an older
release, still immutable, still citable.  That asymmetry is
intentional: catalogues grow by declaration and shrink
only by operator decision.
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
    ("Ar", 4_158_590, 1500, "Ar I"),
    ("Ar", 4_164_180, 1300, "Ar I"),
    ("Ar", 4_181_883, 1700, "Ar I"),
    ("Ar", 4_191_029, 1200, "Ar I"),
    ("Ar", 4_198_315, 1400, "Ar I"),
    ("Ar", 4_200_674, 2600, "Ar I"),
    ("Ar", 4_251_187, 1100, "Ar I"),
    ("Ar", 4_259_364, 1000, "Ar I"),
    ("Ar", 4_266_293, 1800, "Ar I"),
    ("Ar", 4_272_169, 1300, "Ar I"),
    ("Ar", 4_300_100, 1600, "Ar I"),
    ("Ar", 4_333_562, 1200, "Ar I"),
    ("Ar", 4_335_340, 1100, "Ar I"),
    ("Ar", 4_345_168, 1000, "Ar I"),
    ("Ar", 4_510_733, 900, "Ar I"),
    ("Ar", 4_545_052, 800, "Ar I"),
    ("Ar", 4_579_352, 900, "Ar I"),
    ("Ar", 4_596_100, 700, "Ar I"),
    ("Ar", 4_628_442, 800, "Ar I"),
    ("Ar", 4_702_317, 1000, "Ar I"),
    ("Ar", 4_726_868, 900, "Ar I"),
    ("Ar", 4_764_864, 1100, "Ar I"),
    ("Ar", 4_806_020, 800, "Ar I"),
    ("Ar", 4_847_813, 700, "Ar I"),
    ("Ar", 4_879_863, 600, "Ar I"),
    ("Ar", 4_889_041, 700, "Ar I"),
    ("Ar", 4_965_080, 600, "Ar I"),
    ("Ar", 5_141_782, 700, "Ar I"),
    ("Ar", 5_162_284, 600, "Ar I"),
    ("Ar", 5_187_746, 800, "Ar I"),
    ("Ar", 5_221_271, 700, "Ar I"),
    ("Ar", 5_495_872, 600, "Ar I"),
    ("Ar", 5_558_701, 700, "Ar I"),
    ("Ar", 5_572_541, 600, "Ar I"),
    ("Ar", 5_606_732, 800, "Ar I"),
    ("Ar", 5_650_704, 700, "Ar I"),
    ("Ar", 5_739_522, 900, "Ar I"),
    ("Ar", 5_912_085, 1000, "Ar I"),
    ("Ar", 6_032_127, 900, "Ar I"),
    ("Ar", 6_059_373, 800, "Ar I"),
    ("Ar", 6_172_281, 1100, "Ar I"),
    ("Ar", 6_213_716, 1000, "Ar I"),
    ("Ar", 6_263_298, 900, "Ar I"),
    ("Ar", 6_291_496, 800, "Ar I"),
    ("Ar", 6_339_834, 1000, "Ar I"),
    ("Ar", 6_373_592, 900, "Ar I"),
    ("Ar", 6_384_724, 800, "Ar I"),
    ("Ar", 6_416_306, 1200, "Ar I"),
    ("Ar", 6_498_946, 1100, "Ar I"),
    ("Ar", 6_538_111, 1000, "Ar I"),
    ("Ar", 6_677_280, 1300, "Ar I"),
    ("Ar", 6_752_834, 1200, "Ar I"),
    ("Ar", 6_871_289, 1400, "Ar I"),
    ("Ar", 6_937_665, 1600, "Ar I"),
    ("Ar", 7_030_263, 1500, "Ar I"),
    ("Ar", 7_272_937, 2100, "Ar I"),
    ("Ar", 7_353_290, 1900, "Ar I"),
    ("Ar", 7_383_980, 2000, "Ar I"),
    ("Ar", 7_503_868, 2300, "Ar I"),
    ("Ar", 7_536_020, 1700, "Ar I"),
    ("Ar", 7_596_867, 1600, "Ar I"),
    ("Ar", 7_723_761, 2600, "Ar I"),
    ("Ar", 7_771_936, 1500, "Ar I"),
    ("Ar", 7_800_247, 1400, "Ar I"),
    ("Ar", 7_821_442, 1300, "Ar I"),
    ("Ar", 7_891_075, 1200, "Ar I"),
    ("Ar", 8_006_156, 1700, "Ar I"),
    ("Ar", 8_053_309, 1500, "Ar I"),
    ("Ar", 8_103_693, 3000, "Ar I"),
    ("Ar", 8_115_311, 2800, "Ar I"),
    ("Ar", 8_408_210, 2400, "Ar I"),
    ("Ar", 8_667_944, 2100, "Ar I"),
    ("Ar", 9_122_967, 2900, "Ar I"),
    ("Ar", 9_224_496, 1800, "Ar I"),
    ("Ar", 9_354_218, 1600, "Ar I"),
    ("Ar", 9_657_786, 1400, "Ar I"),
    ("Ne", 5_346_500, 900, "Ne I"),
    ("Ne", 5_763_000, 800, "Ne I"),
    ("Ne", 6_029_997, 1500, "Ne I"),
    ("Ne", 7_544_044, 1800, "Ne I"),
    ("Ne", 7_943_178, 1600, "Ne I"),
    ("Ne", 8_647_040, 1300, "Ne I"),
    ("Ne", 8_654_381, 1200, "Ne I"),
    ("Ne", 8_681_921, 1100, "Ne I"),
    ("Ne", 8_703_246, 1400, "Ne I"),
    ("Ne", 8_713_884, 1000, "Ne I"),
    ("Ne", 8_783_756, 1200, "Ne I"),
    ("Ne", 8_853_871, 1100, "Ne I"),
    ("Ne", 8_919_500, 1000, "Ne I"),
    ("Ne", 9_300_898, 900, "Ne I"),
    ("Ne", 9_379_717, 800, "Ne I"),
    ("Ne", 9_425_379, 900, "Ne I"),
    ("Ne", 9_472_432, 800, "Ne I"),
    ("Ne", 9_534_163, 700, "Ne I"),
    ("Ne", 9_665_424, 800, "Ne I"),
    ("Ne", 9_724_503, 700, "Ne I"),
    ("Xe", 4_496_110, 1500, "Xe I"),
    ("Xe", 4_504_900, 1300, "Xe I"),
    ("Xe", 4_521_600, 1200, "Xe I"),
    ("Xe", 4_628_410, 1400, "Xe I"),
    ("Xe", 4_697_020, 1600, "Xe I"),
    ("Xe", 4_718_100, 1100, "Xe I"),
    ("Xe", 4_764_360, 1000, "Xe I"),
    ("Xe", 4_929_270, 1200, "Xe I"),
    ("Xe", 5_115_850, 1000, "Xe I"),
    ("Xe", 5_338_770, 900, "Xe I"),
    ("Xe", 5_653_900, 800, "Xe I"),
    ("Xe", 6_032_030, 700, "Xe I"),
    ("Xe", 6_178_090, 600, "Xe I"),
    ("Xe", 6_432_680, 600, "Xe I"),
    ("Xe", 7_111_960, 900, "Xe I"),
    ("He", 3_705_001, 900, "He I"),
    ("He", 3_819_606, 800, "He I"),
    ("He", 3_587_270, 700, "He I"),
    ("He", 3_613_641, 600, "He I"),
    ("He", 4_437_550, 500, "He I"),
    ("He", 3_447_587, 600, "He I"),
    ("He", 3_354_550, 500, "He I"),
    ("He", 3_187_741, 400, "He I"),
    ("He", 2_945_110, 400, "He I"),
    ("He", 10_830_340, 500, "He I"),
    ("HgCd", 3_650_158, 2400, "Hg I"),
    ("HgCd", 3_663_275, 2100, "Hg I"),
    ("HgCd", 3_261_057, 900, "Cd I"),
    ("HgCd", 3_403_650, 700, "Cd I"),
    ("HgCd", 3_466_200, 600, "Cd I"),
    ("HgCd", 3_610_500, 500, "Cd I"),
    ("HgCd", 7_081_900, 400, "Hg I"),
    ("HgCd", 7_346_000, 300, "Hg I"),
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
    ("Ca II", 8_662_140, 4500, "absorption"),
    ("Ly-alpha", 1_215_670, 9000, "emission"),
    ("C IV", 1_548_195, 7000, "emission"),
    ("C IV", 1_550_770, 3500, "emission"),
    ("C III]", 1_908_734, 6000, "emission"),
    ("Mg II", 2_796_352, 8000, "emission"),
    ("Mg II", 2_803_531, 4000, "emission"),
    ("[O II]", 3_726_032, 6000, "emission"),
    ("[O II]", 3_728_815, 4500, "emission"),
    ("[Ne III]", 3_868_750, 5000, "emission"),
    ("H-epsilon", 3_970_074, 2500, "absorption"),
    ("H-zeta", 3_889_049, 2000, "absorption"),
    ("[S II]", 4_068_600, 3000, "emission"),
    ("[S II]", 4_076_350, 2500, "emission"),
    ("[O III]", 4_363_210, 3500, "emission"),
    ("He II", 4_685_704, 4000, "emission"),
    ("[Ar IV]", 4_711_260, 2500, "emission"),
    ("[Ar IV]", 4_741_180, 2000, "emission"),
    ("[N I]", 5_197_902, 2500, "emission"),
    ("[N I]", 5_200_257, 1800, "emission"),
    ("[Cl III]", 5_517_700, 1500, "emission"),
    ("[Cl III]", 5_537_900, 1200, "emission"),
    ("[S III]", 6_312_060, 3000, "emission"),
    ("[O I]", 6_363_780, 1500, "emission"),
    ("[Ar III]", 7_751_100, 2000, "emission"),
    ("[S III]", 9_068_600, 3500, "emission"),
    ("[S III]", 9_531_100, 5000, "emission"),
)
