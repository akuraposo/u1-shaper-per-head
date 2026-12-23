# Forum submission draft (U1 Hardware Sponsorship)

Copy into a new topic in the *Innovation Fund Phase 2 Project Submission*
category. Fill the two `<...>` placeholders. Tags: `U1-Sponsorship`, `software`.

---

**Consent line** (first line of the template):
I have read and understood all rules of the Innovation Fund Phase 2 and I
consent to my project information (username, project cover, summary, etc.)
being publicly displayed for review and showcase on the Forum.

- **Username (for public display):** `<your forum username>`
- **Project name:** U1 ShaperPerHead
- **Project URL:** `<https://github.com/your-account/u1-shaper-per-head>` (live web page: the GitHub repo README)
- **Project cover:** `docs/cover.png` (1600 x 900)
- **Project Category:** Software
- **Project Summary:** see below (198 words)
- **Open Source Status:** Open Source
- **Please specify the open source license used by this project:** GPL-3.0-or-later (Klipper extra; `firmware_refs/` vendored from Snapmaker/u1-klipper, GPL-3.0)
- **Cash Fund or U1 Hardware Sponsorship:** U1 Hardware Sponsorship
- **Originality:** Original New Idea
- **If based on an existing project - your independent contribution:** Not
  applicable. The closest prior work is Klipper's own `SHAPER_CALIBRATE` /
  `SET_INPUT_SHAPER` and the single global `input_shaper.json` it writes
  (upstream Klipper and the U1 firmware) - both are per-printer, not
  per-toolhead, and none of that code is forked or copied here: the module only
  calls the firmware's `input_shaper` objects and `shaper_defs` math. The
  per-toolhead store, the event hook, the ringing tower generator, the photo
  analyzer and the browser page are new.
- **Is it a paid project?** No

### Project Summary (198 words)

U1 ShaperPerHead needs the U1's open-source Klipper firmware over SSH (e.g. the paxx12 extended firmware); stock firmware gives no way in. On that firmware each of the U1's four toolheads gets its own input shaper. The stock setup keeps one shaper for all four: klippy/extras/input_shaper.py stores a single axis_x/axis_y pair in input_shaper.json (default mzv 54.0 / 47.5 Hz) and applies it to every head, although each toolhead is its own assembly. A T0..T3 macro cannot fix it, because SET_INPUT_SHAPER rewrites the global input_shaper.json on every call. This Klipper extra stores one shaper per toolhead, hooks the firmware's extruder:activate_extruder event, applies the active head's shaper directly (never persisting), and keeps the stock shaper for heads without an entry. To measure without an accelerometer it ships a four-tower ringing test G-code and a stdlib photo analyzer (CLI + no-upload browser page) that turns a tower wall into Hz. With Klipper's own shaper math a head at 46 Hz keeps 13.5% of its vibration under the stock shaper and 0.0% under its own; the analyzer recovers synthetic frequencies within 0.29%; 134 offline tests include the real firmware InputShaper class. Not yet run on a U1 - the sponsorship is for that.

### Reply to this topic (showcase comment)

Paste as one reply to your own post, with these attachments:

1. `docs/cover.png` (16:9 card image)
2. `docs/RESULTS.md` table 1 screenshot or text (residual vibration)
3. `tools/demo_trace.py` output (the T0..T3 trace with `_save_input_shaper_params() calls: 0`)
4. Analyzer accuracy table (`tools/analyzer_accuracy.py` output)

Text for the reply:

> **What is in the repo (all runnable offline, no printer needed)**
>
> - `u1_head_shaper.py` - Klipper extra for Snapmaker/u1-klipper. Reads
>   `shaper_per_head.json`, hooks `extruder:activate_extruder`
>   (`klippy/kinematics/extruder.py:1317`, `:1817`), reads the active head from
>   `extruder_index` (`:449`), sets that head's shaper and calls
>   `_update_input_shaping()`. It never calls `_save_input_shaper_params()`,
>   which `SET_INPUT_SHAPER` does on every call (`input_shaper.py:223`) and
>   would overwrite the stock `input_shaper.json` on every tool change.
> - `tools/ringing_tower.py` - prime line + four 12 mm single-wall towers (one
>   per head, 120 mm/s, 40 mm tall), ACCEL and SQUARE_CORNER_VELOCITY, part
>   cooling, retract between towers, `--shaper-off` to turn the stock shaper off
>   for the test print and restore it, + a validator for the U1 envelope
>   (270 mm bed, T0..T3, 300 C / 100 C, no cold extrusion, heaters off).
> - `tools/ringing_analyzer.py` - photo of a tower wall -> Hz, stdlib only
>   (PNG/PGM/PPM reader, autocorrelation, parabolic refinement, `--json`).
> - `tools/residual_table.py` - what the stock shaper leaves on a detuned head,
>   computed with the firmware's own `shaper_defs.py` and `_estimate_shaper`.
> - `tests/` - 134 tests: 48 module tests on a fake printer, 8 that drive the
>   real `InputShaper` class from `firmware_refs/input_shaper.py` through a stub
>   FFI, 5 contract tests against the u1-klipper source, 4 Klipper
>   API-signature tests, 68 tool tests and 1 end-to-end run.
> - `tools/firmware_sync.py` - compares the vendored firmware files and the
>   cited line numbers with the printer's own tree (`--dir /home/lava/klipper`)
>   or GitHub main (`--fetch`); `tools/field_scan.py` re-runs the forum field
>   check (185 submissions, 0 mention input shaping).
> - `tools/e2e_local.py` - the whole workflow offline: tower -> synthetic photos
>   -> analyzer -> SET_HEAD_SHAPER -> real InputShaper class through T0..T3.
> - `tools/gcode_stats.py` - simulates the tower file: 1.071 g per head, 4.284 g
>   total, 200 layers, 0 extrusions outside the tower footprint, 4023 moves,
>   ~6.2 min of motion (acceleration ignored), plus the 2.25 mm prime line.
> - `tools/mass_sensitivity.py` - the honest physics: a toolhead that is 25% of
>   the moving mass would make an empty-carriage swap move resonate 15.5% higher
>   (62.4 Hz vs 54.0 Hz, 9.1% residual left by the stock shaper) - a model, not
>   a printed measurement: no wall is printed during a swap, so the module does
>   not shape that phase. Head-to-head differences are small (1.5% of moving
>   mass -> +0.76% frequency), so the per-head store is for unit variation and
>   wear.
>
> **Numbers**
>
> - stock shaper X mzv 54.0 Hz / Y mzv 47.5 Hz (`input_shaper.py:13-24`)
> - residual with the stock shaper: 17.4% at 44 Hz, 13.5% at 46 Hz, 9.7% at
>   48 Hz, 8.3% at 54 Hz (Y axis), 12.0% at 60 Hz - 0.0% with a shaper tuned to
>   the head (`tools/residual_table.py`)
> - analyzer error on synthetic ringing photos: worst 0.29% across 44-64 Hz
>   (`tools/analyzer_accuracy.py`); a strip with no clear ripple, fewer than 3
>   ripple cycles or an out-of-range frequency is flagged `unreliable` (exit
>   code 2) instead of returning a number
> - demo trace: T0..T3 switches apply four different shapers, 0 writes to the
>   global file (`tools/demo_trace.py`)
>
> **What is not done yet (honest status)**
>
> - The install path needs SSH, which stock U1 firmware does not expose: the
>   module is for the U1's open-source Klipper tree on a community/extended
>   firmware (e.g. paxx12's). On stock firmware only the offline tools run.
> - Never run on a physical U1 - I do not own one. The module is tested
>   against a fake printer and against the real firmware source; the first
>   real-hardware step is a 30-minute print of the four towers and four photos.
> - The example JSON holds placeholder frequencies; they are not measurements.
> - If the four heads measure within ~1-2% of the stock shaper, the right
>   answer is to keep the stock shaper - the tool is built to tell you that
>   (`fallback: global` leaves uncalibrated heads on the stock shaper).
>
> **What the sponsorship would be used for**
>
> 1. Measure the four toolheads on a real U1 (ringing tower + photos, and
>    SHAPER_CALIBRATE if an accelerometer can be wired), publish the first
>    per-toolhead shaper table for the U1.
> 2. Before/after prints: tower photos with the stock shaper vs the per-head
>    shaper, same speed and filament.
> 3. Confirm the module on real firmware (install on a community/extended
>    firmware with SSH, check the `GET_HEAD_SHAPER` output across a real
>    multi-colour print).
> 4. Share the JSON profiles per nozzle type so other owners can start from a
>    measured baseline.
