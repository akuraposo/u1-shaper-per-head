# U1 ShaperPerHead

![U1 ShaperPerHead cover](docs/cover.png)

**Per-toolhead input shaping for the Snapmaker U1.** Measure each of the four
toolheads, give each one its own input shaper, and switch the shaper
automatically on every tool change.

- **Module:** `u1_head_shaper.py` - a Klipper extra for `Snapmaker/u1-klipper`
- **Measurement without an accelerometer:** `tools/ringing_tower.py` (4-tower test print) + `tools/ringing_analyzer.py` (photo -> Hz)
- **Numbers:** `tools/residual_table.py` (what the stock shaper leaves on a detuned head), `tools/mass_sensitivity.py` (how much a mass change moves the resonance)
- **Tests:** 134, stdlib only, no printer needed: `python3 -m unittest discover -s tests`

---

## The problem, in the U1's own firmware

The stock U1 firmware keeps **one** input shaper for **all four** toolheads.
`klippy/extras/input_shaper.py` (vendored in `firmware_refs/`, see
[`docs/FIRMWARE_EVIDENCE.md`](docs/FIRMWARE_EVIDENCE.md)):

```
12   SHAPER_CONFIG_FILE = "input_shaper.json"
13   DEFAULT_SHAPER_CONFIG = {
14       'axis_x': {
15           'type': 'mzv',
16           'freq': 54,
17           'damping_ratio': 0.1
18       },
19       'axis_y': {
20           'type': 'mzv',
21           'freq': 47.5,
22           'damping_ratio': 0.1
23       }
24   }
```

`input_shaper.json` has one `axis_x` and one `axis_y` entry - no toolhead index.
`klippy/kinematics/extruder.py` has no `SHAPER` reference at all
(`grep -c SHAPER firmware_refs/extruder_excerpt.txt` = 0 - the whole 2309-line file
is vendored there, and `tools/firmware_sync.py` re-runs the grep). Each of the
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
| `tools/mass_sensitivity.py` | First-principles table: if a toolhead is s of the moving mass, the empty-carriage swap move resonates `1/sqrt(1-s)` higher - and what the stock shaper leaves of it. |
| `tools/ringing_tower.py` | Generates a 4-tower ringing test G-code (prime line, one tower per toolhead, each head heated only before its own tower, retract + safe-Z travel between towers, `SET_VELOCITY_LIMIT ACCEL=... SQUARE_CORNER_VELOCITY=1`, part cooling, heaters and fan off at the end; `--shaper-off` turns the stock shaper off for the test print and restores it) and validates it against the U1 envelope (270 mm bed, T0..T3, 300 C / 100 C, no cold extrusion, heaters off, no travel at a Z below a printed tower). |
| `tools/gcode_stats.py` | Simulates a G-code file: filament per head, layers, Z range, extrusions outside a tower footprint, motion time at the file's F values (acceleration ignored). Honours M82/M83 (absolute is the default), G90/G91 (which also switch the extrusion mode, as in Klipper) and G92; arcs are skipped. |
| `tools/firmware_sync.py` | Checks the vendored `u1-klipper` files against the printer's own tree (`--dir /home/lava/klipper`) or GitHub main (`--fetch`), and verifies the cited line numbers (the text on each line, not just the number) and the `grep -c SHAPER` claim. `firmware_refs/VENDORED.sha256` is its manifest. |
| `tools/field_scan.py` | Re-runs the field check quoted in `docs/FIRMWARE_EVIDENCE.md` §7: every Innovation Fund Phase 2 submission topic, searched for "input shaper" / "resonance" / "ringing". |
| `tools/ringing_analyzer.py` | Photo of a tower wall -> ringing frequency in Hz (stdlib PNG/PGM/PPM reader, autocorrelation, parabolic peak refinement, `--json`). |
| `docs/analyzer.html` | The same analyzer as a single-page browser tool (canvas + vanilla JS, nothing uploaded, self-hosted fonts in `docs/fonts/` — Archivo + IBM Plex Mono, SIL OFL). Drag a strip on the photo; the reading, the brightness profile and the autocorrelation update live, and the `SET_HEAD_SHAPER` line is built from the toolhead/axis pickers. Serve with `python3 -m http.server` and open `/docs/analyzer.html`. It runs the same math and the same guards as the CLI (two-pass detrend, 3-cycle minimum, 5-400 Hz range, no recommendation when unreliable). On `docs/synth_54hz.png` it reports 54.1 Hz / 44.37 px / 0.90, the same as the CLI (`docs/analyzer_shot.png`). |
| `tools/make_synthetic_ringing.py`, `tools/analyzer_accuracy.py` | Synthetic ringing photos with a known frequency and the accuracy sweep. |
| `tools/demo_trace.py` | What the module does across a T0..T3 print, on the test suite's fake printer. |
| `tools/e2e_local.py` | The whole workflow locally: tower G-code -> validate -> simulate -> synthetic photo per axis -> analyzer -> `SET_HEAD_SHAPER` -> real `InputShaper` class through T0..T3..T0. |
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
**0.29%** across 44-64 Hz on synthetic ringing photos (sigma 6 noise, lighting
gradient). Full tables: [`docs/RESULTS.md`](docs/RESULTS.md).

**The honest physics** - `python3 tools/mass_sensitivity.py`: a toolhead that is
25% of the moving mass makes the empty-carriage swap move resonate 15.5% higher
(62.4 Hz instead of 54.0 Hz), where the stock shaper leaves 9.1% residual.
Toolhead-to-toolhead differences are small by comparison (a 5 g difference on a
~300 g head is ~1.5% of moving mass -> `1/sqrt(1-0.015) - 1` = **+0.76%** of
frequency). So the per-head store is for unit variation and wear. The swap
phase is the larger effect *in this model* - but no wall is printed while the
carriage is empty, the module does not try to shape that phase, and whether it
matters at all depends on the toolhead share: weigh the carriage and one
toolhead on the real printer to turn the estimate into two numbers.

**Tower G-code stats** - `python3 tools/gcode_stats.py examples/ringing_tower_4head.gcode`:
4023 moves (3200 extruding), 0 extrusions outside the tower footprint, 1.071 g
of filament per head (4.284 g total), Z 0.2-40.0 mm in 200 layers,
~6.21 min of motion (acceleration ignored - a lower bound), plus a 2.25 mm prime
line that is not a tower wall.

**Tests** - `python3 -m unittest discover -s tests`: **134 tests, OK**. 48 module
tests on a fake printer, **8 tests that drive the real `InputShaper` class from
`firmware_refs/input_shaper.py`** (stub FFI, fake stepper), 5 contract tests, 4
Klipper API-signature tests, 68 tool tests (4 residual, 26 tower, 23 analyzer,
3 mass, 8 gcode stats, 4 firmware sync), and 1 end-to-end local run
(`tools/e2e_local.py`).

## Install (needs SSH on the printer)

The U1 exposes Klipper over SSH only with a community/extension firmware (for
example paxx12's *Snapmaker U1 Extended Firmware*, ). Read Snapmaker's
[third-party firmware notice](https://forum.snapmaker.com/t/third-party-firmware-risk-and-important-notice/40526):
third-party firmware can void the warranty.

On that firmware the Klipper tree is `/home/lava/klipper`, `printer_data` is
`/home/lava/printer_data` (always persists), and **system changes reset on
reboot unless you `touch /oem/.debug`; a firmware upgrade deletes persisted
changes and that flag** (its `docs/data_persistence.md`). Consequence: a file
dropped into `klippy/extras/` needs `/oem/.debug` to survive a reboot and has
to be re-copied after a firmware upgrade.

1. Copy the module next to the other extras:
   `scp u1_head_shaper.py <user>@<printer-ip>:/home/lava/klipper/klippy/extras/`
   (plus `touch /oem/.debug` on the printer so it survives a reboot).
2. Add to `/home/lava/printer_data/config/printer.cfg` (see `printer_cfg_snippet.cfg`):

   ```ini
   [u1_head_shaper]
   json_path: /home/lava/printer_data/config/shaper_per_head.json
   fallback: global
   ```
3. Restart Klipper. With no JSON file the module does nothing: the stock
   shaper stays in charge.
4. Measure, then store per-head values (below).

If your tree is elsewhere, change `json_path`; the module expands `~` and has
no other path assumption.

## Measure your four toolheads

**With an accelerometer** (ADXL345/MPU9250 wired to the printer): run
`SHAPER_CALIBRATE` once per toolhead (load T0, calibrate, note `shaper_type_x`,
`shaper_freq_x`, `shaper_type_y`, `shaper_freq_y`; repeat for T1..T3) and store
the four results with `SET_HEAD_SHAPER`.  Caveat from the firmware source:
`SHAPER_CALIBRATE` applies its result through `SET_INPUT_SHAPER`
(`shaper_calibrate.py::apply_params`), which calls
`_save_input_shaper_params()` (`input_shaper.py:223`) - so each calibration run
overwrites the global `input_shaper.json` with that head's numbers.  Restore
your stock `input_shaper.json` afterwards, or pin it in the JSON file with an
optional block:

```json
"stock": {"x": {"type": "mzv", "freq": 54.0, "damping_ratio": 0.1},
          "y": {"type": "mzv", "freq": 47.5, "damping_ratio": 0.1}}
```

When `stock` is present the module falls back to it (for heads without an
entry) instead of the shaper it saw at boot.

**Without an accelerometer** (the common case):

1. `python3 tools/ringing_tower.py --out ringing_tower_4head.gcode`
   (add `--shaper-off` if you want the stock shaper turned off for the test
   print and restored afterwards - see the note below).  Measure **before**
   storing any per-head entry, or with `dry_run: True` in `[u1_head_shaper]`:
   an active per-head shaper would shape the test print itself.
2. Print it on the U1 (prime line, four 12 mm towers, one per toolhead,
   120 mm/s, `SQUARE_CORNER_VELOCITY=1`).
3. Photograph each tower straight on, next to a ruler (a tilted shot compresses
   the wavelength: a 0.8x squeeze with the wrong scale read 67.6 Hz for a 54 Hz
   ripple).  A tower is a square: one wall face runs along X (the head travels
   in X and rings in X), the perpendicular face runs along Y.  Rotate the photo
   so the ripple runs left-to-right (the analyzer reads the image x axis), and
   put the strip on the **straight middle** of the wall: at 120 mm/s and
   8000 mm/s^2 the head needs 0.9 mm to reach full speed after the corner (7%
   of a 12 mm wall), and the strip needs at least 3 ripple periods.
4. `python3 tools/ringing_analyzer.py wall_T0_x.png --speed 120 --mm-per-px 0.05 --roi x0,y0,x1,y1 --label T0X`
   and the same for the Y face (`--label T0Y`); repeat for T1..T3 (`--json` for scripts; the CLI reads PNG/PGM/PPM).
   Or use any PNG/JPEG/WebP directly in the browser: `python3 -m http.server` in the repo root, open
   `http://127.0.0.1:8000/docs/analyzer.html`, pick or drop the photo and draw the ROI.
5. Store what it reports:

   ```
   SET_HEAD_SHAPER HEAD=0 SHAPER_TYPE=mzv SHAPER_FREQ=54.3
   SET_HEAD_SHAPER HEAD=1 SHAPER_FREQ_X=57.8 SHAPER_FREQ_Y=50.6
   SET_HEAD_SHAPER HEAD=2 SHAPER_FREQ_X=51.2 SHAPER_FREQ_Y=45.9
   SET_HEAD_SHAPER HEAD=3 SHAPER_TYPE=ei SHAPER_FREQ=59.5
   ```
6. `GET_HEAD_SHAPER` shows the active head, the live shaper and the stored
   table. `RELOAD_HEAD_SHAPER` re-reads the file after a manual edit.

**Turn the stock shaper off while measuring.**  The stock shaper suppresses the
very ripple the tower print is meant to show (8-17% residual near stock, table
above), so a head close to stock yields little or no ripple.  `--shaper-off`
emits `SET_INPUT_SHAPER SHAPER_FREQ_X=0 SHAPER_FREQ_Y=0` before the print and
`SET_INPUT_SHAPER SHAPER_TYPE_X=mzv SHAPER_FREQ_X=54 SHAPER_TYPE_Y=mzv
SHAPER_FREQ_Y=47.5` after it (`--restore-x/--restore-y/--restore-type` change the
restore line).  Note that `SET_INPUT_SHAPER` persists into `input_shaper.json`
(`input_shaper.py:223`) - it writes the 0 and then the restore values - so note
your own calibrated values first if they differ from the stock 54 / 47.5.

A new head needs a frequency for **both** axes (`SHAPER_FREQ=..`, or
`SHAPER_FREQ_X=.. SHAPER_FREQ_Y=..`): the module refuses a stored 0 Hz because
the firmware treats `shaper_freq` 0 as "no shaper" (`input_shaper.py:52-58`),
which would silently turn shaping off on that axis.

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
  checks them against the **vendored** copy in `firmware_refs/` (the repo works
  offline), so a firmware update on the printer is not seen by the tests:
  `python3 tools/firmware_sync.py --dir /home/lava/klipper` (or `--fetch`)
  compares the vendored files and the cited line numbers with the real ones and
  exits non-zero when they differ.

## What is validated, and what is not

Validated here, offline:

- module behaviour against a fake printer that mirrors the firmware API (apply,
  fallback, revert on failure, boot with a head already active, same-head
  reactivation not re-applied, commands, malformed files, dry run, persistence
  never called);
- **the module against the real `InputShaper` class from `u1-klipper`**
  (`tests/test_real_class.py`): `connect()` loads the stock shaper, a tool
  change pushes that head's impulse response to the FFI, the global
  `input_shaper.json` dict and `update_snapmaker_config_file()` are never
  touched, and a failing FFI call reverts to stock;
- the assumptions against the vendored `u1-klipper` source (contract tests);
- the residual-vibration numbers with Klipper's own `shaper_defs.py` and
  `_estimate_shaper`;
- the tower G-code against the U1 envelope;
- the analyzer on synthetic photos with a known frequency (worst error 0.29%,
  incl. a decaying corner-excited envelope; a noise-only photo, a strip with
  fewer than 3 ripple cycles and an out-of-range frequency are flagged
  unreliable with exit code 2 and no recommendation).

**Not validated on a real U1** - we do not own one. That is the sponsorship
ask: measure the four heads on real hardware, publish the first per-toolhead
shaper table for the U1, and confirm on real prints (ringing tower photos
before/after) that switching the shaper per head reduces the ripple.

## License

GPL-3.0-or-later. `firmware_refs/input_shaper.py`, `firmware_refs/shaper_defs.py`,
`firmware_refs/extruder_excerpt.txt` (the whole `extruder.py`) and
`firmware_refs/api_contract.txt` (excerpts of the Klipper API the module calls)
are from [`Snapmaker/u1-klipper`](https://github.com/Snapmaker/u1-klipper)
(GPL-3.0) and are included as reference material for the contract tests.
`docs/fonts/` (Archivo, IBM Plex Mono) is SIL OFL 1.1 - the licence text is in
`docs/fonts/OFL.txt`.
