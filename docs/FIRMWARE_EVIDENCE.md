# Firmware evidence

Everything this project assumes about the Snapmaker U1 is in the U1's own
open-source firmware, [`Snapmaker/u1-klipper`](https://github.com/Snapmaker/u1-klipper)
(checked 22 Dec 2026, `main`).  The files this project cites are vendored under
`firmware_refs/` so the contract tests in `tests/test_head_shaper.py` can check
them without network access.

## 1. One input shaper for all four toolheads

`klippy/extras/input_shaper.py` (vendored: `firmware_refs/input_shaper.py`):

| Line | Code |
|---|---|
| 12 | `SHAPER_CONFIG_FILE = "input_shaper.json"` |
| 13-24 | `DEFAULT_SHAPER_CONFIG = {'axis_x': {'type': 'mzv', 'freq': 54, 'damping_ratio': 0.1}, 'axis_y': {'type': 'mzv', 'freq': 47.5, 'damping_ratio': 0.1}}` |
| 112, 115 | the printer.cfg values the fallback comes from: `shaper_freq_x` default 54, `shaper_freq_y` default 47.5 |
| 118-123 | `DEFAULT_SHAPER_CONFIG` is overwritten from the parsed config before the JSON is loaded (printer.cfg, not the dict literal, is what a fresh `input_shaper.json` is created from) |
| 154-164 | `_save_input_shaper_params()` writes those two axis entries back to the file |
| 52-58 | `InputShaperParams.get_shaper()`: `if not self.shaper_freq: A, T = shaper_defs.get_none_shaper()` - a stored freq of 0 means "no shaper" |

The file has one `axis_x` and one `axis_y` entry.  There is no toolhead index
anywhere in it, and no per-extruder shaper in `klippy/kinematics/extruder.py`
(the whole 2309-line `extruder.py` is vendored as `firmware_refs/extruder_excerpt.txt`;
`grep -c SHAPER firmware_refs/extruder_excerpt.txt` = 0, and `python3 tools/firmware_sync.py`
re-runs the grep and the line citations below).

Because `get_shaper()` returns the *none* shaper for `shaper_freq == 0`, a
stored frequency of 0 would silently turn shaping off on that axis.  The module
therefore rejects a stored freq <= 0 (`validate_axis_entry`) and refuses to
create a new head entry without a frequency on both axes.

## 2. `SET_INPUT_SHAPER` persists the global file - so a macro cannot switch per head

`klippy/extras/input_shaper.py`:

```
218    def cmd_SET_INPUT_SHAPER(self, gcmd):
219        if gcmd.get_command_parameters():
220            for shaper in self.shapers:
221                shaper.update(gcmd)
222            self._update_input_shaping()
223            self._save_input_shaper_params()
224        for shaper in self.shapers:
225            shaper.report(gcmd)
```

A `T0`..`T3` macro that called `SET_INPUT_SHAPER` on every tool change would
therefore rewrite `input_shaper.json` (the printer's stock calibration) on
every swap, leaving whichever head changed last as the global value.
`u1_head_shaper.py` sets the shaper objects and calls `_update_input_shaping()`
directly, and never calls `_save_input_shaper_params()` (the test suite checks
this with an AST walk over the module source).

### The functions the module calls instead

| Line | Code |
|---|---|
| 154-164 | `_save_input_shaper_params()` - writes `input_shaper.json` through `printer.update_snapmaker_config_file()` |
| 184-208 | `_update_input_shaping(error=None)` - pushes the shaper impulse responses to every stepper through `chelper`; the firmware itself calls it from `connect()`, `disable_shaping()`, `enable_shaping()` and `cmd_SET_INPUT_SHAPER()` |
| 141-152 | `connect()` - loads the shaper from `self._config` (the JSON) and calls `_update_input_shaping(error=self.printer.config_error)` |

A tool change happens inside the `T` command after `toolhead.flush_step_generation()`
(`extruder.py:1315`), which is the same state in which the firmware calls
`_update_input_shaping()` itself; the module's call sits in that same context.

### SHAPER_CALIBRATE also lands in the global file

`klippy/extras/shaper_calibrate.py::apply_params()` applies a calibration
result by calling `input_shaper.cmd_SET_INPUT_SHAPER(...)`, which ends in
`_save_input_shaper_params()` (`input_shaper.py:223`).  So each `SHAPER_CALIBRATE`
run (with a given toolhead loaded) overwrites the global `input_shaper.json`
with that head's numbers - another reason the per-head values belong in our own
JSON and the stock shaper can be pinned with the optional `"stock"` block.

## 3. The hook the module uses

`klippy/kinematics/extruder.py` (vendored: `firmware_refs/extruder_excerpt.txt`):

| Line | Code |
|---|---|
| 1317 | `self.printer.send_event("extruder:activate_extruder")` (in `cmd_ACTIVATE_EXTRUDER`) |
| 1817 | `self.printer.send_event("extruder:activate_extruder")` (end of the tool-change flow) |
| 449 | `self.extruder_index = extruder_num` |

So the firmware already tells anyone listening which toolhead just became
active.  `u1_head_shaper.py` registers for `extruder:activate_extruder`,
reads `toolhead.get_extruder().extruder_index` (falling back to `extruder_num`,
then to the extruder name) and applies that head's shaper.

## 3b. The tower G-code's temperature syntax is the U1's own

`klippy/kinematics/extruder.py` registers its own `M104` / `M109`
(`extruder_excerpt.txt:600-601`), and both take `S` and `T`:

```
1283    def cmd_M104(self, gcmd, wait=False):
1285        temp = gcmd.get_float('S', 0.)
1286        index = gcmd.get_int('T', None, minval=0)
1292    def cmd_M109(self, gcmd):        # wait=True
```

So `M109 S210 T0` in `tools/ringing_tower.py` is valid on the U1.

## 4. The shaper math comes from the same firmware

`firmware_refs/shaper_defs.py` (vendored from `klippy/extras/shaper_defs.py`)
provides the impulse responses (`get_mzv_shaper`, `get_ei_shaper`,
`get_2hump_ei_shaper`, ... at line 95 `INPUT_SHAPERS`).  `tools/residual_table.py`
applies the frequency-response formula of
`klippy/extras/shaper_calibrate.py::_estimate_shaper` (line 235) to them, so the
percentages in the README are the same quantity Klipper's `SHAPER_CALIBRATE`
scores.

## 5. What is NOT in the firmware (checked)

- No per-toolhead input shaper anywhere in `u1-klipper`.
- No accelerometer entry for the U1 toolheads in the stock configuration, which
  is why `tools/ringing_tower.py` + `tools/ringing_analyzer.py` exist as the
  no-accelerometer measurement path.

## 6. Install facts on the extended firmware (paxx12 docs)

Source: `paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware`, checked 22 Dec 2026.

- `README.md`: "builds custom firmware for the Snapmaker U1 3D printer, enabling
  debug features like SSH access" (the module needs that SSH access).
- Tree paths from the overlays:
  `overlays/firmware-extended/31-feature-afc-lite/root/home/lava/klipper/klippy/extras/AFC.py`
  -> the Klipper extras live in `/home/lava/klipper/klippy/extras/`.
- `docs/data_persistence.md`: "By default, Snapmaker firmware resets all system
  changes on reboot for stability." / "The `/home/lava/printer_data` directory
  always persists" / "Firmware upgrades automatically remove all persisted
  changes and delete `/oem/.debug`."

That is why the default `json_path` is
`/home/lava/printer_data/config/shaper_per_head.json` (persists by itself) and
why the README says the module file in `klippy/extras` needs `/oem/.debug` and
a re-copy after a firmware upgrade.

## 7. Field check

Every Innovation Fund Phase 2 submission topic in the forum category
`innovation-fund-phase-2-project-submission` was read (first post) and searched
for `input shaper`, `resonance` and `ringing` as whole words.

```
python3 tools/field_scan.py
185 topics scanned, 0 mention any of input shaper, resonance, ringing  {'input shaper': 0, 'resonance': 0, 'ringing': 0}
```

Run on 23 Dec 2026 (the category grows every day - re-run the script for the
current number).  An earlier manual pass on 22 Dec 2026 over 171 topics found
the same zero; a plain substring search for "ringing" matches 7 topics, all of
them inside "stringing" or "bringing".  The script is in `tools/field_scan.py`
(public Discourse JSON API, no key).

## 8. Re-checking this document

```
python3 tools/firmware_sync.py                          # vendored files + manifest + citations
python3 tools/firmware_sync.py --fetch                  # ... against Snapmaker/u1-klipper main
python3 tools/firmware_sync.py --dir /home/lava/klipper # ... against the printer's own tree (SSH)
```

`firmware_refs/VENDORED.sha256` holds the hashes (LF-normalised, so a Windows
checkout compares equal).  Exit code 0 = every file and every cited line number
still matches, 1 = something changed, 2 = could not check.
