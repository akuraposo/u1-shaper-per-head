# Forum submission draft (U1 Hardware Sponsorship)

Copy this into a new topic in the *Innovation Fund Phase 2 Project Submission*
category, and replace the two `<...>` placeholders. Tags: `U1-Sponsorship`, `software`.

---

**Consent line** (first line of the template):
I have read and understood all rules of the Innovation Fund Phase 2 and I
consent to my project information (username, project cover, summary, etc.)
being publicly displayed for review and showcase on the Forum.

- **Username (for public display):** akuraposo
- **Project name:** U1 ShaperPerHead
- **Project URL:** https://github.com/akuraposo/u1-shaper-per-head (live web page: the GitHub repo README)
- **Project cover:** `docs/cover.png` (1600 x 900)
- **Project Category:** Software
- **Project Summary:** see below (198 words)
- **How is the project meaningfully connected to SnapMaker U1?** see below (444 words)
- **Open Source Status:** Open Source
- **Please specify the open source license used by this project:** GPL-3.0-or-later (Klipper extra; `firmware_refs/` vendored from Snapmaker/u1-klipper, GPL-3.0)
- **Cash Fund or U1 Hardware Sponsorship:** U1 Hardware Sponsorship
- **Originality:** Original New Idea
- **If based on an existing project - your independent contribution:** Not
  applicable. The closest prior work is Klipper's own `SHAPER_CALIBRATE` and
  `SET_INPUT_SHAPER`, and the single global `input_shaper.json` they write, in
  upstream Klipper and in the U1 firmware. Both are per-printer settings.
  Nothing here is forked or copied: the module only calls the firmware's
  `input_shaper` objects and `shaper_defs` math. The per-toolhead store, the
  event hook, the ringing tower generator, the photo analyzer and the browser
  page are new.
- **Is it a paid project?** No

### Project Summary (198 words)

U1 ShaperPerHead is a Klipper extra giving each of the U1's four toolheads its own input shaper. It needs the U1's open-source Klipper firmware over SSH (for example the paxx12 extended firmware); stock firmware has no way in. By default it keeps one shaper for all four: klippy/extras/input_shaper.py stores a single axis_x/axis_y pair in input_shaper.json (default mzv 54.0 / 47.5 Hz) and applies it to every head, though each toolhead is its own assembly. A T0..T3 macro cannot do this: SET_INPUT_SHAPER rewrites the global input_shaper.json on every call. The extra hooks the firmware's extruder:activate_extruder event, applies the active head's shaper directly without persisting anything, and keeps the stock shaper for heads without an entry. To measure without an accelerometer it ships a four-tower ringing test G-code and a stdlib photo analyzer (CLI and a browser page that uploads nothing) that turns a tower-wall photo into Hz. With Klipper's own shaper math a head at 46 Hz keeps 13.5% of its vibration under the stock shaper, 0.0% under its own. The analyzer recovers synthetic frequencies within 0.29%. 134 offline tests include the real firmware InputShaper class. It has not run on a U1 yet; the sponsorship is for that.


### How is the project meaningfully connected to SnapMaker U1? (444 words)

This exists because of the U1: a four-toolhead Klipper printer whose firmware keeps exactly one input shaper for all four heads. klippy/extras/input_shaper.py stores a single axis_x and axis_y pair in input_shaper.json (default mzv 54.0 / 47.5 Hz), and SET_INPUT_SHAPER writes that file on every call (input_shaper.py:223). On a single-extruder printer one shaper is enough. On the U1 the head is a removable assembly with its own nozzle, heater, thermistor, fan and screws, so the resonance belongs to the head that is mounted, and one stored pair cannot describe four of them.

The project is a Klipper extra for Snapmaker/u1-klipper, built on that firmware's own code. It hooks extruder:activate_extruder (klippy/kinematics/extruder.py:1317, :1817), reads the active head from extruder_index (extruder.py:449), sets that head's shaper on the firmware's own InputShaper objects and calls _update_input_shaping(). The module never calls _save_input_shaper_params(), so the printer's global input_shaper.json stays untouched. The repo vendors the u1-klipper files it relies on, and the tests check them: 5 contract tests, 4 API signature tests, and 8 that drive the real InputShaper class from the firmware source through a stub FFI. tools/firmware_sync.py compares the vendored files and the cited lines with the printer's tree or GitHub main, and exits non-zero when a firmware update changes them.

The tools around it are U1-shaped too. tools/ringing_tower.py writes G-code for the U1 envelope: 270 mm bed, T0..T3 only, 300 C nozzle and 100 C bed limits, a prime line, four 12 mm single-wall towers at 120 mm/s with ACCEL 8000 and SQUARE_CORNER_VELOCITY=1, each head heated only before its own tower. Install paths follow the paxx12 extended firmware (/home/lava/klipper, /home/lava/printer_data), because SSH is what the stock firmware does not expose. The residual numbers come from the U1's own shaper_defs.py and _estimate_shaper: under the stock shaper a head at 46 Hz keeps 13.5% of its vibration, at 44 Hz 17.4%; tuned to that head it keeps 0.0%.

Measuring runs into the same hardware limit: the stock U1 has no accelerometer on its toolheads, so the project ships a print-and-photograph path, a ringing tower file and an analyzer (CLI and a browser page) that turns a photo of a tower wall into Hz. On synthetic photos the error stays under 0.3%, and a strip that is too narrow or too clean is refused: no number comes back.

For other U1 owners the output is a small JSON file of per-head shapers (fallback: global keeps uncalibrated heads on the stock shaper) plus a shareable profile per nozzle type. I do not own a U1 yet. The sponsorship would let me measure the four heads on real hardware, check the module on real firmware, and publish the first per-toolhead shaper table for the U1.

### Reply to this topic (showcase comment)

Paste this as one reply to your own post, with these attachments:

1. `docs/cover.png` (16:9 card image)
2. `docs/RESULTS.md` table 1 screenshot or text (residual vibration)
3. `tools/demo_trace.py` output (the T0..T3 trace with `_save_input_shaper_params() calls: 0`)
4. Analyzer accuracy table (`tools/analyzer_accuracy.py` output)

Text for the reply:

> **What is in the repo** (all of it runs offline, no printer needed)
>
> - `u1_head_shaper.py`: Klipper extra for Snapmaker/u1-klipper. It reads
>   `shaper_per_head.json`, hooks `extruder:activate_extruder`
>   (`klippy/kinematics/extruder.py:1317`, `:1817`), gets the active head from
>   `extruder_index` (`:449`), sets that head's shaper and calls
>   `_update_input_shaping()`. It never calls `_save_input_shaper_params()`.
>   `SET_INPUT_SHAPER` calls that function on every run
>   (`input_shaper.py:223`), which would overwrite the stock
>   `input_shaper.json` at every tool change.
> - `tools/ringing_tower.py`: generates a prime line and four 12 mm single-wall
>   towers (one per head, 120 mm/s, 40 mm tall) with ACCEL and
>   SQUARE_CORNER_VELOCITY set, part cooling, a retract between towers, and
>   `--shaper-off` to turn the stock shaper off for the test print and restore
>   it afterwards. It also validates the file against the U1 envelope
>   (270 mm bed, T0..T3, 300 C / 100 C, no cold extrusion, heaters off).
> - `tools/ringing_analyzer.py`: photo of a tower wall to Hz, stdlib only
>   (PNG/PGM/PPM reader, autocorrelation, parabolic refinement, `--json`).
> - `tools/residual_table.py`: what the stock shaper leaves on a detuned head,
>   computed with the firmware's own `shaper_defs.py` and `_estimate_shaper`.
> - `tests/`: 134 tests. 48 run the module against a fake printer, 8 drive the
>   real `InputShaper` class from `firmware_refs/input_shaper.py` through a stub
>   FFI, 5 are contract tests against the u1-klipper source, 4 check Klipper
>   API signatures, 68 cover the tools, and 1 is an end-to-end run.
> - `tools/firmware_sync.py` compares the vendored firmware files and the cited
>   lines with the printer's own tree (`--dir /home/lava/klipper`) or GitHub
>   main (`--fetch`). `tools/field_scan.py` repeats the forum field check:
>   185 submissions, none mention input shaping.
> - `tools/e2e_local.py`: the whole workflow offline, from tower to synthetic
>   photos to analyzer to `SET_HEAD_SHAPER` to the real `InputShaper` class
>   across T0..T3.
> - `tools/gcode_stats.py`: simulates the tower file. 1.071 g per head, 4.284 g
>   in total, 200 layers, no extrusion outside the tower footprints, 4023 moves,
>   about 6.2 min of motion if acceleration is ignored, plus the 2.25 mm prime
>   line.
> - `tools/mass_sensitivity.py`: what the model says about mass. If a toolhead
>   were 25% of the moving mass, an empty-carriage swap move would resonate
>   15.5% higher (62.4 Hz against 54.0 Hz, 9.1% residual left by the stock
>   shaper). This is a model; nothing in it was measured on a printer. No wall
>   is printed during a swap, so the module does not shape that phase.
>   Head-to-head differences are small (1.5% of moving mass, +0.76% frequency),
>   which makes the per-head store a matter of unit variation and wear.
>
> **Numbers**
>
> - stock shaper: X mzv 54.0 Hz, Y mzv 47.5 Hz (`input_shaper.py:13-24`)
> - residual with the stock shaper: 17.4% at 44 Hz, 13.5% at 46 Hz, 9.7% at
>   48 Hz, 8.3% at 54 Hz (Y axis), 12.0% at 60 Hz. With a shaper tuned to the
>   head it is 0.0% (`tools/residual_table.py`).
> - analyzer error on synthetic ringing photos: worst 0.29% across 44-64 Hz
>   (`tools/analyzer_accuracy.py`). A strip with no clear ripple, fewer than 3
>   ripple cycles or a frequency outside 5-400 Hz is flagged `unreliable` (exit
>   code 2) and no shaper value is suggested.
> - demo trace: the T0..T3 switches apply four different shapers and write
>   nothing to the global file (`tools/demo_trace.py`).
>
> **What is not done yet**
>
> - Installing needs SSH, which stock U1 firmware does not expose. The module
>   targets the open-source Klipper tree on a community or extended firmware
>   (paxx12's, for example). On stock firmware only the offline tools run.
> - It has never run on a physical U1; I do not own one. The module is tested
>   against a fake printer and against the real firmware source. The first
>   hardware step is a 30-minute print of the four towers and four photos.
> - The example JSON holds placeholder frequencies, not measurements.
> - If the four heads measure within about 1-2% of the stock shaper, the right
>   answer is to keep the stock shaper. The tool is built to tell you that:
>   `fallback: global` leaves uncalibrated heads on the stock shaper.
>
> **What the sponsorship would be used for**
>
> 1. Measure the four toolheads on a real U1 (ringing tower and photos, plus
>    SHAPER_CALIBRATE if an accelerometer can be wired) and publish the first
>    per-toolhead shaper table for the U1.
> 2. Before/after prints: tower photos with the stock shaper and with the
>    per-head shaper, same speed and filament.
> 3. Confirm the module on real firmware: install on a community or extended
>    firmware with SSH and check `GET_HEAD_SHAPER` across a real multi-colour
>    print.
> 4. Share the JSON profiles per nozzle type so other owners can start from a
>    measured baseline.
