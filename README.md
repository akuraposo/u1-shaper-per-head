# U1 ShaperPerHead

![U1 ShaperPerHead cover](docs/cover.png)

**Per-toolhead input shaping for the Snapmaker U1.** Measure each of the four
toolheads, give each one its own input shaper, and switch the shaper
automatically on every tool change.

- **Module:** `u1_head_shaper.py` - a Klipper extra for `Snapmaker/u1-klipper`
- **Measurement without an accelerometer:** `tools/ringing_tower.py` (4-tower test print) + `tools/ringing_analyzer.py` (photo -> Hz)
- **Numbers:** `tools/residual_table.py` (what the stock shaper leaves on a detuned head)
- **Tests:** 37, stdlib only, no printer needed: `python3 -m unittest discover -s tests`

---

## The problem, in the U1's own firmware

The stock U1 firmware keeps **one** input shaper for **all four** toolheads.
`klippy/extras/input_shaper.py` (vendored in `firmware_refs/`, see
[`docs/FIRMWARE_EVIDENCE.md`](docs/FIRMWARE_EVIDENCE.md)):

```
12   SHAPER_CONFIG_FILE  = "input_shaper.json"
13   DEFAULT_SHAPER_CONFIG = {
15       'axis_x': {'type': 'mzv', 'freq': 54,   'damping_ratio': 0.1},
20       'axis_y': {'type': 'mzv', 'freq': 47.5, 'damping_ratio': 0.1},
23   }
```

`input_shaper.json` has one `axis_x` and one `axis_y` entry - no toolhead index.
`klippy/kinematics/extruder.py` has no `SHAPER` reference at all. Each of the
four toolheads is its own assembly (nozzle, heater, thermistor, fan, screws,
tolerances), so its resonance is its own, and the printer applies the same pair
of frequencies to all of them.

You cannot fix this from a `T0`..`T3` macro with `SET_INPUT_SHAPER` either:
that command ends with `_save_input_shaper_params()`
(`input_shaper.py:223`) and rewrites the global `input_shaper.json` on every
call, so a macro would overwrite the printer's stock calibration on every tool
change. It needs a Klipper extra that updates the shaper objects directly.

## What this repository does

| File | What it is |
|---|---|
| `u1_head_shaper.py` | Klipper extra. Hooks `extruder:activate_extruder` (`extruder.py:1317`, `:1817`), reads the active head from `extruder_index` (`extruder.py:449`), applies that head's shaper from `shaper_per_head.json`, restores the stock shaper for heads without an entry. Never calls `_save_input_shaper_params()`. |
| `tools/residual_table.py` | Residual vibration of the stock shaper vs a tuned one, computed with Klipper's `shaper_defs.py` and `_estimate_shaper` formula. |
| `tools/ringing_tower.py` | Generates a 4-tower ringing test G-code (one tower per toolhead) and validates it against the U1 envelope (270 mm bed, T0..T3, 300 C / 100 C, no cold extrusion, heaters off). |
| `tools/ringing_analyzer.py` | Photo of a tower wall -> ringing frequency in Hz (stdlib PNG/PGM/PPM reader, autocorrelation, parabolic peak refinement, `--json`). |
| `tools/make_synthetic_ringing.py`, `tools/analyzer_accuracy.py` | Synthetic ringing photos with a known frequency and the accuracy sweep. |
| `tools/demo_trace.py` | What the module does across a T0..T3 print, on the test suite's fake printer. |
| `firmware_refs/` | Vendored `u1-klipper` files the contract tests check (`input_shaper.py`, `shaper_defs.py`, `extruder_excerpt.txt`). |

## Results (all reproducible offline)

**Why it matters** - `python3 tools/residual_table.py` (stock shaper = X mzv
54.0 Hz, Y mzv 47.5 Hz; residual = worse axis, % of unshaped vibration):

| Toolhead resonance | Stock shaper | Shaper tuned to that head |
|---|---|---|
| 44 Hz | **17.4%** | 0.0% |
| 46 Hz | **13.5%** | 0.0% |
| 48 Hz | 9.7% | 0.0% |
| 50 Hz | 6.2% | 0.0% |
| 54 Hz | 8.3% | 0.0% |
| 58 Hz | 11.2% | 0.0% |
| 60 Hz | 12.0% | 0.0% |
| 64 Hz | 12.4% | 0.0% |

**Module trace** - `python3 tools/demo_trace.py`:

```
command    active head    live x         live y
T0         T0             ('mzv', 54.0)  ('mzv', 47.5)
T1         T1             ('mzv', 57.8)  ('mzv', 50.6)
T2         T2             ('mzv', 51.2)  ('mzv', 45.9)
T3         T3             ('ei', 59.5)   ('mzv', 49.8)
...
_save_input_shaper_params() calls: 0
```

**Analyzer accuracy** - `python3 tools/analyzer_accuracy.py`: worst error
**0.71%** across 44-64 Hz on synthetic ringing photos (sigma 6 noise, lighting
gradient). Full tables: [`docs/RESULTS.md`](docs/RESULTS.md).

**Tests** - `python3 -m unittest discover -s tests`: 37 tests, OK. 17 module
tests against a fake printer that mirrors the firmware API, 5 contract tests
against the vendored `u1-klipper` source, 15 tool tests.

## Install (needs SSH on the printer)

The U1 exposes Klipper over SSH only with a community/extension firmware (for
example paxx12's *Snapmaker U1 Extended Firmware*). Read Snapmaker's
[third-party firmware notice](https://forum.snapmaker.com/t/third-party-firmware-risk-and-important-notice/40526):
third-party firmware can void the warranty.

1. Copy `u1_head_shaper.py` into `klippy/extras/` on the printer.
2. Add to `printer.cfg` (see `printer_cfg_snippet.cfg`):

   ```ini
   [u1_head_shaper]
   json_path: ~/printer_data/config/shaper_per_head.json
   fallback: global
   ```
3. Restart Klipper. With no JSON file the module does nothing: the stock
   shaper stays in charge.
4. Measure, then store per-head values (below).

## Measure your four toolheads

**With an accelerometer** (ADXL345/MPU9250 wired to the printer): run
`SHAPER_CALIBRATE` once per toolhead (load T0, calibrate, note `shaper_type_x`,
`shaper_freq_x`, `shaper_type_y`, `shaper_freq_y`; repeat for T1..T3) and store
the four results with `SET_HEAD_SHAPER`.

**Without an accelerometer** (the common case):

1. `python3 tools/ringing_tower.py --out ringing_tower_4head.gcode`
2. Print it on the U1 (four 12 mm towers, one per toolhead, 120 mm/s).
3. Photograph each tower wall next to a ruler. Measure the wall width in the
   photo, or pass the real width with `--roi-mm`.
4. `python3 tools/ringing_analyzer.py wall_T0.jpg --speed 120 --mm-per-px 0.05 --roi x0,y0,x1,y1 --label T0`
   (repeat for T1..T3; `--json` for scripts)
5. Store what it reports:

   ```
   SET_HEAD_SHAPER HEAD=0 SHAPER_TYPE=mzv SHAPER_FREQ=54.3
   SET_HEAD_SHAPER HEAD=1 SHAPER_FREQ_X=57.8 SHAPER_FREQ_Y=50.6
   SET_HEAD_SHAPER HEAD=2 SHAPER_FREQ_X=51.2 SHAPER_FREQ_Y=45.9
   SET_HEAD_SHAPER HEAD=3 SHAPER_TYPE=ei SHAPER_FREQ=59.5
   ```
6. `GET_HEAD_SHAPER` shows the active head, the live shaper and the stored
   table. `RELOAD_HEAD_SHAPER` re-reads the file after a manual edit.

The example JSON in `examples/` holds **placeholder** values. The whole point
is to measure your own heads: the tool's answer may well be "all four are
within 1-2% of the stock shaper - keep it".

## When this buys nothing (boundary conditions)

- **Heads that resonate the same.** If the four measured frequencies sit within
  ~1-2% of the stock shaper, the residual is already below ~1-2% and per-head
  switching is noise. Leave the stock shaper; `fallback: global` does that by
  itself for any head without an entry.
- **Photo scale error.** Frequency = speed / wavelength; a 2% error in
  `--mm-per-px` is a 2% frequency error. Put a ruler in the frame or use
  `--roi-mm`.
- **Smoothing cost.** A shaper tuned higher in frequency smooths less; `ei` and
  `2hump_ei` at the stock frequency are the conservative alternatives
  (`docs/RESULTS.md` table).
- **Firmware updates.** The module relies on three firmware facts (the single
  global `input_shaper.json`, the persisting `cmd_SET_INPUT_SHAPER`, the
  `extruder:activate_extruder` event). `tests/test_head_shaper.py::FirmwareContractTests`
  fails loudly if a firmware change breaks any of them.

## What is validated, and what is not

Validated here, offline:

- module behaviour against a fake printer that mirrors the firmware API (apply,
  fallback, revert on failure, boot with a head already active, commands,
  malformed files, dry run, persistence never called);
- the assumptions against the vendored `u1-klipper` source (contract tests);
- the residual-vibration numbers with Klipper's own `shaper_defs.py` and
  `_estimate_shaper`;
- the tower G-code against the U1 envelope;
- the analyzer on synthetic photos with a known frequency (worst error 0.71%).

**Not validated on a real U1** - we do not own one. That is the sponsorship
ask: measure the four heads on real hardware, publish the first per-toolhead
shaper table for the U1, and confirm on real prints (ringing tower photos
before/after) that switching the shaper per head reduces the ripple.

## License

GPL-3.0-or-later. `firmware_refs/input_shaper.py`, `firmware_refs/shaper_defs.py`
and `firmware_refs/extruder_excerpt.txt` are from
[`Snapmaker/u1-klipper`](https://github.com/Snapmaker/u1-klipper) (GPL-3.0) and
are included as reference material for the contract tests.
