"""Tests for u1_head_shaper.py — run with: python3 -m unittest discover -s tests -v

No printer and no Klipper installation needed: the fake printer below mirrors
the API the module touches, and shaper impulse responses come from the real
firmware file firmware_refs/shaper_defs.py (vendored from Snapmaker/u1-klipper).
"""

import ast
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'firmware_refs'))

import shaper_defs  # noqa: E402  (vendored from u1-klipper, GPL-3.0)
import u1_head_shaper  # noqa: E402

SHAPER_BY_NAME = {s.name: s.init_func for s in shaper_defs.INPUT_SHAPERS}


class FakeGcodeError(Exception):
    pass


class FakeGcmd:
    def __init__(self, params=None):
        self.params = dict(params or {})
        self.messages = []

    def get(self, name, default=None):
        if name in self.params:
            return str(self.params[name])
        return default

    def get_int(self, name, default=None, minval=None, maxval=None):
        if name not in self.params:
            return default
        value = int(self.params[name])
        if minval is not None and value < minval:
            raise FakeGcodeError('%s below %s' % (name, minval))
        if maxval is not None and value > maxval:
            raise FakeGcodeError('%s above %s' % (name, maxval))
        return value

    def get_float(self, name, default=None, minval=None, maxval=None):
        if name not in self.params:
            return default
        value = float(self.params[name])
        if minval is not None and value < minval:
            raise FakeGcodeError('%s below %s' % (name, minval))
        if maxval is not None and value > maxval:
            raise FakeGcodeError('%s above %s' % (name, maxval))
        return value

    def get_command_parameters(self):
        return dict(self.params)

    def respond_info(self, msg):
        self.messages.append(msg)

    def error(self, msg):
        raise FakeGcodeError(msg)


class FakeParams:
    def __init__(self, shaper_type='mzv', shaper_freq=54.0, damping_ratio=0.1):
        self.shaper_type = shaper_type
        self.shaper_freq = shaper_freq
        self.damping_ratio = damping_ratio

    def get_shaper(self):
        # mirrors InputShaperParams.get_shaper(): returns (n, A, T)
        if not self.shaper_freq:
            A, T = shaper_defs.get_none_shaper()
        else:
            A, T = SHAPER_BY_NAME[self.shaper_type](self.shaper_freq, self.damping_ratio)
        return len(A), A, T


class FakeAxisShaper:
    def __init__(self, axis, shaper_type, shaper_freq, damping_ratio=0.1):
        self.axis = axis
        self.params = FakeParams(shaper_type, shaper_freq, damping_ratio)
        self.n, self.A, self.T = self.params.get_shaper()
        self.saved = None

    # mirrors AxisInputShaper.disable_shaping() / enable_shaping()
    # (firmware_refs/input_shaper.py:87-97)
    def disable_shaping(self):
        if self.saved is None and self.n:
            self.saved = (self.n, self.A, self.T)
        A, T = shaper_defs.get_none_shaper()
        self.n, self.A, self.T = len(A), A, T

    def enable_shaping(self):
        if self.saved is None:
            return
        self.n, self.A, self.T = self.saved
        self.saved = None


class FakeInputShaper:
    """Mirrors the parts of klippy/extras/input_shaper.py the module relies on."""

    def __init__(self, x=('mzv', 54.0), y=('mzv', 47.5), fail_on_freq=None):
        self.shapers = [
            FakeAxisShaper('x', x[0], x[1]),
            FakeAxisShaper('y', y[0], y[1]),
        ]
        self.update_calls = 0
        self.save_calls = 0
        self.fail_on_freq = fail_on_freq

    def _update_input_shaping(self, error=None):
        self.update_calls += 1
        if self.fail_on_freq is not None:
            for shaper in self.shapers:
                if abs(shaper.params.shaper_freq - self.fail_on_freq) < 1e-6:
                    # the real class disables shaping before raising
                    # (input_shaper.py:78-86 -> disable_shaping, which keeps the
                    # rejected impulse in .saved)
                    shaper.disable_shaping()
                    raise FakeGcodeError('Failed to configure shaper with given parameters')

    def _save_input_shaper_params(self):
        self.save_calls += 1

    def live(self):
        return {s.axis: (s.params.shaper_type, round(s.params.shaper_freq, 3)) for s in self.shapers}


class FakeExtruder:
    def __init__(self, index, name=None):
        self.extruder_index = index
        self.name = name or ('extruder' if index == 0 else 'extruder%d' % index)


class FakeExtruderByName:
    """Variant without extruder_index, to exercise the name-based fallback."""

    def __init__(self, index):
        self.name = 'extruder' if index == 0 else 'extruder%d' % index


class FakeToolhead:
    def __init__(self, extruder):
        self._extruder = extruder

    def get_extruder(self):
        return self._extruder


class FakeGcode:
    def __init__(self):
        self.commands = {}

    def register_command(self, name, func, desc=None):
        self.commands[name] = func


class FakePrinter:
    def __init__(self):
        self.objects = {}
        self.handlers = {}

    def lookup_object(self, name, default=KeyError):
        if name in self.objects:
            return self.objects[name]
        if default is KeyError:
            raise KeyError(name)
        return default

    def register_event_handler(self, event, callback):
        self.handlers.setdefault(event, []).append(callback)

    def send_event(self, event, *args):
        for callback in self.handlers.get(event, []):
            callback(*args)


class FakeConfig:
    def __init__(self, printer, values=None):
        self.printer = printer
        self.values = dict(values or {})

    def get_printer(self):
        return self.printer

    def get(self, option, default=None):
        return self.values.get(option, default)

    def getboolean(self, option, default=False):
        value = self.values.get(option, default)
        if isinstance(value, str):
            return value.strip().lower() in ('1', 'true', 'yes', 'on')
        return bool(value)

    def error(self, msg):
        raise FakeGcodeError(msg)


class Harness:
    """One fake printer wired like the real one."""

    def __init__(self, json_path, values=None, shaper_kwargs=None):
        self.printer = FakePrinter()
        self.gcode = FakeGcode()
        self.ish = FakeInputShaper(**(shaper_kwargs or {}))
        self.toolhead = FakeToolhead(FakeExtruder(0))
        self.printer.objects.update({'gcode': self.gcode, 'input_shaper': self.ish, 'toolhead': self.toolhead})
        values = dict(values or {})
        values.setdefault('json_path', json_path)
        self.config = FakeConfig(self.printer, values)
        self.module = u1_head_shaper.load_config(self.config)
        self.printer.send_event('klippy:ready')

    def activate(self, index):
        self.toolhead._extruder = FakeExtruder(index)
        self.printer.send_event('extruder:activate_extruder')

    def run(self, command, **params):
        gcmd = FakeGcmd(params)
        self.gcode.commands[command](gcmd)
        return gcmd


def write_heads(path, heads):
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'format': 1, 'heads': heads}, fh)


HEADS = {
    '0': {'x': {'type': 'mzv', 'freq': 54.0, 'damping_ratio': 0.1},
          'y': {'type': 'mzv', 'freq': 47.5, 'damping_ratio': 0.1}},
    '2': {'x': {'type': 'mzv', 'freq': 60.0, 'damping_ratio': 0.1},
          'y': {'type': 'mzv', 'freq': 52.0, 'damping_ratio': 0.1}},
    '3': {'x': {'type': 'ei', 'freq': 61.0, 'damping_ratio': 0.1},
          'y': {'type': 'mzv', 'freq': 53.0, 'damping_ratio': 0.1}},
}


class HeadShaperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'shaper_per_head.json')
        write_heads(self.path, HEADS)

    def tearDown(self):
        self.tmp.cleanup()

    # ---- applying on tool change ----------------------------------------
    def test_activate_applies_that_heads_shaper(self):
        h = Harness(self.path)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})
        h.activate(2)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 60.0), 'y': ('mzv', 52.0)})
        self.assertEqual(h.module.applied, 2)
        self.assertGreaterEqual(h.ish.update_calls, 1)

    def test_activate_never_persists_to_global_input_shaper_json(self):
        h = Harness(self.path)
        for head in (1, 2, 3, 0, 2):
            h.activate(head)
        self.assertEqual(h.ish.save_calls, 0,
                         '_save_input_shaper_params() must never be called')

    def test_each_head_gets_its_own_type_and_frequency(self):
        h = Harness(self.path)
        h.activate(3)
        self.assertEqual(h.ish.live(), {'x': ('ei', 61.0), 'y': ('mzv', 53.0)})
        h.activate(0)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})

    def test_uncalibrated_head_falls_back_to_stock_shaper(self):
        h = Harness(self.path)
        h.activate(2)
        self.assertEqual(h.ish.live()['x'], ('mzv', 60.0))
        h.activate(1)  # no entry for T1
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})
        self.assertIsNone(h.module.applied)

    def test_fallback_none_keeps_last_shaper(self):
        h = Harness(self.path, values={'fallback': 'none'})
        h.activate(2)
        h.activate(1)
        self.assertEqual(h.ish.live()['x'], ('mzv', 60.0))

    def test_ready_applies_shaper_for_the_head_active_at_boot(self):
        h = Harness(self.path)
        h.activate(2)
        # simulate a fresh boot with T2 already the active extruder
        h2_printer = FakePrinter()
        gcode, ish = FakeGcode(), FakeInputShaper()
        toolhead = FakeToolhead(FakeExtruder(2))
        h2_printer.objects.update({'gcode': gcode, 'input_shaper': ish, 'toolhead': toolhead})
        cfg = FakeConfig(h2_printer, {'json_path': self.path})
        mod = u1_head_shaper.load_config(cfg)
        h2_printer.send_event('klippy:ready')
        self.assertEqual(ish.live(), {'x': ('mzv', 60.0), 'y': ('mzv', 52.0)})
        self.assertEqual(mod.applied, 2)

    def test_reactivating_the_same_head_does_not_update_again(self):
        h = Harness(self.path)
        h.activate(2)
        calls = h.ish.update_calls
        h.activate(2)
        self.assertEqual(h.ish.update_calls, calls)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 60.0), 'y': ('mzv', 52.0)})

    def test_head_index_from_extruder_name_when_index_missing(self):
        h = Harness(self.path)
        h.toolhead._extruder = FakeExtruderByName(3)
        h.printer.send_event('extruder:activate_extruder')
        self.assertEqual(h.ish.live(), {'x': ('ei', 61.0), 'y': ('mzv', 53.0)})

    def test_failed_update_reverts_to_stock(self):
        h = Harness(self.path, shaper_kwargs={'fail_on_freq': 61.0})
        h.activate(2)
        self.assertEqual(h.ish.live()['x'], ('mzv', 60.0))
        h.activate(3)  # x=61.0 -> fake raises -> module must revert
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})
        self.assertIsNone(h.module.applied)

    def test_failed_revert_does_not_recurse(self):
        h = Harness(self.path)
        def always_fail():
            raise FakeGcodeError('Failed unconditionally')
        h.ish._update_input_shaping = always_fail
        h.activate(3)  # must not hit RecursionError when revert also fails
        self.assertIsNone(h.module.applied)

    # ---- audit round 9: data safety / failure paths -----------------------
    def test_corrupt_json_keeps_the_previous_table_and_refuses_to_save(self):
        h = Harness(self.path)
        self.assertEqual(sorted(h.module.heads), [0, 2, 3])
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('{"heads": {"0": {,}}')  # one bad comma
        with self.assertRaises(FakeGcodeError):
            h.run('RELOAD_HEAD_SHAPER')
        self.assertTrue(h.module.load_failed)
        self.assertEqual(sorted(h.module.heads), [0, 2, 3])
        with self.assertRaises(FakeGcodeError):
            h.run('SET_HEAD_SHAPER', HEAD=1, SHAPER_FREQ=58.0)
        # the broken file is still the broken file: nothing was overwritten
        with open(self.path, encoding='utf-8') as fh:
            self.assertEqual(fh.read(), '{"heads": {"0": {,}}')
        # after fixing the file, RELOAD clears the block and SET works again
        write_heads(self.path, HEADS)
        h.run('RELOAD_HEAD_SHAPER')
        self.assertFalse(h.module.load_failed)
        h.run('SET_HEAD_SHAPER', HEAD=1, SHAPER_FREQ=58.0)
        self.assertIn(1, h.module.heads)

    def test_null_freq_skips_only_that_head(self):
        write_heads(self.path, {'0': HEADS['0'],
                                '1': {'x': {'type': 'mzv', 'freq': None},
                                      'y': {'type': 'mzv', 'freq': 50.0}},
                                '2': HEADS['2']})
        h = Harness(self.path)
        self.assertEqual(sorted(h.module.heads), [0, 2])

    def test_bool_freq_is_rejected(self):
        write_heads(self.path, {'0': {'x': {'type': 'mzv', 'freq': True},
                                      'y': {'type': 'mzv', 'freq': 47.5}}})
        h = Harness(self.path)
        self.assertEqual(h.module.heads, {})

    def test_unknown_top_level_keys_and_skipped_heads_survive_a_save(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump({'format': 1, 'example': True, 'my_note': 'keep me',
                       'heads': {'0': HEADS['0'],
                                 '1': {'x': {'type': 'nope', 'freq': 50}, 'y': {'type': 'mzv', 'freq': 50}}}}, fh)
        h = Harness(self.path)
        h.run('SET_HEAD_SHAPER', HEAD=2, SHAPER_FREQ=60.0)
        with open(self.path, encoding='utf-8') as fh:
            saved = json.load(fh)
        self.assertTrue(saved.get('example'))
        self.assertEqual(saved.get('my_note'), 'keep me')
        self.assertIn('1', saved['heads'])      # the head we could not parse is still there
        self.assertEqual(sorted(saved['heads']), ['0', '1', '2'])

    def test_reload_picks_up_a_shaper_calibrate_style_change(self):
        # SHAPER_CALIBRATE calls SET_INPUT_SHAPER, which persists and changes the
        # live shaper.  No stock block pinned -> RELOAD must adopt it as fallback.
        h = Harness(self.path)
        h.activate(1)  # uncalibrated -> stock
        h.ish.shapers[0].params.shaper_type = 'ei'
        h.ish.shapers[0].params.shaper_freq = 57.0
        h.ish.shapers[1].params.shaper_freq = 49.0
        with open(self.path, encoding='utf-8') as fh:
            doc = json.load(fh)
        doc.pop('stock', None)
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        h.run('RELOAD_HEAD_SHAPER')
        self.assertEqual(h.module.global_params['x']['type'], 'ei')
        self.assertEqual(h.module.global_params['x']['freq'], 57.0)

    def test_reload_after_editing_the_applied_head_keeps_the_stock_fallback(self):
        # T2 is applied, its entry is edited on disk, RELOAD.  The live shaper is
        # still OUR T2 shaper, so the fallback for uncalibrated heads stays stock.
        h = Harness(self.path)
        h.activate(2)
        self.assertEqual(h.module.applied, 2)
        heads = json.loads(json.dumps(HEADS))
        heads['2']['x']['freq'] = 63.0
        write_heads(self.path, heads)
        h.run('RELOAD_HEAD_SHAPER')
        self.assertEqual(h.module.applied, 2)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 63.0), 'y': ('mzv', 52.0)})
        self.assertEqual(h.module.global_params['x']['freq'], 54.0)  # stock, not 60
        h.activate(1)  # no entry -> stock
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})

    def test_reload_adopts_a_manual_change_made_while_a_head_shaper_is_applied(self):
        h = Harness(self.path)
        h.activate(2)                                   # applied T2 = 60 / 52
        h.ish.shapers[0].params.shaper_type = 'ei'      # a macro / SHAPER_CALIBRATE
        h.ish.shapers[0].params.shaper_freq = 57.0
        h.ish.shapers[1].params.shaper_freq = 49.0
        h.run('RELOAD_HEAD_SHAPER')
        self.assertEqual(h.ish.live(), {'x': ('mzv', 60.0), 'y': ('mzv', 52.0)})
        self.assertEqual(h.module.global_params['x']['type'], 'ei')
        self.assertEqual(h.module.global_params['x']['freq'], 57.0)
        h.activate(1)
        self.assertEqual(h.ish.live(), {'x': ('ei', 57.0), 'y': ('mzv', 49.0)})

    def test_non_integer_extruder_index_is_unknown_not_a_crash(self):
        h = Harness(self.path)
        h.toolhead._extruder.extruder_index = 'T2'
        h.printer.send_event('extruder:activate_extruder')
        self.assertIsNone(h.module.active)
        self.assertIsNone(h.module.applied)

    def test_apply_clears_the_firmware_saved_impulse(self):
        h = Harness(self.path)
        h.ish.shapers[0].saved = (2, [0.5, 0.5], [0.0, 0.01])
        h.activate(2)
        self.assertIsNone(h.ish.shapers[0].saved)
        self.assertEqual(h.ish.shapers[0].n, 3)  # mzv at 60 Hz, recomputed by the module

    def test_exception_in_get_shaper_restores_the_previous_state(self):
        h = Harness(self.path)
        before = h.ish.live()
        original = h.ish.shapers[0].params.get_shaper

        def boom():
            raise ValueError('bad value')
        h.ish.shapers[0].params.get_shaper = boom
        h.activate(2)  # head 2 fails while being applied
        # the partial write (axis x params) is rolled back
        h.ish.shapers[0].params.get_shaper = original
        self.assertEqual(h.ish.live(), before)
        self.assertIsNone(h.module.applied)

    def test_unknown_extruder_name_is_not_treated_as_T0(self):
        h = Harness(self.path)
        h.toolhead._extruder = FakeExtruderByName.__new__(FakeExtruderByName)
        h.toolhead._extruder.name = 'weird_head'
        h.printer.send_event('extruder:activate_extruder')
        self.assertIsNone(h.module.active)
        self.assertIsNone(h.module.applied)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})

    def test_set_head_shaper_raises_when_the_live_apply_fails(self):
        h = Harness(self.path, shaper_kwargs={'fail_on_freq': 58.0})
        h.activate(1)
        with self.assertRaises(FakeGcodeError):
            h.run('SET_HEAD_SHAPER', HEAD=1, SHAPER_FREQ=58.0)
        self.assertEqual(h.module.heads[1]['x']['freq'], 58.0)  # stored ...
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})  # ... live reverted
        self.assertIsNone(h.module.applied)

    def test_head_out_of_range_and_freq_over_max_are_gcode_errors(self):
        h = Harness(self.path)
        with self.assertRaises(FakeGcodeError):
            h.run('SET_HEAD_SHAPER', HEAD=4, SHAPER_FREQ=55.0)
        with self.assertRaises(FakeGcodeError):
            h.run('SET_HEAD_SHAPER', HEAD=0, SHAPER_FREQ=401.0)

    def test_module_is_idle_without_an_input_shaper_object(self):
        h = Harness(self.path)
        h.printer.objects.pop('input_shaper')
        h.activate(2)  # must not raise
        self.assertEqual(h.module.applied, None)

    def test_get_extruder_returning_none_is_handled(self):
        h = Harness(self.path)
        h.toolhead._extruder = None
        h.printer.send_event('extruder:activate_extruder')
        self.assertIsNone(h.module.active)

    def test_fallback_none_keeps_the_last_shaper_and_get_reports_state(self):
        h = Harness(self.path, values={'fallback': 'none'})
        h.activate(2)  # calibrated: 60 / 52
        h.activate(1)  # no entry: keeps head 2's shaper
        self.assertEqual(h.ish.live(), {'x': ('mzv', 60.0), 'y': ('mzv', 52.0)})
        g = h.run('GET_HEAD_SHAPER')
        text = '\n'.join(g.messages)
        self.assertIn('active head: T1', text)
        self.assertIn('applied: T2', text)

    def test_replace_failure_removes_the_temp_file(self):
        h = Harness(self.path)
        real_replace = u1_head_shaper.os.replace

        def boom(src, dst):
            raise OSError('disk on fire')
        u1_head_shaper.os.replace = boom
        try:
            with self.assertRaises(FakeGcodeError):
                h.run('SET_HEAD_SHAPER', HEAD=1, SHAPER_FREQ=58.0)
        finally:
            u1_head_shaper.os.replace = real_replace
        leftovers = [f for f in os.listdir(self.tmp.name) if f.startswith('.shaper_per_head.')]
        self.assertEqual(leftovers, [])
        self.assertNotIn(1, h.module.heads)

    # ---- commands --------------------------------------------------------
    def test_get_head_shaper_reports(self):
        h = Harness(self.path)
        h.activate(2)
        gcmd = h.run('GET_HEAD_SHAPER')
        text = '\n'.join(gcmd.messages)
        self.assertIn('active head: T2', text)
        self.assertIn("'freq': 60.0", text)

    def test_set_head_shaper_persists_and_applies_for_active_head(self):
        h = Harness(self.path)
        h.activate(1)
        h.run('SET_HEAD_SHAPER', HEAD=1, SHAPER_TYPE='mzv', SHAPER_FREQ=58.4)
        with open(self.path, encoding='utf-8') as fh:
            saved = json.load(fh)
        self.assertEqual(saved['heads']['1']['x'], {'type': 'mzv', 'freq': 58.4, 'damping_ratio': 0.1})
        self.assertEqual(saved['heads']['1']['y'], {'type': 'mzv', 'freq': 58.4, 'damping_ratio': 0.1})
        self.assertEqual(h.ish.live(), {'x': ('mzv', 58.4), 'y': ('mzv', 58.4)})
        self.assertEqual(h.ish.save_calls, 0)

    def test_set_head_shaper_axis_specific_values(self):
        h = Harness(self.path)
        h.activate(0)
        h.run('SET_HEAD_SHAPER', HEAD=0, SHAPER_FREQ_X=56.5, SHAPER_FREQ_Y=49.5)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 56.5), 'y': ('mzv', 49.5)})

    def test_set_head_shaper_rejects_unknown_type(self):
        h = Harness(self.path)
        with self.assertRaises(FakeGcodeError):
            h.run('SET_HEAD_SHAPER', HEAD=0, SHAPER_TYPE='bogus', SHAPER_FREQ=50)

    def test_set_head_shaper_needs_a_frequency_for_a_new_head(self):
        h = Harness(self.path)
        with self.assertRaises(FakeGcodeError):
            h.run('SET_HEAD_SHAPER', HEAD=1)

    def test_set_head_shaper_rejects_new_head_with_only_one_axis_freq(self):
        # A missing axis would default to 0 Hz, and the firmware reads 0 as
        # "no shaper" (input_shaper.py:52-58) - silently off for that axis.
        h = Harness(self.path)
        with open(self.path, encoding='utf-8') as fh:
            before = json.load(fh)
        with self.assertRaises(FakeGcodeError):
            h.run('SET_HEAD_SHAPER', HEAD=1, SHAPER_FREQ_X=58.0)
        self.assertNotIn(1, h.module.heads)
        with open(self.path, encoding='utf-8') as fh:
            after = json.load(fh)
        self.assertEqual(after, before)

    def test_head_index_above_three_is_ignored(self):
        write_heads(self.path, {'7': {'x': {'type': 'mzv', 'freq': 55.0},
                                      'y': {'type': 'mzv', 'freq': 48.0}}})
        h = Harness(self.path)
        self.assertEqual(h.module.heads, {})

    def test_zero_freq_entry_in_json_is_ignored(self):
        write_heads(self.path, {'0': {'x': {'type': 'mzv', 'freq': 0.0},
                                      'y': {'type': 'mzv', 'freq': 47.5}}})
        h = Harness(self.path)
        h.activate(0)
        self.assertEqual(h.module.heads, {})
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})

    def test_dry_run_does_not_claim_a_head_is_applied(self):
        h = Harness(self.path, values={'dry_run': True})
        h.activate(2)
        self.assertIsNone(h.module.applied)

    def test_bom_json_file_is_read(self):
        # Notepad and other Windows editors save UTF-8 with a BOM
        with open(self.path, 'w', encoding='utf-8-sig') as fh:
            json.dump({'heads': {'0': {'x': {'type': 'zvd', 'freq': 55.0},
                                       'y': {'type': 'zvd', 'freq': 48.0}}}}, fh)
        h = Harness(self.path)
        h.activate(0)
        self.assertEqual(h.ish.live(), {'x': ('zvd', 55.0), 'y': ('zvd', 48.0)})

    def test_set_head_shaper_write_failure_is_a_gcode_error(self):
        h = Harness(self.tmp.name)  # json_path is a directory: the write cannot succeed
        with self.assertRaises(FakeGcodeError):
            h.run('SET_HEAD_SHAPER', HEAD=0, SHAPER_FREQ=55.0)
        self.assertNotIn(0, h.module.heads)

    def test_set_head_shaper_can_keep_existing_freq_while_changing_type(self):
        h = Harness(self.path)
        h.run('SET_HEAD_SHAPER', HEAD=2, SHAPER_TYPE='ei')
        self.assertEqual(h.module.heads[2]['x'], {'type': 'ei', 'freq': 60.0, 'damping_ratio': 0.1})

    def test_reload_head_shaper_picks_up_edits(self):
        h = Harness(self.path)
        write_heads(self.path, {'0': {'x': {'type': 'zvd', 'freq': 55.0}, 'y': {'type': 'zvd', 'freq': 48.0}}})
        h.run('RELOAD_HEAD_SHAPER')
        self.assertEqual(h.ish.live(), {'x': ('zvd', 55.0), 'y': ('zvd', 48.0)})

    def test_reload_head_shaper_updates_stock_override(self):
        h = Harness(self.path)
        h.activate(1)  # uncalibrated -> boot stock
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})
        with open(self.path, encoding='utf-8') as fh:
            data = json.load(fh)
        data['stock'] = {'x': {'type': 'ei', 'freq': 55.5, 'damping_ratio': 0.1},
                         'y': {'type': 'ei', 'freq': 48.5, 'damping_ratio': 0.1}}
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump(data, fh)
        h.run('RELOAD_HEAD_SHAPER')
        self.assertEqual(h.ish.live(), {'x': ('ei', 55.5), 'y': ('ei', 48.5)})

    def test_set_head_shaper_in_dry_run_does_not_write(self):
        with open(self.path, encoding='utf-8') as fh:
            before = json.load(fh)
        h = Harness(self.path, values={'dry_run': True})
        h.run('SET_HEAD_SHAPER', HEAD=1, SHAPER_FREQ=58.0)
        with open(self.path, encoding='utf-8') as fh:
            after = json.load(fh)
        self.assertEqual(before, after)
        self.assertNotIn(1, h.module.heads)

    def test_dry_run_changes_nothing(self):
        h = Harness(self.path, values={'dry_run': True})
        h.activate(2)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})

    # ---- file handling ---------------------------------------------------
    def test_missing_file_is_not_fatal(self):
        h = Harness(os.path.join(self.tmp.name, 'nope.json'))
        h.activate(2)
        self.assertEqual(h.module.heads, {})
        self.assertEqual(h.ish.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})

    def test_stock_block_in_json_is_the_fallback(self):
        # what a user pins after SHAPER_CALIBRATE overwrote input_shaper.json
        write_heads(self.path, HEADS)
        with open(self.path, encoding='utf-8') as fh:
            data = json.load(fh)
        data['stock'] = {'x': {'type': 'zvd', 'freq': 55.0, 'damping_ratio': 0.1},
                         'y': {'type': 'zvd', 'freq': 48.0, 'damping_ratio': 0.1}}
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump(data, fh)
        h = Harness(self.path)
        h.activate(2)
        self.assertEqual(h.ish.live(), {'x': ('mzv', 60.0), 'y': ('mzv', 52.0)})
        h.activate(1)  # no entry -> the pinned stock, not the boot snapshot
        self.assertEqual(h.ish.live(), {'x': ('zvd', 55.0), 'y': ('zvd', 48.0)})

    def test_stock_block_survives_a_set_head_shaper_save(self):
        write_heads(self.path, HEADS)
        with open(self.path, encoding='utf-8') as fh:
            data = json.load(fh)
        data['stock'] = {'x': {'type': 'mzv', 'freq': 54.0, 'damping_ratio': 0.1},
                         'y': {'type': 'mzv', 'freq': 47.5, 'damping_ratio': 0.1}}
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump(data, fh)
        h = Harness(self.path)
        h.run('SET_HEAD_SHAPER', HEAD=0, SHAPER_FREQ=53.0)
        with open(self.path, encoding='utf-8') as fh:
            saved = json.load(fh)
        self.assertEqual(saved['stock']['x']['freq'], 54.0)
        self.assertEqual(saved['heads']['0']['x']['freq'], 53.0)

    def test_malformed_head_is_skipped_others_kept(self):
        write_heads(self.path, {
            '0': HEADS['0'],
            '1': {'x': {'type': 'nope', 'freq': 50}, 'y': {'type': 'mzv', 'freq': 50}},
            'x': HEADS['2'],
        })
        heads = u1_head_shaper.load_heads(self.path)
        self.assertEqual(sorted(heads), [0])

    def test_example_json_in_repo_is_valid(self):
        example = os.path.join(ROOT, 'examples', 'shaper_per_head.example.json')
        heads = u1_head_shaper.load_heads(example)
        self.assertEqual(sorted(heads), [0, 1, 2, 3])
        for idx in heads:
            for axis in ('x', 'y'):
                self.assertIn(heads[idx][axis]['type'], u1_head_shaper.SHAPER_TYPES)


class FirmwareContractTests(unittest.TestCase):
    """Guard the assumptions against the vendored u1-klipper source."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, 'firmware_refs', 'input_shaper.py'), encoding='utf-8') as fh:
            cls.ish_src = fh.read()
        with open(os.path.join(ROOT, 'firmware_refs', 'extruder_excerpt.txt'), encoding='utf-8') as fh:
            cls.ext_src = fh.read()
        with open(os.path.join(ROOT, 'u1_head_shaper.py'), encoding='utf-8') as fh:
            cls.module_src = fh.read()

    def test_stock_shaper_is_one_global_pair(self):
        self.assertIn('SHAPER_CONFIG_FILE', self.ish_src)
        self.assertIn('DEFAULT_SHAPER_CONFIG', self.ish_src)
        self.assertIn("'freq': 54", self.ish_src)
        self.assertIn("'freq': 47.5", self.ish_src)
        # AST check on the real InputShaper class.  The previous version sliced
        # the text at 'class InputShaper', which matched 'class InputShaperParams'
        # first (the slice was 'Params:\n    ') and asserted nothing at all.
        tree = ast.parse(self.ish_src)
        cls = next(n for n in tree.body
                   if isinstance(n, ast.ClassDef) and n.name == 'InputShaper')
        names = set()
        for node in ast.walk(cls):
            if isinstance(node, ast.Attribute):
                names.add(node.attr)
            elif isinstance(node, ast.Name):
                names.add(node.id)
            elif isinstance(node, ast.arg):
                names.add(node.arg)
        self.assertNotIn('extruder', names)
        self.assertNotIn('extruder_index', names)
        self.assertNotIn('extruder_num', names)
        axes = [c.args[0].value for c in ast.walk(cls)
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                and c.func.id == 'AxisInputShaper']
        self.assertEqual(axes, ['x', 'y'])
        # the JSON document it writes has only axis_x / axis_y entries
        self.assertIn("self._config['axis_x']", self.ish_src)
        self.assertIn("self._config['axis_y']", self.ish_src)

    def test_set_input_shaper_command_persists_global_file(self):
        body = self.ish_src.split('def cmd_SET_INPUT_SHAPER')[1]
        self.assertIn('_save_input_shaper_params()', body)
        self.assertIn('_update_input_shaping()', body)

    def test_shaper_objects_expose_the_attributes_we_set(self):
        for needle in ('self.axis = axis', 'def update(self, gcmd)', 'self.shaper_type = ',
                       'self.shaper_freq = ', 'self.damping_ratio = '):
            self.assertIn(needle, self.ish_src)
        self.assertIn('self.n, self.A, self.T = self.params.get_shaper()', self.ish_src)

    def test_tool_change_sends_the_event_we_hook(self):
        self.assertIn('send_event("extruder:activate_extruder")', self.ext_src)
        self.assertIn('self.extruder_index = extruder_num', self.ext_src)

    def test_module_never_calls_the_persisting_save(self):
        # only the docstring may mention it
        import ast
        tree = ast.parse(self.module_src)
        calls = [n for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == '_save_input_shaper_params']
        self.assertEqual(calls, [], 'module code must not call ._save_input_shaper_params()')


class ApiSignatureTests(unittest.TestCase):
    """The Klipper APIs the module calls, checked against vendored signatures."""

    def setUp(self):
        with open(os.path.join(ROOT, 'firmware_refs', 'api_contract.txt'), encoding='utf-8') as fh:
            self.api = fh.read()
        with open(os.path.join(ROOT, 'u1_head_shaper.py'), encoding='utf-8') as fh:
            self.src = fh.read()

    def test_klipper_signatures_match_our_calls(self):
        for needle in (
                'def get(self, option, default=sentinel',
                'def getfloat(self, option, default=sentinel, minval=None, maxval=None,',
                'def getboolean(self, option, default=sentinel',
                'def get_printer(self)',
                'error = ConfigError',
                'def get_command_parameters(self)',
                'def get_int(self, name, default=sentinel, minval=None, maxval=None)',
                'def get_float(self, name, default=sentinel, minval=None, maxval=None,',
                'def register_command(self, cmd, func, when_not_ready=False, desc=None)',
                'def lookup_object(self, name, default=configfile.sentinel)',
                'def register_event_handler(self, event, callback)',
                'event_handlers.get("klippy:ready", [])',
                'event_handlers.get("klippy:connect", [])'):
            self.assertIn(needle, self.api, needle)

    def test_register_command_uses_the_desc_keyword(self):
        import ast
        tree = ast.parse(self.src)
        calls = [n for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == 'register_command']
        self.assertEqual(len(calls), 3)
        for call in calls:
            self.assertIn('desc', [k.arg for k in call.keywords])

    def test_lookup_object_passes_none_as_default(self):
        self.assertIn("lookup_object('input_shaper', None)", self.src)
        self.assertIn("lookup_object('toolhead', None)", self.src)

    def test_events_we_hook_exist_in_klipper(self):
        self.assertIn("register_event_handler('klippy:ready'", self.src)
        self.assertIn("register_event_handler('extruder:activate_extruder'", self.src)


if __name__ == '__main__':
    unittest.main()
