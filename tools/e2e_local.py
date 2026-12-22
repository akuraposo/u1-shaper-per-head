#!/usr/bin/env python3
"""Local end-to-end run of the whole workflow - no printer, no Klipper install.

  1. generate the four-tower ringing G-code and validate it
  2. simulate the file (filament, layers, footprint check)
  3. make a synthetic ringing photo per toolhead at a known frequency
  4. analyze each photo -> Hz
  5. store that Hz per head with SET_HEAD_SHAPER
  6. drive the REAL InputShaper class (firmware_refs/input_shaper.py) through a
     T0..T3 sequence and read back the live shaper on each tool change

    python3 tools/e2e_local.py
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import gcode_stats  # noqa: E402
import make_synthetic_ringing  # noqa: E402
import ringing_analyzer  # noqa: E402
import ringing_tower  # noqa: E402
import test_real_class as real  # noqa: E402

TRUTH_X = {0: 54.0, 1: 58.0, 2: 51.0, 3: 59.5}
TRUTH_Y = {0: 47.5, 1: 51.0, 2: 45.0, 3: 52.0}
ROI = [40, 60, 440, 180]
SPEED = 120.0
MM_PER_PX = 0.05


def run(verbose=True):
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'shaper_per_head.json')

        # 1-2: tower file
        text = ringing_tower.generate()
        problems = ringing_tower.validate(text)
        stats = gcode_stats.simulate(text)
        out['tower_problems'] = problems
        out['tower_grams'] = stats['total_grams']
        out['tower_outside'] = stats['extrusions_outside_footprint']

        # 3-4: synthetic photo -> analyzer per head, one wall face per axis
        measured = {}
        for head in TRUTH_X:
            res_x = ringing_analyzer.analyze_roi(
                make_synthetic_ringing.make(TRUTH_X[head], speed=SPEED, mm_per_px=MM_PER_PX, seed=20 + head),
                ROI, SPEED, mm_per_px=MM_PER_PX)
            res_x['recommend'] = ringing_analyzer.recommend(res_x['freq_hz'])
            res_y = ringing_analyzer.analyze_roi(
                make_synthetic_ringing.make(TRUTH_Y[head], speed=SPEED, mm_per_px=MM_PER_PX, seed=40 + head),
                ROI, SPEED, mm_per_px=MM_PER_PX)
            res_y['recommend'] = ringing_analyzer.recommend(res_y['freq_hz'])
            measured[head] = {'x': res_x, 'y': res_y}
        out['measured'] = {h: (r['x']['freq_hz'], r['y']['freq_hz']) for h, r in measured.items()}
        out['reliable'] = all(r['x']['reliable'] and r['y']['reliable'] for r in measured.values())

        # 5: store with the analyzer's numbers (one axis at a time)
        h = real.RealClassHarness(path)   # real InputShaper, no JSON yet -> stock
        for head, res in measured.items():
            h.gcode.commands['SET_HEAD_SHAPER'](real.Cmd(
                HEAD=str(head),
                SHAPER_TYPE_X=res['x']['recommend']['type'],
                SHAPER_FREQ_X=str(res['x']['recommend']['freq']),
                SHAPER_TYPE_Y=res['y']['recommend']['type'],
                SHAPER_FREQ_Y=str(res['y']['recommend']['freq'])))

        # 6: a print-like sequence
        trace = []
        for head in (0, 1, 2, 3, 2, 0):
            h.activate(head)
            live = h.live()
            trace.append((head, live['x'], live['y']))
        out['trace'] = trace
        out['saved_files'] = len(h.printer.saved_files)
        out['stored_heads'] = sorted(h.module.heads)
        out['stored'] = {k: (v['x']['freq'], v['y']['freq']) for k, v in sorted(h.module.heads.items())}
        out['ffi_impulses'] = len(h.ffi_lib.calls)
        out['stock_after'] = h.module.global_params

    if verbose:
        print('tower: %d problem(s), %.3f g, %d extrusions outside footprint'
              % (len(out['tower_problems']), out['tower_grams'], out['tower_outside']))
        print('photos -> analyzer (truth x %s)' % (TRUTH_X,))
        print('                    (truth y %s)' % (TRUTH_Y,))
        print('measured: %s' % (out['measured'],))
        print('stored per head: %s' % out['stored'])
        print('%-6s %-16s %-16s' % ('change', 'live x', 'live y'))
        for head, x, y in out['trace']:
            print('%-6s %-16s %-16s' % ('T%d' % head, x, y))
        print('writes to the global input_shaper.json: %d' % out['saved_files'])
        print('FFI impulse updates: %d' % out['ffi_impulses'])
    return out


def main():
    run(verbose=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
