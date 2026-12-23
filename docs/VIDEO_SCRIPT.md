# Demo video script (60-90 s, screen recording, no printer needed)

Everything here is on screen from the terminal in this repo. Record 1280x720 or
1920x1080, large terminal font, no talking needed (captions on screen).

| Time | On screen | Caption |
|---|---|---|
| 0-8 s | `docs/cover.png` | U1 ShaperPerHead - one input shaper per toolhead |
| 8-20 s | open `firmware_refs/input_shaper.py` at lines 12-24 and 218-223 | Stock firmware: one axis_x/axis_y shaper for all four heads; `SET_INPUT_SHAPER` rewrites the global file on every call |
| 20-38 s | `python3 tools/demo_trace.py` | T0..T3 switch four different shapers; 0 writes to the global file |
| 38-52 s | `python3 tools/residual_table.py` | A head at 46 Hz keeps 13.5% of its vibration under the stock shaper, 0.0% under its own |
| 52-68 s | `python3 tools/ringing_tower.py --out t.gcode` then `--validate` (add `--shaper-off` for a shaping-free test print) | Four-tower ringing test, one per toolhead, checked against the U1 envelope |
| 68-80 s | `python3 tools/ringing_analyzer.py docs/synth_54hz.png --speed 120 --mm-per-px 0.05 --roi 40,60,440,180` (or docs/analyzer.html in the browser) | Photo -> Hz, stdlib only; 54.0 Hz recovered as 54.09 Hz |
| 80-90 s | `python3 -m unittest discover -s tests` | 134 tests, incl. the real InputShaper class and contract tests against u1-klipper |

Commands (copy-paste, from the repo root):

```bash
python3 tools/demo_trace.py
python3 tools/residual_table.py
python3 tools/ringing_tower.py --out t.gcode && python3 tools/ringing_tower.py --validate t.gcode
python3 tools/ringing_analyzer.py docs/synth_54hz.png --speed 120 --mm-per-px 0.05 --roi 40,60,440,180 --label T0
python3 -m unittest discover -s tests
```
