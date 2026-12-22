#!/usr/bin/env python3
"""Accuracy sweep for tools/ringing_analyzer.py on synthetic ringing photos.

For each frequency the synthetic photo is built with tools/make_synthetic_ringing.py
(known wavelength, sensor noise, lighting gradient) and analyzed.  Prints the
recovered frequency and the error, which is what the README quotes.

    python3 tools/analyzer_accuracy.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import make_synthetic_ringing  # noqa: E402
import ringing_analyzer  # noqa: E402

FREQS = [44.0, 47.5, 51.0, 54.0, 58.0, 61.0, 64.0]
SPEED = 120.0
MM_PER_PX = 0.05
ROI = [40, 60, 440, 180]


def main():
    print('speed %.0f mm/s, %.3f mm/px, ROI %s, gaussian noise sigma=6 (0-255)' % (SPEED, MM_PER_PX, ROI))
    print('| true Hz | recovered Hz | error | ripple px | confidence |')
    print('|---|---|---|---|---|')
    worst = 0.0
    for i, f in enumerate(FREQS):
        rows = make_synthetic_ringing.make(f, speed=SPEED, mm_per_px=MM_PER_PX, seed=10 + i)
        gray = rows
        res = ringing_analyzer.analyze_roi(gray, ROI, SPEED, mm_per_px=MM_PER_PX)
        err = 100.0 * (res['freq_hz'] - f) / f
        worst = max(worst, abs(err))
        print('| %g | %.2f | %+.2f%% | %.2f | %.2f |' % (
            f, res['freq_hz'], err, res['period_px'], res['confidence']))
    print('\nworst absolute error: %.2f%%' % worst)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
