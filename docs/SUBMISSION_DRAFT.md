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
- **Project Summary:** see below (192 words)
- **Open Source Status:** Open Source
- **Please specify the open source license used by this project:** GPL-3.0-or-later (Klipper extra; `firmware_refs/` vendored from Snapmaker/u1-klipper, GPL-3.0)
- **Cash Fund or U1 Hardware Sponsorship:** U1 Hardware Sponsorship
- **Originality:** Original New Idea
- **If based on an existing project - your independent contribution:** Not
  applicable. The module uses the firmware's own `input_shaper` objects and
  `shaper_defs` math; the per-toolhead store, the event hook, the ringing
  tower generator and the photo analyzer are new.
- **Is it a paid project?** No

### Project Summary (192 words)

U1 ShaperPerHead gives each of the U1's four toolheads its own input shaper.
The stock firmware keeps one shaper for all four: klippy/extras/input_shaper.py
stores a single axis_x/axis_y pair in input_shaper.json (default mzv 54.0 /
47.5 Hz) and applies it to every head, although each toolhead is its own
assembly with its own resonance. A T0..T3 macro cannot fix it, because
SET_INPUT_SHAPER rewrites the global input_shaper.json on every call. This is a
Klipper extra that stores one shaper per toolhead, hooks the firmware's
extruder:activate_extruder event, applies the active head's shaper directly
(never persisting), and keeps the stock shaper for heads without an entry. To
measure without an accelerometer it ships a four-tower ringing test G-code for
T0..T3 and a stdlib photo analyzer (CLI + no-upload browser page) that turns a tower wall into Hz. Using
Klipper's own shaper math, a head at 46 Hz keeps 13.5% of its vibration under
the stock shaper and 0.0% under its own; the analyzer recovers synthetic
frequencies within 0.34%. 85 offline tests include the real firmware InputShaper
class and contract tests against the u1-klipper source. Not yet run on a U1 - the sponsorship is for that.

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
> - `tools/ringing_tower.py` - four 12 mm single-wall towers (one per head,
>   120 mm/s, 40 mm tall) + a validator for the U1 envelope (270 mm bed,
>   T0..T3, 300 C / 100 C, no cold extrusion, heaters off).
> - `tools/ringing_analyzer.py` - photo of a tower wall -> Hz, stdlib only
>   (PNG/PGM/PPM reader, autocorrelation, parabolic refinement, `--json`).
> - `tools/residual_table.py` - what the stock shaper leaves on a detuned head,
>   computed with the firmware's own `shaper_defs.py` and `_estimate_shaper`.
> - `tests/` - 85 tests: 31 module tests on a fake printer, 7 that drive the
>   real `InputShaper` class from `firmware_refs/input_shaper.py` through a stub
>   FFI, 5 contract tests against the u1-klipper source, 4 Klipper
>   API-signature tests, 37 tool tests and 1 end-to-end run.
> - `tools/e2e_local.py` - the whole workflow offline: tower -> synthetic photos
>   -> analyzer -> SET_HEAD_SHAPER -> real InputShaper class through T0..T3.
> - `tools/gcode_stats.py` - simulates the tower file: 1.071 g per head, 4.284 g
>   total, 200 layers, 0 extrusions outside the tower footprint.
> - `tools/mass_sensitivity.py` - the honest physics: a toolhead that is 25% of
>   the moving mass makes the empty-carriage swap move resonate 15.5% higher
>   (62.4 Hz vs 54.0 Hz, 9.1% residual left by the stock shaper); head-to-head
>   differences are small, so the per-head store is for unit variation and wear.
>
> **Numbers**
>
> - stock shaper X mzv 54.0 Hz / Y mzv 47.5 Hz (`input_shaper.py:13-24`)
> - residual with the stock shaper: 17.4% at 44 Hz, 13.5% at 46 Hz, 9.7% at
>   48 Hz, 8.3% at 54 Hz (Y axis), 12.0% at 60 Hz - 0.0% with a shaper tuned to
>   the head (`tools/residual_table.py`)
> - analyzer error on synthetic ringing photos: worst 0.34% across 44-64 Hz
>   (`tools/analyzer_accuracy.py`); a photo with no clear ripple is flagged
>   `unreliable` (exit code 2) instead of returning a number
> - demo trace: T0..T3 switches apply four different shapers, 0 writes to the
>   global file (`tools/demo_trace.py`)
>
> **What is not done yet (honest status)**
>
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
