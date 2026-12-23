#!/usr/bin/env python3
"""Check that the firmware files vendored in firmware_refs/ still match the U1's
firmware - the printer's own copy, or Snapmaker/u1-klipper on GitHub.

The contract tests in tests/ only read the vendored copy (the repo has to work
offline), so they cannot see that a firmware update changed the code the module
depends on.  This script is the check that does:

    python3 tools/firmware_sync.py --dir /home/lava/klipper   # on the printer (SSH)
    python3 tools/firmware_sync.py --fetch                    # from GitHub main
    python3 tools/firmware_sync.py                            # just verify the vendored files

It also runs the "grep -c SHAPER extruder.py" claim that FIRMWARE_EVIDENCE.md
quotes, on the full vendored extruder_excerpt.txt (the whole 2309-line file).

Exit code 0 = everything matches, 1 = a file differs, 2 = could not check.
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FWD = os.path.join(ROOT, 'firmware_refs')
MANIFEST = os.path.join(FWD, 'VENDORED.sha256')
GITHUB = 'https://raw.githubusercontent.com/Snapmaker/u1-klipper/main/'
# vendored name -> path inside Snapmaker/u1-klipper
FILES = {
    'input_shaper.py': 'klippy/extras/input_shaper.py',
    'shaper_defs.py': 'klippy/extras/shaper_defs.py',
    # the whole extruder.py is vendored under this name (2309 lines)
    'extruder_excerpt.txt': 'klippy/kinematics/extruder.py',
}
# the lines FIRMWARE_EVIDENCE.md cites, with the text each line must contain
CITED = {
    'extruder_excerpt.txt': {
        449: 'self.extruder_index = extruder_num',
        600: 'register_command("M104"',
        601: 'register_command("M109"',
        1283: 'def cmd_M104',
        1292: 'def cmd_M109',
        1315: 'flush_step_generation',
        1317: 'extruder:activate_extruder',
        1817: 'extruder:activate_extruder',
    },
}
# cited RANGES: (file, first line, last line, substring that must be inside)
RANGES = [
    ('input_shaper.py', 13, 24, 'DEFAULT_SHAPER_CONFIG'),
    ('input_shaper.py', 13, 24, "'freq': 54"),
    ('input_shaper.py', 13, 24, "'freq': 47.5"),
    ('input_shaper.py', 52, 54, 'get_none_shaper'),
    ('input_shaper.py', 154, 164, 'def _save_input_shaper_params'),
    ('input_shaper.py', 218, 223, 'self._save_input_shaper_params()'),
]


def sha256(data):
    # line endings differ between a Windows checkout and GitHub, so hash the
    # LF-normalised bytes
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def read_bytes(path):
    with open(path, 'rb') as fh:
        return fh.read()


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'u1-shaper-per-head firmware_sync'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--dir', help='a klippy tree on disk (e.g. /home/lava/klipper on the printer)')
    ap.add_argument('--fetch', action='store_true', help='fetch from Snapmaker/u1-klipper main')
    ap.add_argument('--update-manifest', action='store_true',
                    help='write firmware_refs/VENDORED.sha256 from the vendored files')
    args = ap.parse_args(argv)

    vendored = {}
    for name in FILES:
        path = os.path.join(FWD, name)
        if not os.path.exists(path):
            print('missing vendored file: %s' % path, file=sys.stderr)
            return 2
        vendored[name] = read_bytes(path)
    hashes = {name: sha256(data) for name, data in vendored.items()}

    if args.update_manifest:
        with open(MANIFEST, 'w', encoding='utf-8', newline='\n') as fh:
            for name in sorted(hashes):
                fh.write('%s  %s\n' % (hashes[name], name))
        print('wrote %s' % MANIFEST)
        return 0

    manifest = {}
    if os.path.exists(MANIFEST):
        with open(MANIFEST, encoding='utf-8') as fh:
            for line in fh:
                parts = line.split()
                if len(parts) == 2:
                    manifest[parts[1]] = parts[0]
    ok = True
    for name in sorted(hashes):
        want = manifest.get(name)
        state = 'unrecorded (run --update-manifest)' if want is None else (
            'OK' if want == hashes[name] else 'CHANGED vs manifest')
        if want != hashes[name]:
            ok = False
        print('vendored %-20s %s  %s' % (name, hashes[name][:16], state))

    # the cited line numbers, checked against the vendored text
    decoded = {name: data.decode('utf-8', errors='replace').splitlines()
               for name, data in vendored.items()}
    for name, wanted in CITED.items():
        lines = decoded[name]
        for ln in sorted(wanted):
            text = lines[ln - 1].strip() if ln <= len(lines) else '<beyond end of file>'
            good = wanted[ln] in text
            ok = ok and good
            print('  %s:%d  %-4s %s' % (name, ln, 'ok' if good else 'MISMATCH', text[:80]))
    for name, first, last, needle in RANGES:
        chunk = '\n'.join(decoded[name][first - 1:last])
        good = needle in chunk
        ok = ok and good
        print('  %s:%d-%d  %-4s %r' % (name, first, last, 'ok' if good else 'MISMATCH', needle))
    ext = decoded['extruder_excerpt.txt']
    shaper_hits = sum(1 for l in ext if 'SHAPER' in l)
    print('grep -c SHAPER firmware_refs/extruder_excerpt.txt -> %d' % shaper_hits)
    if shaper_hits != 0:
        ok = False

    if not (args.dir or args.fetch):
        print('vendored files only (pass --dir or --fetch to compare with a firmware tree)')
        return 0 if ok else 1

    tree = os.path.expanduser(args.dir) if args.dir else None
    for name, rel in sorted(FILES.items()):
        try:
            if args.fetch:
                other = fetch(GITHUB + rel)
            else:
                other = read_bytes(os.path.join(tree, rel))
        except Exception as exc:
            print('cannot read %s: %s' % (rel, exc), file=sys.stderr)
            return 2
        same = sha256(other) == hashes[name]
        print('%-20s vs %s: %s' % (name, 'GitHub main' if args.fetch else rel, 'same' if same else 'DIFFERENT'))
        ok = ok and same
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
