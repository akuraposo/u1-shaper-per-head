#!/usr/bin/env python3
"""Simulate a U1 G-code file and print what it will actually do.

Checks the ringing tower (or any simple G-code) without a printer:

  * extruding moves inside a tower footprint (extrusion outside = misplaced wall)
  * filament per toolhead: mm of filament, grams at a chosen density
  * both extrusion modes: relative (M83, what the tower uses) and absolute (M82)
  * Z range and number of layers per tower
  * motion time at the F values in the file (accel ignored - lower bound)

    python3 tools/gcode_stats.py examples/ringing_tower_4head.gcode
    python3 tools/gcode_stats.py examples/ringing_tower_4head.gcode --json
"""

import argparse
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ringing_tower  # noqa: E402

_WORD = re.compile(r'([XYZEF])(-?\d+(?:\.\d+)?)')
FILAMENT_D = 1.75
PLA_DENSITY = 1.24  # g/cm3


def simulate(text, filament_d=FILAMENT_D, density=PLA_DENSITY):
    x = y = z = 0.0
    feed = 3000.0
    active = 0
    absolute_e = False
    last_e = {}
    motion_s = 0.0
    moves = ext_moves = 0
    outside = 0
    per_head_e = {}
    zmin, zmax = {}, {}
    layers = {}
    heads = []
    footprints = [(ringing_tower.X0[i], ringing_tower.Y0,
                   ringing_tower.X0[i] + ringing_tower.TOWER, ringing_tower.Y0 + ringing_tower.TOWER)
                  for i in range(ringing_tower.HEAD_COUNT)]
    for raw in text.splitlines():
        line = raw.split(';')[0].strip()
        if not line:
            continue
        parts = line.split()
        cmd = parts[0].upper()
        rest = ' '.join(parts[1:])
        if cmd == 'M82':
            absolute_e = True
            continue
        if cmd == 'M83':
            absolute_e = False
            continue
        if re.fullmatch(r'T\d+', cmd):
            active = int(cmd[1:])
            continue
        if cmd not in ('G0', 'G1'):
            continue
        w = dict((k, float(v)) for k, v in _WORD.findall(rest))
        e_raw = w.get('E')
        if e_raw is None:
            de = 0.0
        elif absolute_e:
            # M82: E is an absolute position per extruder, so extrusion is the delta
            de = e_raw - last_e.get(active, 0.0)
            last_e[active] = e_raw
        else:
            de = e_raw
        nx, ny, nz = w.get('X', x), w.get('Y', y), w.get('Z', z)
        if 'F' in w:
            feed = w['F']
        length = math.sqrt((nx - x) ** 2 + (ny - y) ** 2 + (nz - z) ** 2)
        if length > 0 and feed > 0:
            motion_s += length / (feed / 60.0)
        moves += 1
        if de > 0:
            ext_moves += 1
            per_head_e[active] = per_head_e.get(active, 0.0) + de
            zmin[active] = min(zmin.get(active, nz), nz)
            zmax[active] = max(zmax.get(active, nz), nz)
            layers.setdefault(active, set()).add(round(nz, 3))
            if active >= ringing_tower.HEAD_COUNT:
                outside += 1
            else:
                rx0, ry0, rx1, ry1 = footprints[active]
                if not (rx0 <= nx <= rx1 and ry0 <= ny <= ry1):
                    outside += 1
        x, y, z = nx, ny, nz
    area = math.pi * (filament_d / 2.0) ** 2
    heads_stats = []
    for head in sorted(per_head_e):
        e_mm = per_head_e[head]
        heads_stats.append({
            'head': head,
            'filament_mm': round(e_mm, 2),
            'grams': round(e_mm * area * density / 1000.0, 3),
            'z_min': round(zmin[head], 3),
            'z_max': round(zmax[head], 3),
            'layers': len(layers.get(head, ())),
        })
    return {
        'moves': moves,
        'extruding_moves': ext_moves,
        'extrusions_outside_footprint': outside,
        'heads': heads_stats,
        'total_grams': round(sum(h['grams'] for h in heads_stats), 3),
        'motion_time_s': round(motion_s, 1),
        'motion_time_min': round(motion_s / 60.0, 2),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('gcode')
    ap.add_argument('--density', type=float, default=PLA_DENSITY, help='g/cm3 (PLA 1.24)')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    with open(args.gcode, encoding='utf-8') as fh:
        stats = simulate(fh.read(), density=args.density)
    if args.json:
        print(json.dumps(stats, indent=2))
        return 0
    print('moves: %d (%d extruding), extrusions outside the tower footprint: %d'
          % (stats['moves'], stats['extruding_moves'], stats['extrusions_outside_footprint']))
    print('| head | filament mm | grams | Z range | layers |')
    print('|---|---|---|---|---|')
    for h in stats['heads']:
        print('| T%d | %.2f | %.3f | %.1f..%.1f | %d |' % (
            h['head'], h['filament_mm'], h['grams'], h['z_min'], h['z_max'], h['layers']))
    print('total: %.3f g, motion time ~%.1f s (%.2f min, acceleration ignored)'
          % (stats['total_grams'], stats['motion_time_s'], stats['motion_time_min']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
