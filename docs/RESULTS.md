# Results (reproducible)

Every table below is printed by a command in this repository (named above the
table).  Two things are not command output and are labelled where they appear:
the browser numbers in section 6 (checked by hand in `docs/analyzer.html`) and
the firmware citations in `docs/FIRMWARE_EVIDENCE.md` (checked against the
vendored source by `tools/firmware_sync.py`).  No number here was measured on a U1 - the printer is the missing piece the sponsorship is
for.  What is measured here is computed from the U1 firmware's own shaper
definitions, from synthetic ringing photos with a known frequency, and from the
real firmware `InputShaper` class driven through a stub FFI.

## 1. Why a per-toolhead shaper matters (computed with Klipper's own math)

`python3 tools/residual_table.py`

Stock U1 shaper: X `mzv` 54.0 Hz, Y `mzv` 47.5 Hz, damping 0.10
(`input_shaper.py:13-24`).  Residual vibration is the worst of the two axes at
that frequency, in % of the unshaped vibration:

| Toolhead resonance | Stock shaper (worse axis) | Shaper tuned to that head | `ei` at stock freq | `2hump_ei` at stock freq |
|---|---|---|---|---|
| 44 Hz | **17.4%** | 0.0% | 3.0% | 3.3% |
| 46 Hz | **13.5%** | 0.0% | 3.4% | 3.1% |
| 48 Hz | **9.7%** | 0.0% | 3.5% | 2.6% |
| 50 Hz | **6.2%** | 0.0% | 3.0% | 1.9% |
| 52 Hz | **6.2%** | 0.0% | 3.3% | 2.1% |
| 54 Hz | **8.3%** | 0.0% | 3.5% | 2.6% |
| 56 Hz | **10.0%** | 0.0% | 3.3% | 2.8% |
| 58 Hz | **11.2%** | 0.0% | 4.9% | 2.5% |
| 60 Hz | **12.0%** | 0.0% | 8.0% | 2.4% |
| 62 Hz | **12.4%** | 0.0% | 11.4% | 2.7% |
| 64 Hz | **12.4%** | 0.0% | 15.1% | 2.8% |

## 2. How much mass has to move to change the resonance

`python3 tools/mass_sensitivity.py` - physics (`f ~ sqrt(k/m)`), not a
measurement.  If the toolhead is `s` of the moving mass (carriage + one head),
the empty-carriage swap move resonates `1/sqrt(1-s)` higher:

| Toolhead share of moving mass | Swap X freq | Swap Y freq | Shift | Stock residual X | Stock residual Y | Worse |
|---|---|---|---|---|---|---|
| 5% | 55.4 Hz | 48.7 Hz | +2.6% | 1.9% | 1.9% | **1.9%** |
| 10% | 56.9 Hz | 50.1 Hz | +5.4% | 3.8% | 3.8% | **3.8%** |
| 15% | 58.6 Hz | 51.5 Hz | +8.5% | 5.7% | 5.7% | **5.7%** |
| 20% | 60.4 Hz | 53.1 Hz | +11.8% | 7.4% | 7.4% | **7.4%** |
| 25% | 62.4 Hz | 54.9 Hz | +15.5% | 9.1% | 9.1% | **9.1%** |
| 30% | 64.5 Hz | 56.8 Hz | +19.5% | 10.5% | 10.5% | **10.5%** |
| 35% | 67.0 Hz | 58.9 Hz | +24.0% | 11.6% | 11.6% | **11.6%** |

Reading it honestly: toolhead-to-toolhead differences are small (a 5 g
difference on a ~300 g head is ~1.5% of moving mass -> `1/sqrt(1-0.015) - 1` =
+0.76% of frequency; the earlier "~0.4%" sentence was wrong arithmetic), so the
per-head store is for unit variation and wear.  The larger effect IN THIS MODEL
is the swap phase (carriage without a toolhead) - but no wall is printed while a
swap happens, the module does not try to shape that phase, and whether a swap
matters at all depends on the toolhead share (weigh the carriage and one
toolhead on the real printer).

## 3. What the module does across a print

`python3 tools/demo_trace.py` (fake printer from the test suite, example JSON):

```
stock shaper  : {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)}
stored heads  : [0, 1, 2, 3]

command    active head    live x         live y
T0         T0             ('mzv', 54.0)  ('mzv', 47.5)
T1         T1             ('mzv', 57.8)  ('mzv', 50.6)
T2         T2             ('mzv', 51.2)  ('mzv', 45.9)
T3         T3             ('ei', 59.5)   ('mzv', 49.8)
T2         T2             ('mzv', 51.2)  ('mzv', 45.9)
T1         T1             ('mzv', 57.8)  ('mzv', 50.6)
T0         T0             ('mzv', 54.0)  ('mzv', 47.5)

_save_input_shaper_params() calls: 0
_update_input_shaping() calls    : 7
applied head at the end          : 0
```

The values in `examples/shaper_per_head.example.json` are placeholders.
Re-selecting the head that is already applied is a no-op (no extra update).

## 4. The same thing through the real firmware class

`python3 -m unittest tests.test_real_class -v` (7 tests)

`tests/test_real_class.py` imports `firmware_refs/input_shaper.py` as
`u1klipper.input_shaper`, stubs `chelper` (FFI) and the stepper, and drives the
real `InputShaper`:

- `connect()` loads the stock shaper (54.0 / 47.5 Hz) from the config;
- a tool change pushes the active head's impulse response to the FFI - the test
  compares the recorded `(axis, n, A, T)` with `shaper_defs` for that head;
- `input_shaper._config` and `update_snapmaker_config_file()` are never
  touched by a tool change (0 calls);
- with the FFI rejecting a shaper (what `set_shaper_kinematics()` does on a bad
  parameter), the firmware raises and the module reverts to the stock shaper.

## 5. Ringing tower G-code

`python3 tools/ringing_tower.py --out examples/ringing_tower_4head.gcode`

```
wrote examples/ringing_tower_4head.gcode (4061 lines, 124172 bytes)
OK: fits the U1 envelope (0..270 mm, T0..T3, <=300 C nozzle, <=100 C bed)
```

What the print does: homes, heats the bed, `SET_VELOCITY_LIMIT ACCEL=8000
ACCEL_TO_DECEL=8000 SQUARE_CORNER_VELOCITY=1` (a sharp corner is the impulse the
ripple comes from), part cooling `M106 S255`, a prime line with T0 at the front
of the bed (`; prime line` ... `; end prime line`, 2.25 mm of filament), then
four 12 x 12 mm single-wall towers, one per toolhead, 40 mm tall, 120 mm/s,
Z lifted to 50 mm before each travel between towers, a retract (`G1 E-0.8`)
before each travel and an unretract at the next tower, and each head heated
(`M109 S210 Tn`) only right before its own tower and switched off (`M104 S0 Tn`)
after it - the other three nozzles are not sitting hot for minutes.  Fan off
(`M106 S0`), every heater and the bed off at the end.

`--shaper-off` adds `SET_INPUT_SHAPER SHAPER_FREQ_X=0 SHAPER_FREQ_Y=0` before the
print and a restore line after it: the stock shaper suppresses the very ripple
this print measures (the table in section 1: 8-17% residual near stock), so a
test print with shaping active under-reads the amplitude.  Note that
`SET_INPUT_SHAPER` persists into `input_shaper.json` (it writes the 0 and then
the restore values), and that per-head entries must not be active during the
test (measure first, or set `dry_run: True`).

The validator checks bed/Z bounds, T0..T3 only, nozzle <= 300 C, bed <= 100 C,
a negative temperature, no extrusion before `M109` (and a head cooled with
`M104 S0 Tn` is no longer heated), `SET_VELOCITY_LIMIT` with a positive `ACCEL=`,
`ACCEL_TO_DECEL=` and a `SQUARE_CORNER_VELOCITY=` that is not soft, a positive
feedrate on every move, at least one extruding move, a fan command and a fan-off,
heaters off at the end, and a segment-vs-tower collision test (a travel at a Z
below a tower that is already printed cannot cross its footprint).  `generate()`
rejects a non-positive speed, accel, height, layer or tower size, a negative
temperature and a non-positive restore frequency, and the CLI exits with
`error: ...` instead of writing a file that cannot print.

Two things the measurement depends on that are not in the file: the ROI must
cover the straight middle of a wall (at 120 mm/s and 8000 mm/s^2 the head needs
v^2/2a = 0.9 mm to reach full speed after the corner - 7% of a 12 mm wall), and
the photo must be straight on, ripple left-to-right (the analyzer reads the
image x axis; see README step 4).

### What the file will actually do

`python3 tools/gcode_stats.py examples/ringing_tower_4head.gcode`:

```
moves: 4023 (3200 extruding), extrusions outside the tower footprint: 0
| head | filament mm | grams | Z range | layers |
| T0 | 359.21 | 1.071 | 0.2..40.0 | 200 |
| T1 | 359.21 | 1.071 | 0.2..40.0 | 200 |
| T2 | 359.21 | 1.071 | 0.2..40.0 | 200 |
| T3 | 359.21 | 1.071 | 0.2..40.0 | 200 |
total: 4.284 g, motion time ~372.7 s (6.21 min, acceleration ignored)  |  prime line: 2.25 mm (0.007 g, not a tower wall)
```

The simulator reads both extrusion modes: absolute (`M82`, Klipper's default
when a file has neither M82 nor M83) and relative (`M83`, what the tower file
emits), where each head's extrusion is the delta of its own E position.  The
prime-line section is reported separately (it is not a tower wall), pure
retract/unretract moves (E only, no XY) are not counted as extruding moves, and
G90/G91/G92 are honoured the way Klipper does it: G90/G91 also switch the
extrusion mode, `G92 E<n>` moves the E position, and a relative move advances
it.  Arcs (G2/G3) are skipped, not simulated.

## 6. Photo analyzer accuracy (synthetic ringing photos)

`python3 tools/analyzer_accuracy.py` - ripple of known frequency drawn at
0.05 mm/px, 120 mm/s, gaussian noise sigma = 6 (0-255), lighting gradient:

| true Hz | recovered Hz | error | ripple px | confidence |
|---|---|---|---|---|
| 44 | 44.01 | +0.02% | 54.53 | 0.88 |
| 47.5 | 47.52 | +0.04% | 50.51 | 0.88 |
| 51 | 51.09 | +0.18% | 46.98 | 0.89 |
| 54 | 54.09 | +0.17% | 44.37 | 0.90 |
| 58 | 58.17 | +0.29% | 41.26 | 0.91 |
| 61 | 61.16 | +0.26% | 39.24 | 0.91 |
| 64 | 64.16 | +0.25% | 37.41 | 0.91 |

worst absolute error **0.29%** across 44-64 Hz.  The detrend is two passes: a
linearly detrended first pass estimates the period, then the moving-average
window is ~1.5 ripple periods instead of n/6 pixels, so the window follows the
ripple rather than the ROI width.  (The first version, window n/8, had a +0.6%
bias; n/6 brought it to 0.34%; the period-tied window brings it to 0.29%.)

What the analyzer refuses to answer - a reading is `unreliable` (exit code 2, no
shaper recommendation) when the autocorrelation peak is below 0.20, when the ROI
holds fewer than 3 ripple cycles, or when the frequency falls outside the
plausible 5-400 Hz range.  On `docs/synth_54hz.png` (44 px ripple):

| ROI width | result |
|---|---|
| 400 px (9 cycles) | 54.09 Hz, 0.90, reliable |
| 200 px (4.5 cycles) | 54.20 Hz, 0.79, reliable |
| 160 px (3.6 cycles) | 54.53 Hz, 0.74, reliable |
| 132 px (3.0 cycles) | 54.26 Hz, 0.67, unreliable - "only 2 ripple cycles in the ROI (need at least 3) - widen the strip" |
| 120 px (2.7 cycles) | 767.1 Hz, 0.39, unreliable - "767.1 Hz is outside the plausible 5..400 Hz range" |

Before that guard the 120 px strip reported 1200 Hz with confidence 0.93 and
recommended `SHAPER_FREQ=1200`: on a ROI shorter than 3 periods the 44 px peak
is outside the search window and the picker locked onto lag 2.  `recommend()`
now also returns nothing outside 5-400 Hz.

The same command prints what a real photo does to the number:

```
stress on 54.0 Hz (seed 5):
  5 px horizontal blur                        -> 54.09 Hz (+0.17%)
  0.8x squeeze, scale left at 0.050 mm/px    -> 67.62 Hz (+25.22%)
  0.8x squeeze, scale corrected to 0.0625    -> 54.09 Hz (+0.17%)
```

The scale (`--mm-per-px`) is the dominant error source on a real photo: a 2%
scale error is a 2% frequency error, and a 0.8x perspective squeeze with the
wrong scale reads 67.62 Hz for a 54 Hz ripple - put a ruler in the frame.  A
5 px horizontal blur moves the estimate by 0.17%.  A reading within 2% of the
stock shaper gets a note in `recommend` saying the stock setting already
covers that head.

**What the synthetic does and does not prove.**  `make_synthetic_ringing.py`
draws a sinusoid at the `v/lambda` relation the analyzer inverts, plus noise,
a lighting gradient, and (with `decay_px`, used by the test
`test_corner_excited_decaying_wall_is_measured`) an exponentially decaying
envelope like a corner-excited wall.  It has no perspective, no JPEG artefacts,
no layer lines and no speed ramp.  **0.29% is pipeline self-consistency, not
evidence for a real photo of a U1 wall** - the real number is the first thing
the sponsorship buys.

The browser page (`docs/analyzer.html`, canvas + vanilla JS, no upload) runs the
same math and shows the same numbers on `docs/synth_54hz.png`: 54.1 Hz (54.09
before rounding), 44.37 px, 0.90.  That comparison was made by hand in a
browser; no command in this repository drives the page.

## 7. Test suite

`python3 -m unittest discover -s tests` -> **134 tests, OK**

| Class | Tests | What |
|---|---|---|
| `HeadShaperTests` | 48 | module vs a fake printer that mirrors the firmware API (corrupt-file safety, bool/null freq, unknown keys and skipped heads kept on save, RELOAD picks up a shaper calibration, cleared `shaper.saved`, get_shaper failure rollback, unknown extruder name / index, --shaper flags) |
| `FirmwareContractTests` | 5 | vendored `u1-klipper` source: single global shaper (AST: two axis shapers, no extruder), persisting `SET_INPUT_SHAPER`, attributes, event |
| `ApiSignatureTests` | 4 | the Klipper API signatures the module calls (`register_command(desc=)`, `lookup_object(default)`, `get/int/float/boolean`, `klippy:ready`, `extruder:activate_extruder`) against `firmware_refs/api_contract.txt` |
| `RealClassTests` | 8 | the real `InputShaper` class with a stub FFI and fake stepper (incl. a non-default damping ratio reaching the FFI) |
| `RingingTowerTests` | 26 | generator, envelope, accel, feedrate, Z-lift, collision, prime line, retract, fan (incl. bare `M106` / `M107`), corner velocity, `--shaper-off` |
| `AnalyzerTests` | 23 | round trip, noise-only, scale, blur, stock-frequency note, narrow-ROI guard, decaying envelope, accuracy sweep under 0.5%, corrupt PNG, PNM CRLF/padded, PNG filters 1-4, clamped-ROI scale, clean CLI errors |
| `ResidualTests` | 4 | residual math (worse axis as the README table), empty --freqs |
| `MassSensitivityTests` | 3 | mass -> frequency table |
| `GcodeStatsTests` | 8 | filament/grams/layers/outside footprint, M82 default, M83, G90/G91/G92 (incl. `G92 E` and G91 switching E to relative), crossing segment, prime line |
| `FirmwareSyncTests` | 4 | vendored manifest + cited lines, `--dir` tree match/mismatch, missing dir = 2, a changed manifest fails |
| `EndToEndTests` | 1 | `tools/e2e_local.py`: tower -> photos -> analyzer -> SET_HEAD_SHAPER -> real InputShaper class |

## 8. Local end-to-end run

`python3 tools/e2e_local.py` (no printer, no Klipper install):

```
tower: 0 problem(s), 4.284 g, 0 extrusions outside footprint
photos -> analyzer (truth x {0: 54.0, 1: 58.0, 2: 51.0, 3: 59.5})
                    (truth y {0: 47.5, 1: 51.0, 2: 45.0, 3: 52.0})
measured: {0: (54.08, 47.5), 1: (58.17, 51.11), 2: (51.1, 45.09), 3: (59.51, 52.17)}
stored per head: {0: (54.1, 47.5), 1: (58.2, 51.1), 2: (51.1, 45.1), 3: (59.5, 52.2)}
change live x           live y          
T0     ('mzv', 54.1)    ('mzv', 47.5)   
T1     ('mzv', 58.2)    ('mzv', 51.1)   
T2     ('mzv', 51.1)    ('mzv', 45.1)   
T3     ('mzv', 59.5)    ('mzv', 52.2)   
T2     ('mzv', 51.1)    ('mzv', 45.1)   
T0     ('mzv', 54.1)    ('mzv', 47.5)   
writes to the global input_shaper.json: 0
FFI impulse updates: 14
```
