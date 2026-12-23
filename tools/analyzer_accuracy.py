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


def _blur(rows, k=2):
    """Horizontal box blur of radius k (5 px wide for k=2) - a soft photo."""
    out = []
    for row in rows:
        n = len(row)
        out.append([sum(row[max(0, i - k):min(n, i + k + 1)]) // (min(n, i + k + 1) - max(0, i - k))
                    for i in range(n)])
    return out


def _squeeze(rows, k):
    """Resample columns by k (0.8 = the wall photographed at an angle, 20% narrower)."""
    out = []
    for row in rows:
        w = len(row)
        nr = []
        for x in range(int(w * k)):
            src = x / k
            i = int(src)
            f = src - i
            nr.append(int(round(row[i] * (1.0 - f) + row[min(i + 1, w - 1)] * f)))
        out.append(nr)
    return out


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

    # What a real photo does to the number: blur and a wrong scale.
    truth = 54.0
    print('\nstress on %.1f Hz (seed 5):' % truth)
    rows = make_synthetic_ringing.make(truth, speed=SPEED, mm_per_px=MM_PER_PX, seed=5)
    res = ringing_analyzer.analyze_roi(_blur(rows), ROI, SPEED, mm_per_px=MM_PER_PX)
    print('  5 px horizontal blur                        -> %.2f Hz (%+.2f%%)'
          % (res['freq_hz'], 100.0 * (res['freq_hz'] - truth) / truth))
    sq = _squeeze(rows, 0.8)
    roi_sq = [int(v * 0.8) for v in ROI]
    res = ringing_analyzer.analyze_roi(sq, roi_sq, SPEED, mm_per_px=MM_PER_PX)
    print('  0.8x squeeze, scale left at %.3f mm/px    -> %.2f Hz (%+.2f%%)'
          % (MM_PER_PX, res['freq_hz'], 100.0 * (res['freq_hz'] - truth) / truth))
    res = ringing_analyzer.analyze_roi(sq, roi_sq, SPEED, mm_per_px=MM_PER_PX / 0.8)
    print('  0.8x squeeze, scale corrected to %.4f    -> %.2f Hz (%+.2f%%)'
          % (MM_PER_PX / 0.8, res['freq_hz'], 100.0 * (res['freq_hz'] - truth) / truth))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
