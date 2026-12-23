#!/usr/bin/env python3
"""Residual vibration of the stock U1 input shaper on a detuned toolhead.

Uses the shaper impulse responses from firmware_refs/shaper_defs.py (vendored
from Snapmaker/u1-klipper, GPL-3.0) and the frequency-response formula from
klippy/extras/shaper_calibrate.py::_estimate_shaper:

    V(f) = sqrt(S(f)^2 + C(f)^2) / sum(A)
    W_i  = A_i * exp(-damping * omega * (T_last - T_i))
    S    = sum W_i * sin(omega_d * T_i)
    C    = sum W_i * cos(omega_d * T_i)

V(f) is the vibration left after shaping, relative to the unshaped vibration
(V = 1.0 = no reduction, V = 0 = fully cancelled).  It is what Klipper's own
SHAPER_CALIBRATE scores, so the numbers below are comparable to a real
calibration report.

Usage:
    python3 tools/residual_table.py                # markdown tables
    python3 tools/residual_table.py --json         # machine-readable
"""

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'firmware_refs'))

import shaper_defs  # noqa: E402

# Stock U1 firmware defaults: klippy/extras/input_shaper.py:13-24
STOCK_X = ('mzv', 54.0, 0.1)
STOCK_Y = ('mzv', 47.5, 0.1)

SHAPERS = {s.name: s.init_func for s in shaper_defs.INPUT_SHAPERS}


def shaper_response(shaper, damping_ratio, freq):
    """Residual vibration (0..1) at `freq` Hz for shaper=(A, T). Mirrors Klipper."""
    A, T = shaper
    if not A:
        return 1.0
    inv = 1.0 / sum(A)
    omega = 2.0 * math.pi * freq
    damping = damping_ratio * omega
    omega_d = omega * math.sqrt(1.0 - damping_ratio ** 2)
    last = T[-1]
    s = c = 0.0
    for a, t in zip(A, T):
        w = a * math.exp(-damping * (last - t))
        s += w * math.sin(omega_d * t)
        c += w * math.cos(omega_d * t)
    return math.sqrt(s * s + c * c) * inv


def response_for(shaper_type, shaper_freq, damping_ratio, true_freq):
    A, T = SHAPERS[shaper_type](shaper_freq, damping_ratio)
    return shaper_response((A, T), damping_ratio, true_freq)


def build(freqs):
    rows = []
    for f in freqs:
        stock = max(response_for(STOCK_X[0], STOCK_X[1], STOCK_X[2], f),
                    response_for(STOCK_Y[0], STOCK_Y[1], STOCK_Y[2], f))
        tuned = response_for('mzv', f, 0.1, f)
        ei = max(response_for('ei', STOCK_X[1], STOCK_X[2], f),
                 response_for('ei', STOCK_Y[1], STOCK_Y[2], f))
        ei2 = max(response_for('2hump_ei', STOCK_X[1], STOCK_X[2], f),
                  response_for('2hump_ei', STOCK_Y[1], STOCK_Y[2], f))
        rows.append({
            'true_freq': f,
            'stock_mzv': round(100 * stock, 2),
            'tuned_mzv': round(100 * tuned, 2),
            'ei_at_stock_freq': round(100 * ei, 2),
            'ei2_at_stock_freq': round(100 * ei2, 2),
            'stock_x_only': round(100 * response_for(STOCK_X[0], STOCK_X[1], STOCK_X[2], f), 2),
            'stock_y_only': round(100 * response_for(STOCK_Y[0], STOCK_Y[1], STOCK_Y[2], f), 2),
        })
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--freqs', default='44,46,48,50,52,54,56,58,60,62,64',
                    help='comma-separated true resonance frequencies in Hz')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        freqs = [float(x) for x in args.freqs.split(',') if x.strip()]
    except ValueError:
        print('error: --freqs takes comma-separated numbers, e.g. 44,46,54', file=sys.stderr)
        return 2
    if not freqs:
        print('error: --freqs needs at least one frequency (e.g. 44,46,54)', file=sys.stderr)
        return 2
    rows = build(freqs)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print('Stock U1 shaper: X %s %.1f Hz, Y %s %.1f Hz, damping %.2f (input_shaper.py:13-24)\n'
          % (STOCK_X[0], STOCK_X[1], STOCK_Y[0], STOCK_Y[1], STOCK_X[2]))
    print('| Toolhead resonance | Stock shaper (worse axis) | Shaper tuned to that head | '
          'ei at stock freq | 2hump_ei at stock freq |')
    print('|---|---|---|---|---|')
    for r in rows:
        print('| %g Hz | **%.1f%%** | %.1f%% | %.1f%% | %.1f%% |' % (
            r['true_freq'], r['stock_mzv'], r['tuned_mzv'],
            r['ei_at_stock_freq'], r['ei2_at_stock_freq']))
    worst = max(rows, key=lambda r: r['stock_mzv'])
    print('\nWorst case in this range: a head at %g Hz keeps %.1f%% of its vibration under the stock shaper.'
          % (worst['true_freq'], worst['stock_mzv']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
