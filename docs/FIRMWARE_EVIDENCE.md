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
| 13-23 | `DEFAULT_SHAPER_CONFIG = {'axis_x': {'type': 'mzv', 'freq': 54, 'damping_ratio': 0.1}, 'axis_y': {'type': 'mzv', 'freq': 47.5, 'damping_ratio': 0.1}}` |
| 118-123 | `_save_input_shaper_params()` writes those two axis entries back to the file |

The file has one `axis_x` and one `axis_y` entry.  There is no toolhead index
anywhere in it, and no per-extruder shaper in `klippy/kinematics/extruder.py`
(`grep -c SHAPER extruder.py` = 0).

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

## 6. Field check

All 171 Innovation Fund Phase 2 submissions (fetched from the Snapmaker forum
category `innovation-fund-phase-2-project-submission` on 22 Dec 2026) were
searched for `input shaper`, `shaper`, `resonance`, `ringing`: **0 hits**.
