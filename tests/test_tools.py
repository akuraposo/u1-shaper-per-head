"""Tests for tools/: residual table, ringing tower generator/validator, analyzer."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'firmware_refs'))

import firmware_sync  # noqa: E402
import gcode_stats  # noqa: E402
import make_synthetic_ringing  # noqa: E402
import mass_sensitivity  # noqa: E402
import residual_table  # noqa: E402
import ringing_analyzer  # noqa: E402
import ringing_tower  # noqa: E402


class ResidualTests(unittest.TestCase):
    def test_stock_shaper_cancels_its_own_frequency(self):
        self.assertLess(residual_table.response_for('mzv', 54.0, 0.1, 54.0), 1e-6)
        self.assertLess(residual_table.response_for('mzv', 47.5, 0.1, 47.5), 1e-6)

    def test_detuned_head_keeps_vibration(self):
        # the numbers the README/RESULTS tables quote are the WORSE of the two
        # axes (rows of residual_table.build), not the X axis alone
        rows = {r['true_freq']: r for r in residual_table.build([44.0, 46.0, 60.0])}
        self.assertAlmostEqual(rows[46.0]['stock_mzv'], 13.5, delta=0.05)
        self.assertAlmostEqual(rows[44.0]['stock_mzv'], 17.4, delta=0.05)
        self.assertAlmostEqual(rows[60.0]['stock_mzv'], 12.0, delta=0.05)
        # and the X axis alone is the smaller number (what the old test compared)
        self.assertAlmostEqual(rows[60.0]['stock_x_only'], 7.1, delta=0.05)
        # a shaper cancels its own design frequency
        self.assertLess(residual_table.response_for('mzv', 54.0, 0.1, 54.0), 1e-6)

    def test_cli_rejects_an_empty_frequency_list(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rc = residual_table.main(['--freqs', ''])
        self.assertEqual(rc, 2)
        self.assertIn('--freqs', buf.getvalue())

    def test_table_rows_are_consistent(self):
        rows = residual_table.build([44.0, 54.0, 64.0])
        self.assertEqual(len(rows), 3)
        self.assertLess(rows[1]['stock_mzv'], 20.0)   # percent, at 54 Hz on the X shaper
        self.assertLess(rows[1]['tuned_mzv'], 0.01)
        worst = max(rows, key=lambda r: r['stock_mzv'])
        self.assertEqual(worst['true_freq'], 44.0)


class RingingTowerTests(unittest.TestCase):
    def test_generated_file_is_valid(self):
        text = ringing_tower.generate()
        self.assertEqual(ringing_tower.validate(text), [])
        self.assertEqual(text.count('; tower T'), 4)
        for t in range(4):
            self.assertIn('\nT%d\n' % t, text)
            self.assertIn('M104 S0 T%d' % t, text)
        self.assertIn('M140 S0', text)

    def test_validator_catches_out_of_bounds_move(self):
        text = ringing_tower.generate().replace('X30.000 Y40.000', 'X300.000 Y40.000', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('outside 0..270' in p for p in problems), problems)

    def test_validator_catches_missing_toolhead(self):
        text = ringing_tower.generate().replace('\nT3\n', '\nT4\n', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('T4' in p for p in problems), problems)

    def test_validator_catches_missing_heater_off(self):
        text = ringing_tower.generate().replace('M104 S0 T2\n', '')
        problems = ringing_tower.validate(text)
        self.assertTrue(any('heater-off for T2' in p for p in problems), problems)

    def test_validator_catches_cold_extrusion(self):
        text = ringing_tower.generate().replace('M109 S210 T1\n', '', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('before M109' in p for p in problems), problems)

    def test_validator_catches_hot_bed(self):
        text = ringing_tower.generate(bed_c=60).replace('M140 S60', 'M140 S130', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('bed 130 C above 100' in p for p in problems), problems)

    def test_validator_catches_hot_nozzle(self):
        text = ringing_tower.generate(nozzle_c=210).replace('M109 S210 T0', 'M109 S320 T0', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('above 300' in p for p in problems), problems)

    def test_generated_file_has_prime_retract_fan_and_corner_velocity(self):
        text = ringing_tower.generate()
        self.assertIn('; prime line', text)
        self.assertIn('; end prime line', text)
        self.assertIn('SET_VELOCITY_LIMIT ACCEL=8000 ACCEL_TO_DECEL=8000 SQUARE_CORNER_VELOCITY=1', text)
        self.assertIn('M106 S255', text)
        self.assertIn('M106 S0', text)
        self.assertEqual(text.count('G1 E-0.8 F2400'), 5)   # prime + one per tower
        self.assertEqual(text.count('G1 E0.8 F2400'), 4)    # one per tower
        # the prime line is in front of the towers, not on a tower footprint
        self.assertLess(text.index('; end prime line'), text.index('; tower T0'))

    def test_shaper_off_emits_disable_and_restore(self):
        text = ringing_tower.generate(shaper_off=True)
        self.assertIn('SET_INPUT_SHAPER SHAPER_FREQ_X=0 SHAPER_FREQ_Y=0', text)
        self.assertIn('SET_INPUT_SHAPER SHAPER_TYPE_X=mzv SHAPER_FREQ_X=54 SHAPER_TYPE_Y=mzv SHAPER_FREQ_Y=47.5', text)
        self.assertLess(text.index('SHAPER_FREQ_X=0'), text.index('; tower T0'))
        self.assertGreater(text.index('SHAPER_FREQ_X=54'), text.index('; tower T3'))
        self.assertEqual(ringing_tower.validate(text), [])
        # default: no shaper lines at all
        self.assertNotIn('SET_INPUT_SHAPER', ringing_tower.generate())

    def test_validator_catches_extrusion_after_a_heater_was_turned_off(self):
        text = ringing_tower.generate()
        # cool T1 down early, then its tower still extrudes on T1
        text = text.replace('M109 S210 T1\n', 'M104 S0 T1\nM109 S210 T1\nM104 S0 T1\n', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('before M109' in p for p in problems), problems)

    def test_validator_accepts_bare_m106_and_m107(self):
        text = ringing_tower.generate().replace('M106 S255', 'M106', 1)
        self.assertEqual(ringing_tower.validate(text), [])
        text = ringing_tower.generate().replace('M106 S0', 'M107', 1)
        self.assertEqual(ringing_tower.validate(text), [])

    def test_validator_catches_no_fan_off(self):
        text = ringing_tower.generate().replace('M106 S0\n', '', 1)
        self.assertTrue(any('fan-off' in p for p in ringing_tower.validate(text)))

    def test_validator_accepts_a_comment_after_the_bed_off(self):
        text = ringing_tower.generate().replace('M140 S0\n', 'M140 S0 ; bed off\n', 1)
        self.assertEqual(ringing_tower.validate(text), [])

    def test_validator_catches_missing_fan_and_bad_corner_velocity(self):
        text = ringing_tower.generate().replace('M106 S255\n', '', 1)
        self.assertTrue(any('fan' in p for p in ringing_tower.validate(text)))
        text = ringing_tower.generate().replace('SQUARE_CORNER_VELOCITY=1', 'SQUARE_CORNER_VELOCITY=20')
        self.assertTrue(any('SQUARE_CORNER_VELOCITY' in p for p in ringing_tower.validate(text)))

    def test_generate_rejects_negative_temperature_and_bad_layer(self):
        for kw in ({'nozzle_c': -5}, {'bed_c': -1}, {'layer': 0}, {'tower': 0}, {'restore_x': 0}):
            with self.assertRaises(ValueError, msg=kw):
                ringing_tower.generate(**kw)

    def test_validate_cli_errors_on_a_missing_file(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rc = ringing_tower.main(['--validate', os.path.join(ROOT, 'no_such_file.gcode')])
        self.assertEqual(rc, 2)
        self.assertIn('error:', buf.getvalue())

    def test_height_not_a_multiple_of_layer_still_lifts_from_the_real_top(self):
        # 0.7 mm is 3.4999.. layers -> 3 layers = 0.6 mm printed; the final lift
        # must clear the top that was really printed, not the requested height
        text = ringing_tower.generate(height=0.7)
        layers = int(round(0.7 / ringing_tower.LAYER))
        last_lift = [l for l in text.splitlines() if l.startswith('G0 Z')][-1]
        self.assertEqual(last_lift.split()[1], 'Z%.3f' % (layers * ringing_tower.LAYER + 20.0))
        self.assertNotEqual(last_lift.split()[1], 'Z%.3f' % (0.7 + 20.0))

    def test_rejects_absurd_height(self):
        with self.assertRaises(ValueError):
            ringing_tower.generate(height=300)

    def test_rejects_non_positive_speed_accel_and_height(self):
        for kw in ({'speed': 0}, {'speed': -10}, {'accel': 0}, {'height': 0}, {'height': 0.1}):
            with self.assertRaises(ValueError, msg=kw):
                ringing_tower.generate(**kw)

    def test_validator_catches_zero_feedrate(self):
        text = ringing_tower.generate().replace('F7200', 'F0', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('feedrate' in p for p in problems), problems)

    def test_validator_catches_zero_accel(self):
        text = ringing_tower.generate().replace('SET_VELOCITY_LIMIT ACCEL=8000 ACCEL_TO_DECEL=8000',
                                                'SET_VELOCITY_LIMIT ACCEL=0 ACCEL_TO_DECEL=0')
        problems = ringing_tower.validate(text)
        self.assertTrue(any('ACCEL=0' in p for p in problems), problems)

    def test_validator_catches_a_file_with_nothing_to_print(self):
        lines = [l for l in ringing_tower.generate().splitlines() if ' E' not in l]
        problems = ringing_tower.validate('\n'.join(lines) + '\n')
        self.assertTrue(any('no extrusion' in p for p in problems), problems)

    def test_emits_the_acceleration_it_claims(self):
        text = ringing_tower.generate(accel=8000)
        self.assertIn('SET_VELOCITY_LIMIT ACCEL=8000 ACCEL_TO_DECEL=8000', text)

    def test_validator_requires_the_acceleration_command(self):
        text = ringing_tower.generate().replace(
            'SET_VELOCITY_LIMIT ACCEL=8000 ACCEL_TO_DECEL=8000 SQUARE_CORNER_VELOCITY=1\n', '')
        problems = ringing_tower.validate(text)
        self.assertTrue(any('SET_VELOCITY_LIMIT' in p for p in problems), problems)
        self.assertTrue(any('SQUARE_CORNER_VELOCITY' in p for p in problems), problems)

    def test_lifts_z_before_travelling_to_the_next_tower(self):
        text = ringing_tower.generate()
        lines = text.splitlines()
        idx = next(i for i, l in enumerate(lines) if l.startswith('; tower T1'))
        block = lines[idx:idx + 8]
        self.assertTrue(any(l.startswith('G0 Z50.000') for l in block), block)
        # the XY travel to T1 comes after the lift, not before it
        zi = next(i for i, l in enumerate(block) if l.startswith('G0 Z50.000'))
        xi = next(i for i, l in enumerate(block) if l.startswith('G0 X80.000'))
        self.assertLess(zi, xi)

    def test_validator_catches_a_low_travel_across_a_printed_tower(self):
        # remove the safe-Z lift before tower T1: travel at Z0.2 crosses nothing
        # of T0 (T0 is at Y40..52, T1 at X80), so build a real collision: send
        # the head from T1's footprint straight back across T0 at Z0.2.
        text = ringing_tower.generate()
        collision = ('\nG0 Z0.200 F600\nG0 X36.000 Y46.000 F6000\n')
        text = text.replace('; tower T3', collision + '; tower T3', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('crosses tower T0' in p for p in problems), problems)


class AnalyzerTests(unittest.TestCase):
    def _roundtrip(self, freq, speed=120.0, mm_per_px=0.05, noise=6.0):
        rows = make_synthetic_ringing.make(freq, speed=speed, mm_per_px=mm_per_px, noise=noise)
        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        tmp.close()
        try:
            make_synthetic_ringing.write_png_gray(tmp.name, len(rows[0]), len(rows), rows)
            w, h, gray = ringing_analyzer.read_image(tmp.name)
        finally:
            os.unlink(tmp.name)
        res = ringing_analyzer.analyze_roi(gray, [40, 60, 440, 180], speed, mm_per_px=mm_per_px)
        return res

    def test_recovers_54_hz(self):
        res = self._roundtrip(54.0)
        self.assertAlmostEqual(res['freq_hz'], 54.0, delta=1.5, msg=res)
        self.assertGreater(res['confidence'], 0.5)

    def test_recovers_47_5_hz(self):
        res = self._roundtrip(47.5)
        self.assertAlmostEqual(res['freq_hz'], 47.5, delta=1.5, msg=res)

    def test_recovers_61_hz_with_more_noise(self):
        res = self._roundtrip(61.0, noise=10.0)
        self.assertAlmostEqual(res['freq_hz'], 61.0, delta=1.5, msg=res)

    def test_scale_from_roi_mm(self):
        rows = make_synthetic_ringing.make(58.0, mm_per_px=0.05)
        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        tmp.close()
        try:
            make_synthetic_ringing.write_png_gray(tmp.name, len(rows[0]), len(rows), rows)
            _w, _h, gray = ringing_analyzer.read_image(tmp.name)
        finally:
            os.unlink(tmp.name)
        res = ringing_analyzer.analyze_roi(gray, [40, 60, 440, 180], 120.0, roi_mm=20.0)
        self.assertAlmostEqual(res['freq_hz'], 58.0, delta=1.5, msg=res)

    def test_noise_only_photo_is_flagged_unreliable(self):
        import random
        rng = random.Random(3)
        rows = [[max(0, min(255, int(150 + rng.gauss(0, 4)))) for _ in range(480)] for _ in range(240)]
        res = ringing_analyzer.analyze_roi(rows, [40, 60, 440, 180], 120.0, mm_per_px=0.05)
        self.assertFalse(res['reliable'], res)

    def test_good_photo_is_reliable(self):
        res = self._roundtrip(54.0)
        self.assertTrue(res['reliable'], res)

    def test_rejects_non_positive_scale(self):
        rows = make_synthetic_ringing.make(54.0)
        with self.assertRaises(ValueError):
            ringing_analyzer.analyze_roi(rows, [40, 60, 440, 180], 120.0, mm_per_px=-0.05)

    def test_survives_a_5px_blur(self):
        rows = make_synthetic_ringing.make(54.0, seed=5)
        blurred = []
        for row in rows:
            n = len(row)
            blurred.append([sum(row[max(0, i - 2):min(n, i + 3)]) // (min(n, i + 3) - max(0, i - 2))
                            for i in range(n)])
        res = ringing_analyzer.analyze_roi(blurred, [40, 60, 440, 180], 120.0, mm_per_px=0.05)
        self.assertAlmostEqual(res['freq_hz'], 54.0, delta=1.0, msg=res)
        self.assertTrue(res['reliable'])

    def test_cli_reports_a_bad_roi_without_a_traceback(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = ringing_analyzer.main([os.path.join(ROOT, 'docs', 'synth_54hz.png'),
                                        '--mm-per-px', '0.05', '--roi', '0,0,8,8'])
        self.assertEqual(rc, 2)
        self.assertIn('ROI too small', buf.getvalue())

    def test_narrow_roi_is_unreliable_instead_of_confidently_wrong(self):
        # 120 px holds 2.7 of the 44 px ripple -> the old code reported 1200 Hz,
        # confidence 0.93, reliable=True and recommended SHAPER_FREQ=1200
        rows = make_synthetic_ringing.make(54.0, seed=10)
        res = ringing_analyzer.analyze_roi(rows, [40, 60, 160, 180], 120.0, mm_per_px=0.05)
        self.assertFalse(res['reliable'], res)
        self.assertIsNone(ringing_analyzer.recommend(res['freq_hz'])
                          if not (ringing_analyzer.FREQ_MIN <= res['freq_hz'] <= ringing_analyzer.FREQ_MAX)
                          else None)
        self.assertTrue(res['reason'])

    def test_recommend_refuses_an_implausible_frequency(self):
        self.assertIsNone(ringing_analyzer.recommend(1200.0))
        self.assertIsNone(ringing_analyzer.recommend(0.5))
        self.assertIsNotNone(ringing_analyzer.recommend(54.0))

    def test_bias_stays_small_down_to_3_cycles(self):
        # B19: the old n/6 window read 55.6 Hz (+2.9%) on a 160 px ROI
        rows = make_synthetic_ringing.make(54.0, seed=10)
        res = ringing_analyzer.analyze_roi(rows, [40, 60, 200, 180], 120.0, mm_per_px=0.05)
        self.assertTrue(res['reliable'], res)
        self.assertAlmostEqual(res['freq_hz'], 54.0, delta=0.8)

    def test_period_at_the_max_lag_boundary_is_found(self):
        import math as _math
        sig = [20.0 * _math.sin(2 * _math.pi * i / 40.0) for i in range(120)]
        period, conf = ringing_analyzer.period_from_profile(sig)
        self.assertAlmostEqual(period, 40.0, delta=0.5)
        self.assertGreater(conf, 0.4)

    def test_corner_excited_decaying_wall_is_measured(self):
        # a decaying, corner-excited envelope (what a real wall looks like), not
        # just the flat-amplitude sine of the original synthetic
        rows = make_synthetic_ringing.make(54.0, seed=14, decay_px=150.0)
        res = ringing_analyzer.analyze_roi(rows, [40, 60, 440, 180], 120.0, mm_per_px=0.05)
        self.assertTrue(res['reliable'], res)
        self.assertAlmostEqual(res['freq_hz'], 54.0, delta=1.0)

    def test_accuracy_sweep_stays_under_half_a_percent(self):
        import analyzer_accuracy
        worst = 0.0
        for i, f in enumerate(analyzer_accuracy.FREQS):
            rows = make_synthetic_ringing.make(f, speed=analyzer_accuracy.SPEED,
                                               mm_per_px=analyzer_accuracy.MM_PER_PX, seed=10 + i)
            res = ringing_analyzer.analyze_roi(rows, analyzer_accuracy.ROI, analyzer_accuracy.SPEED,
                                               mm_per_px=analyzer_accuracy.MM_PER_PX)
            worst = max(worst, abs(res['freq_hz'] - f) / f * 100.0)
        self.assertLess(worst, 0.5, 'worst error %.2f%%' % worst)

    def test_corrupt_png_exits_2_without_a_traceback(self):
        import contextlib
        import io
        with open(os.path.join(ROOT, 'docs', 'synth_54hz.png'), 'rb') as fh:
            data = fh.read()
        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        tmp.write(data[:len(data) // 2])
        tmp.close()
        try:
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                rc = ringing_analyzer.main([tmp.name, '--mm-per-px', '0.05'])
            self.assertEqual(rc, 2)
            self.assertIn('error:', buf.getvalue())
        finally:
            os.unlink(tmp.name)

    def test_pnm_reader_handles_crlf_and_padded_whitespace(self):
        # P5 with CRLF after maxval and P6 with extra spaces
        w, h = 4, 2
        raster = bytes([10, 20, 30, 40, 50, 60, 70, 80])
        p5 = b'P5\n4 2\n255\r\n' + raster
        width, height, gray = ringing_analyzer.read_pnm(p5)
        self.assertEqual((width, height), (w, h))
        self.assertEqual(gray, [[10, 20, 30, 40], [50, 60, 70, 80]])
        rgb = b'\xff\x00\x00' * 8
        p6 = b'P6\n4 2\n255   \n' + rgb
        width, height, gray = ringing_analyzer.read_pnm(p6)
        self.assertEqual(gray[0][0], (255 * 299) // 1000)

    def test_png_filters_1_to_4_decode(self):
        import struct as _struct
        import zlib as _zlib
        w, h = 6, 4
        rows = [[(x * 13 + y * 29) % 256 for x in range(w)] for y in range(h)]

        def chunk(tag, data):
            return (_struct.pack('>I', len(data)) + tag + data
                    + _struct.pack('>I', _zlib.crc32(tag + data) & 0xFFFFFFFF))

        for ft in (1, 2, 3, 4):
            raw = bytearray()
            prev = [0] * w
            for row in rows:
                out = bytearray()
                for i, v in enumerate(row):
                    a = row[i - 1] if i else 0
                    b = prev[i]
                    c = prev[i - 1] if i else 0
                    if ft == 1:
                        f = v - a
                    elif ft == 2:
                        f = v - b
                    elif ft == 3:
                        f = v - ((a + b) >> 1)
                    else:
                        p = a + b - c
                        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                        pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                        f = v - pr
                    out.append(f & 0xFF)
                raw += bytes([ft]) + bytes(out)
                prev = row
            png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', _struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0))
                   + chunk(b'IDAT', _zlib.compress(bytes(raw))) + chunk(b'IEND', b''))
            width, height, gray = ringing_analyzer.read_png(png)
            self.assertEqual(gray, rows, 'filter %d' % ft)

    def test_cli_rejects_both_scale_flags(self):
        with self.assertRaises(SystemExit):
            ringing_analyzer.main([os.path.join(ROOT, 'docs', 'synth_54hz.png'),
                                   '--mm-per-px', '0.05', '--roi-mm', '20'])
        with self.assertRaises(SystemExit):
            ringing_analyzer.main([os.path.join(ROOT, 'docs', 'synth_54hz.png'),
                                   '--mm-per-px', '0.05', '--min-confidence', '2'])

    def test_roi_mm_uses_the_requested_width_when_the_roi_is_clamped(self):
        # ROI 200..600 on a 480 px image: 400 px requested, 280 px inside
        rows = make_synthetic_ringing.make(54.0, seed=10)
        a = ringing_analyzer.analyze_roi(rows, [200, 60, 600, 180], 120.0, roi_mm=20.0)
        b = ringing_analyzer.analyze_roi(rows, [200, 60, 600, 180], 120.0, mm_per_px=0.05)
        self.assertAlmostEqual(a['freq_hz'], b['freq_hz'], delta=0.01)

    def test_recommendation_flags_the_stock_frequency(self):
        rec = ringing_analyzer.recommend(54.1)
        self.assertIn('within 2% of the stock shaper', rec['note'])
        self.assertNotIn('within 2%', ringing_analyzer.recommend(58.0)['note'])

    def test_cli_unreliable_photo_gets_no_recommendation(self):
        import contextlib
        import io
        import json as _json
        import random
        rng = random.Random(3)
        rows = [[max(0, min(255, int(150 + rng.gauss(0, 4)))) for _ in range(480)] for _ in range(240)]
        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        tmp.close()
        try:
            make_synthetic_ringing.write_png_gray(tmp.name, 480, 240, rows)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ringing_analyzer.main([tmp.name, '--speed', '120', '--mm-per-px', '0.05',
                                            '--roi', '40,60,440,180', '--json'])
            self.assertEqual(rc, 2)
            self.assertIsNone(_json.loads(buf.getvalue())['recommend'])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ringing_analyzer.main([tmp.name, '--speed', '120', '--mm-per-px', '0.05',
                                            '--roi', '40,60,440,180'])
            self.assertEqual(rc, 2)
            self.assertIn('no recommendation', buf.getvalue())
            self.assertNotIn('-> mzv', buf.getvalue())
        finally:
            os.unlink(tmp.name)

    def test_recommendation_shape(self):
        rec = ringing_analyzer.recommend(57.84)
        self.assertEqual(rec['type'], 'mzv')
        self.assertEqual(rec['freq'], 57.8)


class GcodeStatsTests(unittest.TestCase):
    def test_tower_stats(self):
        stats = gcode_stats.simulate(ringing_tower.generate())
        self.assertEqual(stats['extrusions_outside_footprint'], 0)
        self.assertEqual(len(stats['heads']), 4)
        for h in stats['heads']:
            self.assertEqual(h['layers'], 200)
            self.assertAlmostEqual(h['z_max'], 40.0, delta=1e-6)
            self.assertAlmostEqual(h['grams'], 1.071, delta=0.005)
        self.assertAlmostEqual(stats['total_grams'], 4.285, delta=0.02)
        self.assertGreater(stats['motion_time_s'], 300)

    def test_file_without_m83_defaults_to_absolute_extrusion(self):
        # Klipper's default is absolute E (M82); no M82/M83 in the file
        text = 'T0\nG1 X10 Y10 F1200\nG1 X30 Y10 E5 F1200\nG1 X50 Y10 E10 F1200\n'
        stats = gcode_stats.simulate(text)
        self.assertAlmostEqual(stats['heads'][0]['filament_mm'], 10.0, delta=1e-6)

    def test_relative_coordinates_and_g92_are_honoured(self):
        text = ('T0\nG91\nG1 X10 Y10 F1200\nG1 X20 E1 F1200\nG90\n'
                'G92 X0 Y0\nG1 X5 Y10 E2 F1200\n')
        stats = gcode_stats.simulate(text)
        # 1 mm in relative mode, then E2 - E1 = 1 mm in absolute mode
        self.assertAlmostEqual(stats['heads'][0]['filament_mm'], 2.0, delta=1e-6)

    def test_a_move_that_crosses_a_tower_and_ends_inside_is_flagged(self):
        # from T0 (x30..42) straight across to inside T1 (x80..92) at the same Y
        text = ('T0\nG1 X42 Y40 F1200\nG1 X90 Y40 E1 F1200\n')
        self.assertGreaterEqual(gcode_stats.simulate(text)['extrusions_outside_footprint'], 1)

    def test_g92_e_resets_the_absolute_extrusion_position(self):
        text = ('M82\nT0\nG1 X10 Y10 F1200\nG1 X20 Y10 E5 F1200\n'
                'G92 E0\nG1 X30 Y10 E5 F1200\n')
        stats = gcode_stats.simulate(text)
        # 5 mm, then G92 E0 puts the E position at 0 so the next E5 is another 5 mm
        self.assertAlmostEqual(stats['heads'][0]['filament_mm'], 10.0, delta=1e-6)

    def test_g91_also_switches_extrusion_to_relative(self):
        # Klipper: G91 sets relative coordinates and relative extrusion
        text = ('G90\nT0\nG1 X10 Y10 E5 F1200\nG91\n'
                'G1 X1 E1 F1200\nG1 X1 E1 F1200\n')
        stats = gcode_stats.simulate(text)
        self.assertAlmostEqual(stats['heads'][0]['filament_mm'], 7.0, delta=1e-6)

    def test_absolute_extrusion_mode_is_handled(self):
        text = ('M82\nT0\nG1 X10 Y10 F1200\n'
                'G1 X30 Y10 E5 F1200\nG1 X50 Y10 E10 F1200\n')
        stats = gcode_stats.simulate(text)
        self.assertEqual(stats['extruding_moves'], 2)
        self.assertAlmostEqual(stats['heads'][0]['filament_mm'], 10.0, delta=1e-6)

    def test_flags_extrusion_outside_footprint(self):
        bad = ringing_tower.generate().replace('G1 X42.000 Y40.000 E0.44901 F7200',
                                               'G1 X60.000 Y40.000 E0.44901 F7200', 1)
        # the moved wall plus the two walls that now start / end outside it
        self.assertGreaterEqual(gcode_stats.simulate(bad)['extrusions_outside_footprint'], 1)


class MassSensitivityTests(unittest.TestCase):
    def test_frequency_after_removing_mass(self):
        self.assertAlmostEqual(mass_sensitivity.freq_after_removing(54.0, 0.25), 62.354, delta=0.01)
        self.assertAlmostEqual(mass_sensitivity.freq_after_removing(54.0, 0.0), 54.0, delta=1e-9)

    def test_share_out_of_range(self):
        with self.assertRaises(ValueError):
            mass_sensitivity.freq_after_removing(54.0, 1.0)

    def test_table_is_monotonic_and_bounded(self):
        rows = mass_sensitivity.build()
        self.assertEqual(len(rows), 7)
        shifts = [r['shift_pct_x'] for r in rows]
        self.assertEqual(shifts, sorted(shifts))
        self.assertTrue(all(0.0 <= r['stock_residual_pct_worse'] < 25.0 for r in rows))
        self.assertGreater(rows[3]['stock_residual_pct_worse'], rows[0]['stock_residual_pct_worse'])


if __name__ == '__main__':
    unittest.main()


class FirmwareSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_vendored_files_match_the_manifest_and_the_citations(self):
        self.assertEqual(firmware_sync.main([]), 0)

    def test_dir_tree_that_matches_passes_and_a_changed_file_fails(self):
        import shutil
        for name, rel in firmware_sync.FILES.items():
            dst = os.path.join(self.tmp.name, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(firmware_sync.FWD, name), dst)
        self.assertEqual(firmware_sync.main(['--dir', self.tmp.name]), 0)
        with open(os.path.join(self.tmp.name, firmware_sync.FILES['input_shaper.py']), 'ab') as fh:
            fh.write(b'# local patch\n')
        self.assertEqual(firmware_sync.main(['--dir', self.tmp.name]), 1)

    def test_missing_dir_returns_2(self):
        self.assertEqual(firmware_sync.main(['--dir', os.path.join(self.tmp.name, 'nope')]), 2)

    def test_a_changed_manifest_fails_the_plain_check(self):
        bad = os.path.join(self.tmp.name, 'VENDORED.sha256')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write('0' * 64 + '  input_shaper.py\n')
        old = firmware_sync.MANIFEST
        firmware_sync.MANIFEST = bad
        try:
            self.assertEqual(firmware_sync.main([]), 1)
        finally:
            firmware_sync.MANIFEST = old
