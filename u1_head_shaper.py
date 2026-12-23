# U1 Head Shaper - per-toolhead input shaper switching for the Snapmaker U1
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Klipper extra for the Snapmaker U1 (Snapmaker/u1-klipper).
#
# Why this exists
# ---------------
# The stock U1 firmware keeps ONE input shaper for all four toolheads:
#   klippy/extras/input_shaper.py:12   SHAPER_CONFIG_FILE = "input_shaper.json"
#   klippy/extras/input_shaper.py:13   DEFAULT_SHAPER_CONFIG = {axis_x: mzv 54 Hz,
#                                                             axis_y: mzv 47.5 Hz}
# The file has no notion of a toolhead.  Each toolhead is a separate assembly
# (nozzle, heater, thermistor, fan, screws, tolerances), so its resonance is
# its own.  This module stores one shaper per toolhead in its own JSON file and
# switches the active shaper when the firmware announces a tool change:
#   klippy/kinematics/extruder.py:1317 and :1817
#       self.printer.send_event("extruder:activate_extruder")
#
# Why not just call SET_INPUT_SHAPER from the T0..T3 macros
# ---------------------------------------------------------
# cmd_SET_INPUT_SHAPER() ends with self._save_input_shaper_params()
# (klippy/extras/input_shaper.py:223), which rewrites the global
# input_shaper.json on every call.  A macro that switched per toolhead would
# therefore overwrite the printer's stock calibration on every tool change.
# This module updates the shaper objects and calls _update_input_shaping()
# directly, and never calls _save_input_shaper_params().
#
# Config (printer.cfg):
#   [u1_head_shaper]
#   json_path: /home/lava/printer_data/config/shaper_per_head.json
#   fallback: global        # global (stock shaper for heads without an entry) | none
#   dry_run: False          # True: log what would be applied, change nothing
#
# G-code commands:
#   GET_HEAD_SHAPER                       report active head, live and stored values
#   SET_HEAD_SHAPER HEAD=1 SHAPER_TYPE=mzv SHAPER_FREQ=58.4 [DAMPING_RATIO=0.1]
#   SET_HEAD_SHAPER HEAD=1 SHAPER_FREQ_X=58.4 SHAPER_FREQ_Y=51.0
#   RELOAD_HEAD_SHAPER                    re-read the JSON file

import json
import logging
import os
import tempfile

AXES = ('x', 'y')
SHAPER_TYPES = ('zv', 'mzv', 'zvd', 'ei', '2hump_ei', '3hump_ei')
FREQ_MAX = 400.0
HEAD_MAX_INDEX = 3  # the U1 has four toolheads, T0..T3
# U1 extended firmware path (docs/data_persistence.md in the paxx12 repo);
# override with `json_path` in [u1_head_shaper] when the tree is elsewhere.
DEFAULT_JSON_PATH = '/home/lava/printer_data/config/shaper_per_head.json'


def validate_axis_entry(axis, entry):
    """Validate one axis entry and return a clean dict."""
    if not isinstance(entry, dict):
        raise ValueError('axis %s: entry must be an object' % axis)
    shaper_type = str(entry.get('type', '')).lower()
    if shaper_type not in SHAPER_TYPES:
        raise ValueError('axis %s: unknown shaper type %r' % (axis, entry.get('type')))
    freq = float(entry.get('freq', 0.0))
    # freq 0 is not a shaper: InputShaperParams.get_shaper() returns the "none"
    # shaper for it (input_shaper.py:53-54), which silently disables shaping on
    # that axis.  A stored entry must carry a real frequency.
    if not (0.0 < freq <= FREQ_MAX):
        raise ValueError('axis %s: freq %r must be > 0 and <= %g (0 would disable '
                         'shaping on that axis)' % (axis, freq, FREQ_MAX))
    damping = float(entry.get('damping_ratio', 0.1))
    if not (0.0 <= damping < 1.0):
        raise ValueError('axis %s: damping_ratio %r outside 0..1' % (axis, damping))
    return {'type': shaper_type, 'freq': freq, 'damping_ratio': damping}


def load_file(path):
    """Read shaper_per_head.json -> ({head_index: {'x': .., 'y': ..}}, stock or None).

    `stock` is an optional {"x": {...}, "y": {...}} block: the shaper the module
    falls back to for heads without an entry.  Without it the module uses the
    live shaper it sees at klippy:ready (the printer's stock calibration).
    Pin it when SHAPER_CALIBRATE has overwritten input_shaper.json, because the
    firmware's SHAPER_CALIBRATE calls SET_INPUT_SHAPER and that persists the
    measured head into the global file (input_shaper.py:223).

    Malformed heads are logged and skipped, never fatal.
    """
    # utf-8-sig: a file re-saved by Notepad/other Windows editors carries a BOM,
    # which plain utf-8 json.load rejects (the whole table would be dropped).
    with open(path, 'r', encoding='utf-8-sig') as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError('top level must be an object')
    src = raw.get('heads', raw)
    if not isinstance(src, dict):
        raise ValueError('"heads" must be an object')
    heads = {}
    for key, value in src.items():
        if key == 'stock':
            continue
        try:
            idx = int(key)
            if idx < 0:
                raise ValueError('negative head index')
            if idx > HEAD_MAX_INDEX:
                raise ValueError('head index %d is outside 0..%d' % (idx, HEAD_MAX_INDEX))
        except (TypeError, ValueError):
            logging.warning('u1_head_shaper: ignoring head key %r', key)
            continue
        try:
            if not isinstance(value, dict):
                raise ValueError('head entry must be an object')
            heads[idx] = {axis: validate_axis_entry(axis, value[axis]) for axis in AXES}
        except (KeyError, ValueError) as exc:
            logging.warning('u1_head_shaper: ignoring head %s: %s', key, exc)
    stock = None
    if isinstance(raw.get('stock'), dict):
        try:
            stock = {axis: validate_axis_entry(axis, raw['stock'][axis]) for axis in AXES}
        except (KeyError, ValueError) as exc:
            logging.warning('u1_head_shaper: ignoring stock block: %s', exc)
    return heads, stock


def load_heads(path):
    """Backwards-compatible helper: just the heads dict."""
    return load_file(path)[0]


class HeadShaper:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.gcode = self.printer.lookup_object('gcode')
        # paxx12 extended firmware: printer_data is /home/lava/printer_data
        default_path = DEFAULT_JSON_PATH
        self.json_path = os.path.expanduser(config.get('json_path', default_path))
        self.fallback = str(config.get('fallback', 'global')).lower()
        if self.fallback not in ('global', 'none'):
            raise config.error('fallback must be "global" or "none"')
        self.dry_run = config.getboolean('dry_run', False)
        self.heads = {}
        self.stock_override = None  # optional "stock" block from the JSON
        self.boot_global_params = None  # snapshot of the stock shaper at ready
        self.global_params = None   # active fallback stock shaper, per axis
        self.active = None          # active head index (int) or None
        self.applied = None         # head index whose shaper is applied, None = stock
        self._load_heads()
        self.printer.register_event_handler('klippy:ready', self._on_ready)
        self.printer.register_event_handler('extruder:activate_extruder', self._on_activate)
        self.gcode.register_command('GET_HEAD_SHAPER', self.cmd_GET_HEAD_SHAPER,
                                    desc=self.cmd_GET_HEAD_SHAPER_help)
        self.gcode.register_command('SET_HEAD_SHAPER', self.cmd_SET_HEAD_SHAPER,
                                    desc=self.cmd_SET_HEAD_SHAPER_help)
        self.gcode.register_command('RELOAD_HEAD_SHAPER', self.cmd_RELOAD_HEAD_SHAPER,
                                    desc=self.cmd_RELOAD_HEAD_SHAPER_help)

    # ---- state -----------------------------------------------------------
    def _input_shaper(self):
        return self.printer.lookup_object('input_shaper', None)

    def _load_heads(self):
        try:
            self.heads, self.stock_override = load_file(self.json_path)
        except FileNotFoundError:
            self.heads, self.stock_override = {}, None
            logging.info('u1_head_shaper: %s not found, no per-head shaper yet', self.json_path)
        except Exception as exc:
            self.heads, self.stock_override = {}, None
            logging.warning('u1_head_shaper: cannot read %s: %s', self.json_path, exc)

    def _snapshot_global(self):
        ish = self._input_shaper()
        if ish is None:
            return None
        snap = {}
        for shaper in ish.shapers:
            params = shaper.params
            snap[shaper.axis.lower()] = {
                'type': params.shaper_type,
                'freq': float(params.shaper_freq),
                'damping_ratio': float(params.damping_ratio),
            }
        return snap

    def _current_head(self):
        toolhead = self.printer.lookup_object('toolhead', None)
        if toolhead is None:
            return None
        extruder = toolhead.get_extruder()
        if extruder is None:
            return None
        idx = getattr(extruder, 'extruder_index', None)
        if idx is None:
            idx = getattr(extruder, 'extruder_num', None)
        if idx is None:
            name = getattr(extruder, 'name', 'extruder')
            tail = name[len('extruder'):] if name.startswith('extruder') else ''
            idx = int(tail) if tail.isdigit() else 0
        return int(idx)

    def _live_params(self):
        ish = self._input_shaper()
        if ish is None:
            return None
        out = {}
        for shaper in ish.shapers:
            params = shaper.params
            out[shaper.axis.lower()] = {
                'type': params.shaper_type,
                'freq': round(float(params.shaper_freq), 3),
                'damping_ratio': round(float(params.damping_ratio), 4),
            }
        return out

    # ---- applying --------------------------------------------------------
    def _apply_target(self, target, reason, revert_on_error=True):
        """Push target ({'x': entry, 'y': entry}) into the live input_shaper.

        Updates the shaper objects and calls _update_input_shaping() only.
        _save_input_shaper_params() is intentionally never called.
        """
        ish = self._input_shaper()
        if ish is None:
            logging.warning('u1_head_shaper: no [input_shaper] object, cannot apply (%s)', reason)
            return False
        if self.dry_run:
            logging.info('u1_head_shaper: dry_run, would apply %s (%s)', target, reason)
            return True
        for shaper in ish.shapers:
            entry = target.get(shaper.axis.lower())
            if entry is None:
                continue
            params = shaper.params
            params.shaper_type = entry['type']
            params.shaper_freq = float(entry['freq'])
            params.damping_ratio = float(entry.get('damping_ratio', 0.1))
            shaper.n, shaper.A, shaper.T = params.get_shaper()
        try:
            ish._update_input_shaping()
        except Exception:
            logging.exception('u1_head_shaper: shaper update failed (%s)', reason)
            if revert_on_error and self.global_params is not None:
                self._restore_global(reason + ': revert')
            return False
        logging.info('u1_head_shaper: applied %s (%s)', target, reason)
        return True

    def _restore_global(self, reason):
        if self.global_params is None:
            return False
        ok = self._apply_target(self.global_params, reason, revert_on_error=False)
        if ok:
            self.applied = None
        return ok

    # ---- events ----------------------------------------------------------
    def _on_ready(self):
        # InputShaper.connect() runs on klippy:connect, before klippy:ready.
        self.boot_global_params = self._snapshot_global()
        self.global_params = self.stock_override or self.boot_global_params
        self.active = self._current_head()
        if self.global_params is None:
            logging.warning('u1_head_shaper: [input_shaper] not found, module idle')
            return
        logging.info('u1_head_shaper: stock shaper %s (%s), %d head(s) stored in %s',
                     self.global_params,
                     'from json stock block' if self.stock_override else 'stock calibration at ready',
                     len(self.heads), self.json_path)
        # The firmware activates a toolhead before klippy:ready; honour it now.
        self._on_activate()

    def _on_activate(self, *args):
        head = self._current_head()
        self.active = head
        entry = self.heads.get(head) if head is not None else None
        if entry is not None:
            if self.applied == head and self._live_matches(entry):
                return  # same head again, shaper already in place: no extra update
            if self._apply_target(entry, 'activate T%s' % head):
                self.applied = None if self.dry_run else head
            else:
                self.applied = None
            return
        if self.fallback == 'global' and self.global_params is not None:
            if self.applied is not None or self._live_differs_from_global():
                self._restore_global('activate T%s: no entry, stock shaper' % head)
            return
        logging.info('u1_head_shaper: head %s has no entry (fallback=%s)', head, self.fallback)

    def _live_matches(self, entry):
        live = self._live_params()
        if live is None:
            return False
        for axis in AXES:
            want = entry.get(axis)
            have = live.get(axis, {})
            if not want:
                continue
            if (have.get('type'), round(float(have.get('freq', 0.0)), 2),
                    round(float(have.get('damping_ratio', 0.0)), 4)) != (
                    want['type'], round(float(want['freq']), 2),
                    round(float(want.get('damping_ratio', 0.1)), 4)):
                return False
        return True

    def _live_differs_from_global(self):
        live = self._live_params()
        if live is None or self.global_params is None:
            return False
        for axis in AXES:
            a, b = live.get(axis, {}), self.global_params.get(axis, {})
            if (a.get('type'), round(float(a.get('freq', 0.0)), 3),
                    round(float(a.get('damping_ratio', 0.1)), 4)) != (
                    b.get('type'), round(float(b.get('freq', 0.0)), 3),
                    round(float(b.get('damping_ratio', 0.1)), 4)):
                return True
        return False

    # ---- persistence -----------------------------------------------------
    def _save_heads(self):
        data = {
            'format': 1,
            'note': 'One input shaper per Snapmaker U1 toolhead. Written by u1_head_shaper.py',
            'heads': {str(k): {'x': v['x'], 'y': v['y']} for k, v in sorted(self.heads.items())},
        }
        if self.stock_override:
            data['stock'] = self.stock_override
        directory = os.path.dirname(os.path.abspath(self.json_path)) or '.'
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix='.shaper_per_head.', suffix='.json')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, indent=2, sort_keys=True)
                fh.write('\n')
            os.replace(tmp, self.json_path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ---- commands --------------------------------------------------------
    cmd_GET_HEAD_SHAPER_help = 'Report active head, live shaper and stored per-head shaper'
    def cmd_GET_HEAD_SHAPER(self, gcmd):
        lines = ['active head: %s' % ('T%s' % self.active if self.active is not None else 'unknown'),
                 'applied: %s' % ('T%s' % self.applied if self.applied is not None else 'stock (global)'),
                 'live: %s' % (self._live_params(),),
                 'stock: %s' % (self.global_params,),
                 'stored: %s' % (sorted(self.heads),)]
        for idx in sorted(self.heads):
            lines.append('  T%d: %s' % (idx, self.heads[idx]))
        gcmd.respond_info('\n'.join(lines))

    cmd_SET_HEAD_SHAPER_help = ('Store and apply a per-head shaper: '
                                'SET_HEAD_SHAPER HEAD=0 SHAPER_FREQ=58.4 [SHAPER_TYPE=mzv] '
                                '[DAMPING_RATIO=0.1] [SHAPER_FREQ_X=.. SHAPER_FREQ_Y=..]')
    def cmd_SET_HEAD_SHAPER(self, gcmd):
        head = gcmd.get_int('HEAD', None, minval=0, maxval=HEAD_MAX_INDEX)
        if head is None:
            raise gcmd.error('SET_HEAD_SHAPER needs HEAD=0..%d' % HEAD_MAX_INDEX)
        base_type = gcmd.get('SHAPER_TYPE', None)
        base_freq = gcmd.get_float('SHAPER_FREQ', None, minval=0., maxval=FREQ_MAX)
        base_damp = gcmd.get_float('DAMPING_RATIO', None, minval=0., maxval=0.99)
        # A new head needs a frequency for BOTH axes: a missing axis would default
        # to 0 Hz, and freq 0 is the firmware's "no shaper" (input_shaper.py:53).
        if head not in self.heads and base_freq is None:
            params = gcmd.get_command_parameters()
            missing = [axis.upper() for axis in AXES
                       if ('SHAPER_FREQ_' + axis.upper()) not in params]
            if missing:
                raise gcmd.error('SET_HEAD_SHAPER: T%d has no entry yet - give SHAPER_FREQ '
                                 '(both axes) or both SHAPER_FREQ_X and SHAPER_FREQ_Y '
                                 '(missing %s)'
                                 % (head, ', '.join('SHAPER_FREQ_' + m for m in missing)))
        entry = {'x': dict(self.heads.get(head, {}).get('x', {})),
                 'y': dict(self.heads.get(head, {}).get('y', {}))}
        for axis in AXES:
            cur = entry[axis]
            shaper_type = gcmd.get('SHAPER_TYPE_' + axis.upper(), base_type) or cur.get('type') or 'mzv'
            default_freq = base_freq if base_freq is not None else cur.get('freq', 0.0)
            freq = gcmd.get_float('SHAPER_FREQ_' + axis.upper(), default_freq,
                                  minval=0., maxval=FREQ_MAX)
            damping = gcmd.get_float('DAMPING_RATIO_' + axis.upper(),
                                     base_damp if base_damp is not None else cur.get('damping_ratio', 0.1),
                                     minval=0., maxval=0.99)
            try:
                entry[axis] = validate_axis_entry(
                    axis, {'type': shaper_type, 'freq': freq, 'damping_ratio': damping})
            except ValueError as exc:
                raise gcmd.error(str(exc))
        if self.dry_run:
            gcmd.respond_info('u1_head_shaper: dry_run, would store T%d: %s' % (head, entry))
            return
        previous = self.heads.get(head)
        self.heads[head] = entry
        try:
            self._save_heads()
        except OSError as exc:
            # do not leave memory and disk disagreeing when the file cannot be written
            if previous is None:
                self.heads.pop(head, None)
            else:
                self.heads[head] = previous
            raise gcmd.error('SET_HEAD_SHAPER: cannot write %s: %s' % (self.json_path, exc))
        gcmd.respond_info('u1_head_shaper: stored T%d: %s' % (head, entry))
        if self.active == head:
            if self._apply_target(entry, 'SET_HEAD_SHAPER T%d' % head):
                self.applied = None if self.dry_run else head
                gcmd.respond_info('u1_head_shaper: applied to live T%d' % head)
            else:
                self.applied = None

    cmd_RELOAD_HEAD_SHAPER_help = 'Re-read the per-head shaper JSON file'
    def cmd_RELOAD_HEAD_SHAPER(self, gcmd):
        self._load_heads()
        if self.boot_global_params is not None or self.stock_override is not None:
            self.global_params = self.stock_override or self.boot_global_params
        gcmd.respond_info('u1_head_shaper: loaded %d head(s): %s' % (len(self.heads), sorted(self.heads)))
        if self.active is not None:
            self._on_activate()


def load_config(config):
    return HeadShaper(config)
