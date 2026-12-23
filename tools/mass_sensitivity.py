#!/usr/bin/env python3
"""How much does the moving mass have to change to move the resonance?

Physics, not a measurement: for a mass-spring system  f = 1/(2*pi) * sqrt(k/m),
so a moving mass that drops from m to m' raises the resonance by

        f' = f * sqrt(m / m').

The U1 carriage carries one toolhead at a time.  During a tool change the
carriage travels with no toolhead (after parking the old one, before picking
the new one), so the moving mass drops by the toolhead's share s of
(carriage + toolhead):

        f_swap = f * 1 / sqrt(1 - s).

This script shows the frequency a swap move would have, and what the stock
shaper (mzv, 54.0 Hz X / 47.5 Hz Y, damping 0.1) leaves of it.  Use it to judge
the two claims:

  * toolhead-to-toolhead differences are small: a 5 g difference on a ~300 g
    head is s ~ 1.5% of moving mass -> 1/sqrt(1 - 0.015) - 1 = +0.76% of
    frequency (0.4% would need s ~ 0.8%);
  * the empty-carriage swap move is the larger effect IN THIS MODEL (if the head
    is a meaningful share of the moving mass).  No wall is printed while the
    carriage is empty, so the module does not try to shape that phase and the
    model is not a measurement of print quality.

The percentages come from tools/residual_table.py (Klipper's own shaper math).

    python3 tools/mass_sensitivity.py
    python3 tools/mass_sensitivity.py --json
"""

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import residual_table  # noqa: E402

STOCK_X = residual_table.STOCK_X
STOCK_Y = residual_table.STOCK_Y


def freq_after_removing(freq, share):
    """Resonance after removing a mass that was `share` of the moving mass."""
    if not (0.0 <= share < 1.0):
        raise ValueError('share must be in [0, 1)')
    return freq / math.sqrt(1.0 - share)


def build(shares=(0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35)):
    rows = []
    for s in shares:
        fx = freq_after_removing(STOCK_X[1], s)
        fy = freq_after_removing(STOCK_Y[1], s)
        rx = 100.0 * residual_table.response_for(STOCK_X[0], STOCK_X[1], STOCK_X[2], fx)
        ry = 100.0 * residual_table.response_for(STOCK_Y[0], STOCK_Y[1], STOCK_Y[2], fy)
        rows.append({
            'toolhead_share': s,
            'x_hz': round(fx, 2),
            'y_hz': round(fy, 2),
            'shift_pct_x': round(100.0 * (fx / STOCK_X[1] - 1.0), 2),
            'shift_pct_y': round(100.0 * (fy / STOCK_Y[1] - 1.0), 2),
            'stock_residual_pct_x': round(rx, 2),
            'stock_residual_pct_y': round(ry, 2),
            'stock_residual_pct_worse': round(max(rx, ry), 2),
        })
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    rows = build()
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print('Stock shaper: X mzv %.1f Hz, Y mzv %.1f Hz, damping %.2f\n'
          % (STOCK_X[1], STOCK_Y[1], STOCK_X[2]))
    print('| Toolhead share of moving mass | Swap X freq | Swap Y freq | Shift '
          '| Stock residual X | Stock residual Y | Worse |')
    print('|---|---|---|---|---|---|---|')
    for r in rows:
        print('| %d%% | %.1f Hz | %.1f Hz | +%.1f%% | %.1f%% | %.1f%% | **%.1f%%** |' % (
            round(100 * r['toolhead_share']), r['x_hz'], r['y_hz'], r['shift_pct_x'],
            r['stock_residual_pct_x'], r['stock_residual_pct_y'], r['stock_residual_pct_worse']))
    print('\nRead: toolhead-to-toolhead differences are small (a 5 g difference on a ~300 g head '
          'is ~1.5% of moving mass -> 1/sqrt(1 - 0.015) - 1 = +0.76% of frequency). The '
          'empty-carriage swap is the larger effect in this model, but no wall is printed during '
          'a swap - the module does not shape that phase and this is an estimate, not a print '
          'measurement. Whether a swap matters at all depends on the toolhead share: weigh the '
          'carriage and a toolhead to replace the estimate with two numbers.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
