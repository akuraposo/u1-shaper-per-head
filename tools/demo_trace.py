#!/usr/bin/env python3
"""Show what u1_head_shaper.py does across a four-toolhead print.

Runs the module against the fake printer used by the test suite (no Klipper, no
printer) with the example JSON, switches T0..T3 a few times and prints the live
shaper after every tool change.

    python3 tools/demo_trace.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import test_head_shaper as harness  # noqa: E402

EXAMPLE = os.path.join(ROOT, 'examples', 'shaper_per_head.example.json')


def main():
    h = harness.Harness(EXAMPLE)
    print('stock shaper  :', h.ish.live())
    print('stored heads  :', sorted(h.module.heads))
    print()
    print('%-10s %-14s %-14s %s' % ('command', 'active head', 'live x', 'live y'))
    sequence = ['T0', 'T1', 'T2', 'T3', 'T2', 'T1', 'T0']
    for cmd in sequence:
        h.activate(int(cmd[1:]))
        live = h.ish.live()
        print('%-10s %-14s %-14s %s' % (cmd, 'T%d' % h.module.active, live['x'], live['y']))
    print()
    print('_save_input_shaper_params() calls:', h.ish.save_calls)
    print('_update_input_shaping() calls    :', h.ish.update_calls)
    print('applied head at the end          :', h.module.applied)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
