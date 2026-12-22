# Results (reproducible)

Everything on this page is printed by a command in this repository.  No number
here was measured on a U1 - the printer is the missing piece the sponsorship is
for.  What is measured here is computed from the U1 firmware's own shaper
definitions and from synthetic ringing photos with a known frequency.

## 1. Why a per-toolhead shaper matters (computed with Klipper's own math)

`python3 tools/residual_table.py`

Stock U1 shaper: X `mzv` 54.0 Hz, Y `mzv` 47.5 Hz, damping 0.10
(`input_shaper.py:13-23`).  Residual vibration is the worst of the two axes at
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

Reading it:

- a head that resonates 8 Hz away from the stock X frequency (46 Hz) keeps
  **13.5%** of its vibration;
- a head at 54 Hz still shows **8.3%** on the Y axis, because Y is tuned to
  47.5 Hz;
- re-tuning the shaper to the head removes it (0.0%);
- `ei` / `2hump_ei` at the stock frequency are a middle ground (more smoothing
  cost) - useful if a head cannot be measured precisely.

## 2. What the module does across a print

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
_update_input_shaping() calls    : 8
applied head at the end          : 0
```

The values in `examples/shaper_per_head.example.json` are placeholders.

## 3. Ringing tower G-code

`python3 tools/ringing_tower.py --out examples/ringing_tower_4head.gcode`

```
wrote examples/ringing_tower_4head.gcode (4041 lines, 123744 bytes)
OK: fits the U1 envelope (0..270 mm, T0..T3, <=300 C nozzle, <=100 C bed)
```

Four 12 x 12 mm single-wall towers, one per toolhead, 40 mm tall, printed at
120 mm/s.  The validator checks bed bounds, Z bounds, T0..T3 only, nozzle
<= 300 C, bed <= 100 C, no extrusion before `M109`, and heaters off at the end.

## 4. Photo analyzer accuracy (synthetic ringing photos)

`python3 tools/analyzer_accuracy.py` - ripple of known frequency drawn at
0.05 mm/px, 120 mm/s, gaussian noise sigma = 6 (0-255), lighting gradient:

| true Hz | recovered Hz | error | ripple px | confidence |
|---|---|---|---|---|
| 44 | 44.27 | +0.61% | 54.21 | 0.88 |
| 47.5 | 47.82 | +0.67% | 50.19 | 0.88 |
| 51 | 51.36 | +0.71% | 46.73 | 0.89 |
| 54 | 54.33 | +0.61% | 44.18 | 0.90 |
| 58 | 58.31 | +0.53% | 41.16 | 0.91 |
| 61 | 61.26 | +0.43% | 39.17 | 0.91 |
| 64 | 64.24 | +0.37% | 37.36 | 0.91 |

worst absolute error **0.71%** across 44-64 Hz.  The bias is positive because
the parabolic peak refinement on a noise-free autocorrelation has a small
constant offset; it is well below the ~1% that matters for a shaper choice.
The scale (`--mm-per-px`) is the dominant error source on a real photo: a 2%
scale error is a 2% frequency error, so put a ruler in the frame.

## 5. Test suite

`python3 -m unittest discover -s tests` -> **37 tests, OK**

- 17 tests of the Klipper module against a fake printer that mirrors the API
  the firmware exposes (apply on tool change, fallback, persistence never
  called, revert on failure, boot with a head already active, commands, bad
  files, dry run).
- 5 contract tests against the vendored `u1-klipper` source (the global single
  shaper, the persisting `SET_INPUT_SHAPER`, the attributes the module sets,
  the `extruder:activate_extruder` event, and an AST check that the module
  never calls `_save_input_shaper_params`).
- 15 tests of the tools (residual math, tower generator + validator, analyzer
  round trip on synthetic photos).
