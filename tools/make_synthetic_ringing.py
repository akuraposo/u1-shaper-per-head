#!/usr/bin/env python3
"""Make a synthetic photo of a ringing tower wall with a KNOWN frequency.

Used to test tools/ringing_analyzer.py end to end: the image has a ripple of
wavelength lambda = speed / freq drawn at mm_per_px, plus sensor noise and a
lighting gradient, so the analyzer has to do real work.

    python3 tools/make_synthetic_ringing.py --freq 54 --out /tmp/ring_54.png
"""

import argparse
import math
import random
import struct
import sys
import zlib


def write_png_gray(path, width, height, rows):
    def chunk(tag, payload):
        return (struct.pack('>I', len(payload)) + tag + payload
                + struct.pack('>I', zlib.crc32(tag + payload) & 0xFFFFFFFF))
    raw = b''.join(b'\x00' + bytes(row) for row in rows)
    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(raw, 9))
           + chunk(b'IEND', b''))
    with open(path, 'wb') as fh:
        fh.write(png)


def make(freq, speed=120.0, mm_per_px=0.05, width=480, height=240,
         roi=(40, 60, 440, 180), noise=6.0, seed=1, amp=28.0, decay_px=None):
    """Synthetic tower wall.

    decay_px: optional exponential decay of the ripple amplitude along x - what
    a corner-excited ringing wall looks like (the ring starts at the corner and
    dies away), as opposed to the flat-amplitude sine the first version drew.
    """
    if freq <= 0 or speed <= 0 or mm_per_px <= 0:
        raise ValueError('freq, speed and mm_per_px must be positive')
    x0, y0, x1, y1 = roi
    wavelength_px = (speed / freq) / mm_per_px
    rng = random.Random(seed)
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            base = 150.0 + 18.0 * (y / max(1, height - 1))  # lighting gradient
            if x0 <= x < x1 and y0 <= y < y1:
                a = amp
                if decay_px:
                    a = amp * math.exp(-(x - x0) / float(decay_px))
                v = base + a * math.sin(2 * math.pi * (x - x0) / wavelength_px + 0.7)
            else:
                v = base
            v += rng.gauss(0.0, noise)
            row.append(max(0, min(255, int(round(v)))))
        rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--freq', type=float, required=True)
    ap.add_argument('--speed', type=float, default=120.0)
    ap.add_argument('--mm-per-px', type=float, default=0.05)
    ap.add_argument('--out', required=True)
    ap.add_argument('--noise', type=float, default=6.0)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--decay-px', type=float, default=None,
                    help='exponential decay of the ripple amplitude along x (corner-excited wall)')
    args = ap.parse_args(argv)
    try:
        rows = make(args.freq, args.speed, args.mm_per_px, noise=args.noise, seed=args.seed,
                    decay_px=args.decay_px)
    except ValueError as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    write_png_gray(args.out, len(rows[0]), len(rows), rows)
    print('wrote %s: ripple %.2f px (%.3f mm) for %.2f Hz at %.0f mm/s'
          % (args.out, (args.speed / args.freq) / args.mm_per_px,
             args.speed / args.freq, args.freq, args.speed))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
