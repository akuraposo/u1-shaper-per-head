#!/usr/bin/env python3
"""Estimate a toolhead's ringing frequency from a photo of its ringing tower.

How it works
------------
A ringing tower is printed at a known speed `v` (mm/s).  After every corner the
toolhead oscillates at its resonance frequency `f` and leaves a ripple on the
wall whose wavelength is

        lambda = v / f        ->        f = v / lambda

The photo is converted to grayscale, the wall face is reduced to a 1-D brightness
profile along the print direction, the profile is detrended and its
autocorrelation gives the ripple period in pixels.  With the photo scale
(mm per pixel) the period becomes lambda, and lambda becomes f.

No third-party packages: PNG (8-bit gray / RGB / RGBA, non-interlaced), PGM and
PPM are decoded with the standard library only.

Usage
-----
    python3 tools/ringing_analyzer.py photo.png --speed 120 --mm-per-px 0.05
    python3 tools/ringing_analyzer.py photo.png --speed 120 --mm-per-px 0.05 \
            --roi 40,60,200,180 --label T0
    python3 tools/ringing_analyzer.py photo.png --speed 120 --roi-mm 50 --roi 0,0,400,300
    python3 tools/ringing_analyzer.py photo.png --speed 120 --mm-per-px 0.05 --json

The scale (mm per pixel) is the one number the photo cannot give you by itself:
put a ruler or a caliper across the 12 mm tower wall in the same shot, or pass
--roi-mm (the real width in mm of the ROI you drew).

Notes
-----
* The ripple must run along the image x axis: photograph each wall face straight
  on, and rotate the photo so the ripple is left-to-right.  An angled shot
  compresses the wavelength (a 0.8x squeeze read 67.6 Hz for a 54 Hz ripple).
* The period is the FIRST autocorrelation peak that is at least half as strong
  as the strongest one - the fundamental, not its harmonic.
* The ROI has to hold at least 3 ripple periods; a narrower strip is reported
  unreliable instead of returning a confident wrong number.
* --json prints one object for a single --roi and a list when several are given.
"""

import argparse
import json
import struct
import sys
import zlib

# --------------------------------------------------------------------------- #
# image readers (stdlib only)
# --------------------------------------------------------------------------- #


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not a PNG file')
    pos = 8
    width = height = bit_depth = color_type = interlace = None
    idat = []
    while pos < len(data):
        length, ctype = struct.unpack('>I4s', data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b'IHDR':
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack('>IIBBBBB', chunk)
        elif ctype == b'IDAT':
            idat.append(chunk)
        elif ctype == b'IEND':
            break
    if bit_depth != 8:
        raise ValueError('only 8-bit PNG is supported (got %s-bit)' % bit_depth)
    if interlace != 0:
        raise ValueError('interlaced PNG is not supported - re-save without interlacing')
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise ValueError('unsupported PNG color type %s' % color_type)
    raw = zlib.decompress(b''.join(idat))
    stride = width * channels
    rows = []
    prev = bytearray(stride)
    off = 0
    for _y in range(height):
        ftype = raw[off]
        off += 1
        line = bytearray(raw[off:off + stride])
        off += stride
        if ftype == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                up = prev[i]
                upleft = prev[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, up, upleft)) & 0xFF
        elif ftype != 0:
            raise ValueError('bad PNG filter %s' % ftype)
        rows.append(line)
        prev = line
    gray = []
    for line in rows:
        if channels == 1:
            gray.append(list(line))
        elif channels == 2:
            gray.append(list(line[0::2]))
        else:
            g = []
            for x in range(width):
                base = x * channels
                r, gg, b = line[base], line[base + 1], line[base + 2]
                g.append((r * 299 + gg * 587 + b * 114) // 1000)
            gray.append(g)
    return width, height, gray


def read_pnm(data):
    if data[:2] not in (b'P5', b'P6'):
        raise ValueError('not a P5/P6 PNM file')
    channels = 1 if data[:2] == b'P5' else 3
    tokens = []
    pos = 2
    while len(tokens) < 3:
        while pos < len(data) and data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b'#':
            while pos < len(data) and data[pos:pos + 1] != b'\n':
                pos += 1
            continue
        start = pos
        while pos < len(data) and not data[pos:pos + 1].isspace():
            pos += 1
        tokens.append(int(data[start:pos]))
    width, height, maxval = tokens
    if maxval > 255:
        raise ValueError('16-bit PNM is not supported')
    # the header ends with one whitespace byte per spec, but writers emit CRLF
    # or padded spaces.  Skip exactly the gap so the raster stays aligned.
    expected = width * height * channels
    gap = len(data) - pos - expected
    if gap < 1 or data[pos:pos + gap].strip(b' \t\r\n') != b'':
        raise ValueError('PNM raster does not line up with its header '
                         '(%d bytes of data for %d expected)' % (len(data) - pos, expected))
    pos += gap
    gray = []
    for y in range(height):
        row = data[pos + y * width * channels: pos + (y + 1) * width * channels]
        if channels == 1:
            gray.append(list(row))
        else:
            gray.append([(row[x * 3] * 299 + row[x * 3 + 1] * 587 + row[x * 3 + 2] * 114) // 1000
                         for x in range(width)])
    return width, height, gray


def read_image(path):
    with open(path, 'rb') as fh:
        data = fh.read()
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return read_png(data)
    if data[:2] in (b'P5', b'P6'):
        return read_pnm(data)
    raise ValueError('unsupported image format (use PNG, PGM or PPM)')


# --------------------------------------------------------------------------- #
# signal
# --------------------------------------------------------------------------- #

def column_profile(gray, roi):
    x0, y0, x1, y1 = roi
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(len(gray[0]), x1), min(len(gray), y1)
    if x1 - x0 < 16 or y1 - y0 < 4:
        raise ValueError('ROI too small: need at least 16 px wide and 4 px tall')
    n = x1 - x0
    profile = [0.0] * n
    for y in range(y0, y1):
        row = gray[y]
        for i in range(n):
            profile[i] += row[x0 + i]
    return [v / (y1 - y0) for v in profile]


def _linear_detrend(sig):
    """Remove offset and slope (least squares) so uneven lighting cannot bias the period."""
    n = len(sig)
    xm = (n - 1) / 2.0
    ym = sum(sig) / n
    sxx = sum((i - xm) ** 2 for i in range(n))
    sxy = sum((i - xm) * (sig[i] - ym) for i in range(n))
    slope = sxy / sxx if sxx else 0.0
    return [sig[i] - (ym + slope * (i - xm)) for i in range(n)]


def detrend(sig, window=None):
    """Linear detrend, then subtract a moving average (default window n/6).

    The moving average removes slow lighting drift.  Its window must be wider
    than the ripple it is supposed to preserve: `period_from_profile` passes a
    window of ~1.5 ripple periods (second pass).  The n/6 default is only the
    fallback for a profile whose period is not known yet.
    """
    sig = _linear_detrend(sig)
    n = len(sig)
    if window is None:
        window = max(5, n // 6)
    window = int(window)
    if window % 2 == 0:
        window += 1
    window = max(3, min(window, n if n % 2 else n - 1))
    half = window // 2
    out = []
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        out.append(sig[i] - sum(sig[lo:hi]) / (hi - lo))
    return out


def autocorrelation(sig, max_lag):
    n = len(sig)
    energy = sum(v * v for v in sig)
    if energy == 0:
        return [0.0] * (max_lag + 1)
    ac = [1.0]
    for lag in range(1, max_lag + 1):
        total = 0.0
        for i in range(n - lag):
            total += sig[i] * sig[i + lag]
        ac.append(total / energy)
    return ac


def _pick_period(sig, max_lag):
    """(period_px, confidence, found_a_peak) from a detrended signal.

    The period is the FIRST autocorrelation peak that is at least half as strong
    as the strongest one (the fundamental, not a harmonic of it).  When the
    window holds no local peak at all, the best sample is returned but flagged
    `found_a_peak=False` - the caller must not trust it.  (On a 120 px ROI the
    44 px ripple has no peak inside max_lag=40 and the old code returned lag 2
    with confidence 0.93, i.e. 1200 Hz.)
    """
    # one extra lag so a peak AT max_lag can be confirmed against its right slope
    ac = autocorrelation(sig, max_lag + 1)
    peaks = []
    for lag in range(2, max_lag + 1):
        if ac[lag] > ac[lag - 1] and ac[lag] >= ac[lag + 1] and ac[lag] > 0.05:
            peaks.append(lag)
    if not peaks:
        best = max(range(2, max_lag + 1), key=lambda l: ac[l])
        return float(best), max(0.0, ac[best]), False
    top = max(ac[p] for p in peaks)
    lag = next(p for p in peaks if ac[p] >= 0.5 * top)
    a, b, c = ac[lag - 1], ac[lag], ac[lag + 1]
    denom = (a - 2 * b + c)
    period = lag + 0.5 * (a - c) / denom if denom else float(lag)
    return period, b, True


def period_from_profile(profile):
    """Return (period_px, confidence) from a 1-D brightness profile.

    Two passes.  A linearly detrended first pass finds a rough period; the
    moving-average window of the second pass is then ~1.5 ripple periods instead
    of n/6 pixels.  With n/6 the window depends on the ROI width, not on the
    ripple: on a 120 px ROI it is 20 px against a 44 px ripple and the moving
    average removes the ripple it should preserve (bias grows to +3% at 160 px).
    """
    n = len(profile)
    if n < 16:
        raise ValueError('profile too short (%d px)' % n)
    max_lag = max(4, n // 3)
    p0, conf0, _peak0 = _pick_period(_linear_detrend(profile), max_lag)
    window = None
    if conf0 >= MIN_CONFIDENCE and p0 > 0:
        window = max(5, min(int(round(1.5 * p0)) | 1, (n // 2) | 1))
    period, conf, found = _pick_period(detrend(profile, window), max_lag)
    if not found:
        return period, 0.0
    return period, conf


MIN_CONFIDENCE = 0.2
MIN_CYCLES = 3.0      # the ROI must hold at least this many ripple periods
FREQ_MIN = 5.0        # klippy/extras/input_shaper.py: shaper_freq_x_min default
FREQ_MAX = 400.0      # u1_head_shaper.py FREQ_MAX


def analyze_roi(gray, roi, speed, mm_per_px=None, roi_mm=None, min_confidence=MIN_CONFIDENCE):
    profile = column_profile(gray, roi)
    period_px, conf = period_from_profile(profile)
    if mm_per_px is None:
        if roi_mm is None:
            raise ValueError('give --mm-per-px or --roi-mm')
        # the ROI's real width is what the user drew, even if part of it hangs
        # over the image edge and got clamped in column_profile
        req_w = abs(roi[2] - roi[0])
        if req_w <= 0:
            raise ValueError('ROI width must be positive')
        mm_per_px = roi_mm / float(req_w)
    if mm_per_px <= 0 or speed <= 0:
        raise ValueError('speed and mm-per-px must be positive')
    wavelength_mm = period_px * mm_per_px
    freq = speed / wavelength_mm
    cycles = len(profile) / period_px if period_px > 0 else 0.0
    reasons = []
    if conf < min_confidence:
        reasons.append('confidence %.2f below %.2f' % (conf, min_confidence))
    if period_px <= 0 or cycles < MIN_CYCLES:
        reasons.append('only %d ripple cycles in the ROI (need at least %d) - widen the strip'
                       % (int(cycles), int(MIN_CYCLES)))
    if not (FREQ_MIN <= freq <= FREQ_MAX):
        reasons.append('%.1f Hz is outside the plausible %g..%g Hz range' % (freq, FREQ_MIN, FREQ_MAX))
    return {
        'freq_hz': round(freq, 2),
        'period_px': round(period_px, 2),
        'wavelength_mm': round(wavelength_mm, 3),
        'confidence': round(conf, 3),
        'reliable': not reasons,
        'reason': '; '.join(reasons),
        'cycles': round(cycles, 1),
        'profile_len': len(profile),
        'mm_per_px': round(mm_per_px, 4),
    }


STOCK_SHAPER = {'X': 54.0, 'Y': 47.5}  # input_shaper.py:13-24


def recommend(freq_hz):
    """Simple shaper suggestion for a measured frequency (Klipper naming).

    A measurement inside 2% of the stock shaper gets a note saying the stock
    setting already covers that head - the tool should be able to say "do
    nothing" (see README, boundary conditions).
    """
    f = round(float(freq_hz), 1)
    if not (FREQ_MIN <= f <= FREQ_MAX):
        return None  # outside anything a Klipper shaper can be told
    note = ('mzv keeps smoothing low; if surface finish still shows ringing, try '
            'ei at the same frequency (more robust to a +-10% frequency error).')
    for axis in sorted(STOCK_SHAPER):
        stock = STOCK_SHAPER[axis]
        if abs(f - stock) <= 0.02 * stock:
            note = ('within 2%% of the stock shaper (%s %.1f Hz) - keeping the stock '
                    'shaper is fine; store this only if a before/after print shows a '
                    'difference. ' % (axis, stock)) + note
            break
    return {'type': 'mzv', 'freq': f, 'note': note}


def parse_roi(text):
    parts = [int(float(v)) for v in text.split(',')]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError('ROI must be x0,y0,x1,y1')
    return parts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('image')
    ap.add_argument('--speed', type=float, default=120.0, help='print speed of the tower wall in mm/s')
    ap.add_argument('--mm-per-px', type=float, default=None, help='photo scale')
    ap.add_argument('--roi-mm', type=float, default=None, help='real width of the ROI in mm')
    ap.add_argument('--roi', type=parse_roi, action='append', default=None,
                    help='x0,y0,x1,y1 in pixels (repeatable)')
    ap.add_argument('--label', action='append', default=None, help='label per --roi, e.g. T0')
    ap.add_argument('--min-confidence', type=float, default=MIN_CONFIDENCE,
                    help='below this autocorrelation peak the result is flagged unreliable (default 0.2)')
    ap.add_argument('--json', action='store_true',
                    help='machine-readable: one object for a single --roi, a list for several')
    args = ap.parse_args(argv)
    if args.mm_per_px is not None and args.roi_mm is not None:
        ap.error('give either --mm-per-px or --roi-mm, not both')
    if not (0.0 <= args.min_confidence <= 1.0):
        ap.error('--min-confidence must be between 0 and 1')
    try:
        w, h, gray = read_image(args.image)
    except (OSError, ValueError, IndexError, struct.error, zlib.error) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    rois = args.roi or [[0, 0, w, h]]
    labels = args.label or ['roi%d' % i for i in range(len(rois))]
    if len(labels) != len(rois):
        ap.error('--label needs one value per --roi (%d labels, %d ROIs)' % (len(labels), len(rois)))
    out = []
    for label, roi in zip(labels, rois):
        try:
            res = analyze_roi(gray, roi, args.speed, args.mm_per_px, args.roi_mm, args.min_confidence)
        except (ValueError, ZeroDivisionError) as exc:
            print('error: %s' % exc, file=sys.stderr)
            return 2
        res['label'] = label
        res['roi'] = roi
        # no shaper suggestion for a reading the tool itself calls unreliable
        res['recommend'] = recommend(res['freq_hz']) if res['reliable'] else None
        out.append(res)
    if args.json:
        print(json.dumps(out if len(out) > 1 else out[0], indent=2))
    else:
        for r in out:
            if r['reliable']:
                print('%s: %.2f Hz  (ripple %.2f px = %.3f mm at %.1f mm/s, confidence %.2f) -> %s %.1f Hz'
                      % (r['label'], r['freq_hz'], r['period_px'], r['wavelength_mm'], args.speed,
                         r['confidence'], r['recommend']['type'], r['recommend']['freq']))
            else:
                print('%s: %.2f Hz  (ripple %.2f px = %.3f mm at %.1f mm/s, confidence %.2f)  '
                      '[unreliable: no recommendation, do not store this value - %s]'
                      % (r['label'], r['freq_hz'], r['period_px'], r['wavelength_mm'], args.speed,
                         r['confidence'], r.get('reason') or 'no clear ripple found'))
    return 0 if all(r['reliable'] for r in out) else 2


if __name__ == '__main__':
    sys.exit(main())
