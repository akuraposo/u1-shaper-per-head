# Results (reproducible)

Everything on this page is printed by a command in this repository.  No number
here was measured on a U1 - the printer is the missing piece the sponsorship is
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
difference on a ~300 g head is ~1.5% of moving mass -> ~0.4% of frequency), so
the per-head store is for unit variation and wear.  The larger effect is the
swap phase (carriage without a toolhead), and whether it matters depends on the
toolhead share - which the ship plan measures on the real printer (weigh the
carriage and one toolhead).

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
wrote examples/ringing_tower_4head.gcode (4042 lines, 123799 bytes)
OK: fits the U1 envelope (0..270 mm, T0..T3, <=300 C nozzle, <=100 C bed)
```

Four 12 x 12 mm single-wall towers, one per toolhead, 40 mm tall, 120 mm/s,
`SET_VELOCITY_LIMIT ACCEL=8000 ACCEL_TO_DECEL=8000`, Z lifted to 50 mm before
each travel between towers, and each head is heated (`M109 S210 Tn`) only right
before its own tower and switched off (`M104 S0 Tn`) after it - the other three
nozzles are not sitting hot for minutes.  The validator checks bed/Z bounds, T0..T3 only,
nozzle <= 300 C, bed <= 100 C, no extrusion before `M109`, the accel command
(and a positive `ACCEL=`), a positive feedrate on every move, at least one
extruding move, heaters off at the end, and a segment-vs-tower collision test
(a travel at a Z below a tower that is already printed cannot cross its
footprint).  `generate()` rejects a non-positive speed, accel or height and
exits with `error: ...` instead of writing a file that cannot print.

### What the file will actually do

`python3 tools/gcode_stats.py examples/ringing_tower_4head.gcode`:

```
moves: 4010 (3200 extruding), extrusions outside the tower footprint: 0
| head | filament mm | grams | Z range | layers |
| T0 | 359.21 | 1.071 | 0.2..40.0 | 200 |
| T1 | 359.21 | 1.071 | 0.2..40.0 | 200 |
| T2 | 359.21 | 1.071 | 0.2..40.0 | 200 |
| T3 | 359.21 | 1.071 | 0.2..40.0 | 200 |
total: 4.284 g, motion time ~369.6 s (6.16 min, acceleration ignored)
```

The simulator reads both extrusion modes: relative (`M83`, what the tower file
uses) and absolute (`M82`, a sliced file), where each head's extrusion is the
delta of its own E position.

## 6. Photo analyzer accuracy (synthetic ringing photos)

`python3 tools/analyzer_accuracy.py` - ripple of known frequency drawn at
0.05 mm/px, 120 mm/s, gaussian noise sigma = 6 (0-255), lighting gradient:

| true Hz | recovered Hz | error | ripple px | confidence |
|---|---|---|---|---|
| 44 | 44.15 | +0.34% | 54.35 | 0.88 |
| 47.5 | 47.64 | +0.29% | 50.38 | 0.89 |
| 51 | 51.15 | +0.29% | 46.92 | 0.89 |
| 54 | 54.09 | +0.17% | 44.37 | 0.90 |
| 58 | 58.12 | +0.21% | 41.29 | 0.90 |
| 61 | 61.06 | +0.10% | 39.30 | 0.91 |
| 64 | 64.04 | +0.06% | 37.48 | 0.91 |

worst absolute error **0.34%** across 44-64 Hz.  The first version (moving
average detrend with window n/8) had a +0.6% bias because the window was about
one ripple period wide; the current linear-detrend + n/6 moving average brings
it to 0.34%.  A photo with no clear ripple is flagged `unreliable` (exit code 2)
and gets no shaper recommendation instead of returning a number that looks like
a measurement.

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

The browser page (`docs/analyzer.html`, canvas + vanilla JS, no upload) reports
the same numbers on `docs/synth_54hz.png`: 54.1 Hz (54.09 before rounding),
44.37 px, 0.90.

## 7. Test suite

`python3 -m unittest discover -s tests` -> **85 tests, OK**

| Class | Tests | What |
|---|---|---|
| `HeadShaperTests` | 31 | module vs a fake printer that mirrors the firmware API |
| `FirmwareContractTests` | 5 | vendored `u1-klipper` source: single global shaper, persisting `SET_INPUT_SHAPER`, attributes, event, AST check |
| `ApiSignatureTests` | 4 | the Klipper API signatures the module calls (`register_command(desc=)`, `lookup_object(default)`, `get/int/float/boolean`, `klippy:ready`, `extruder:activate_extruder`) against `firmware_refs/api_contract.txt` |
| `RealClassTests` | 7 | the real `InputShaper` class with a stub FFI and fake stepper |
| `RingingTowerTests` | 15 | generator, envelope, accel, feedrate, Z-lift, collision |
| `AnalyzerTests` | 12 | round trip, noise-only unreliable, scale, blur, stock-frequency note, CLI unreliable gets no recommendation, clean CLI errors |
| `ResidualTests` | 4 | residual math, empty --freqs |
| `MassSensitivityTests` | 3 | mass -> frequency table |
| `GcodeStatsTests` | 3 | filament/grams/layers/outside-footprint simulation, M82 absolute E |
| `EndToEndTests` | 1 | `tools/e2e_local.py`: tower -> photos -> analyzer -> SET_HEAD_SHAPER -> real InputShaper class |

## 8. Local end-to-end run

`python3 tools/e2e_local.py` (no printer, no Klipper install):

```
tower: 0 problem(s), 4.284 g, 0 extrusions outside footprint
photos -> analyzer (truth x {0: 54.0, 1: 58.0, 2: 51.0, 3: 59.5})
                    (truth y {0: 47.5, 1: 51.0, 2: 45.0, 3: 52.0})
measured: {0: (54.08, 47.62), 1: (58.12, 51.16), 2: (51.16, 45.26), 3: (59.43, 52.19)}
stored per head: {0: (54.1, 47.6), 1: (58.1, 51.2), 2: (51.2, 45.3), 3: (59.4, 52.2)}
change live x           live y
T0     ('mzv', 54.1)    ('mzv', 47.6)
T1     ('mzv', 58.1)    ('mzv', 51.2)
T2     ('mzv', 51.2)    ('mzv', 45.3)
T3     ('mzv', 59.4)    ('mzv', 52.2)
T2     ('mzv', 51.2)    ('mzv', 45.3)
T0     ('mzv', 54.1)    ('mzv', 47.6)
writes to the global input_shaper.json: 0
FFI impulse updates: 14
```
