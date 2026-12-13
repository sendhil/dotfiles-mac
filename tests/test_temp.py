import ctypes as C
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

_plugin = Path(__file__).resolve().parents[1] / 'sketchybar/.config/sketchybar/plugins/temp.py'
_spec = importlib.util.spec_from_file_location('temp_plugin', _plugin)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)


class _FakeIOKit:
    def __init__(self, smc_table):
        self.smc_table = smc_table
        self.keys = list(smc_table.keys())
        self.read_bytes_keys = []
        self.IOServiceMatching = self._fn()
        self.IOServiceGetMatchingService = self._fn(11)
        self.IOServiceOpen = self._fn(0)
        self.IOServiceClose = self._fn(0)
        self.IOObjectRelease = self._fn(0)
        self.IOConnectCallStructMethod = self._fn()

    @staticmethod
    def _fn(ret=0):
        class Fn:
            argtypes = []
            restype = None
            impl = None
            def __call__(self, *args):
                return self.impl(*args) if self.impl is not None else ret
        return Fn()

    def install(self):
        table = self.smc_table
        keys = self.keys
        read_bytes_keys = self.read_bytes_keys

        def open_fn(svc, task, t, conn_ref):
            conn_ref._obj.value = 77
            return 0

        def call_fn(conn, idx, inp, inp_sz, out, out_sz_ref):
            buf = bytearray(80)
            cmd = inp[42]
            if cmd == _module.SMC_CMD_READ_INDEX:
                i = struct.unpack('<I', inp[44:48])[0]
                buf[0:4] = keys[i][::-1]
            elif cmd == _module.SMC_CMD_READ_KEYINFO:
                kb = inp[0:4][::-1]
                if kb not in table:
                    buf[40] = 0x84
                else:
                    dtype, raw = table[kb]
                    struct.pack_into('<I', buf, 28, len(raw))
                    buf[32:36] = dtype[::-1]
            elif cmd == _module.SMC_CMD_READ_BYTES:
                kb = inp[0:4][::-1]
                read_bytes_keys.append(kb)
                if kb == b'#KEY':
                    raw = struct.pack('>I', len(keys))
                    buf[48:48 + len(raw)] = raw
                elif kb not in table:
                    buf[40] = 0x84
                else:
                    _, raw = table[kb]
                    buf[48:48 + len(raw)] = raw
            out.raw = bytes(buf)
            return 0

        self.IOServiceOpen.impl = open_fn
        self.IOConnectCallStructMethod.impl = call_fn
        return self


class TempWidgetTests(unittest.TestCase):
    def test_summarizes_apple_silicon_smc_sensors(self):
        readings = [
            ('Tp01', 84.0),
            ('Tp05', 86.0),
            ('Te04', 76.0),
            ('Tpx0', 98.0),
            ('Tg04', 72.0),
            ('TH0a', 31.0),
            ('TB0T', 31.0),
        ]
        summary = _module.summarize_sensors(readings)
        self.assertAlmostEqual(summary['cpu_avg_c'], 82.0)
        self.assertAlmostEqual(summary['cpu_max_c'], 86.0)
        self.assertAlmostEqual(summary['gpu_c'], 72.0)
        self.assertAlmostEqual(summary['ssd_c'], 31.0)
        self.assertAlmostEqual(summary['battery_c'], 31.0)

        props = _module.properties(summary)
        self.assertIn('drawing=on', props)
        self.assertIn('label=180°F', props)
        self.assertIn('icon.color=0xfff9e2af', props)

    def test_decodes_flt_and_sp78_smc_values(self):
        flt_raw = struct.pack('<f', 62.5)
        self.assertAlmostEqual(_module.decode_smc_value(b'flt ', flt_raw), 62.5)
        sp78_raw = struct.pack('>h', int(55.5 * 256))
        self.assertAlmostEqual(_module.decode_smc_value(b'sp78', sp78_raw), 55.5)
        neg_sp78 = struct.pack('>h', int(-10.25 * 256))
        self.assertAlmostEqual(_module.decode_smc_value(b'sp78', neg_sp78), -10.25)
        self.assertIsNone(_module.decode_smc_value(b'flt ', b'\x00\x00'))
        self.assertIsNone(_module.decode_smc_value(b'sp78', b'\x00'))
        self.assertIsNone(_module.decode_smc_value(b'ui32', b'\x00\x00\x00\x01'))

    def test_summarize_sensors_branches_and_non_cpu_rejection(self):
        intel = _module.summarize_sensors([('TC0P', 60.0), ('TC0D', 64.0), ('TG0P', 50.0)])
        self.assertAlmostEqual(intel['cpu_avg_c'], 62.0)
        self.assertAlmostEqual(intel['gpu_c'], 50.0)

        hid = _module.summarize_sensors([
            ('PMU tdie1', 0.0),
            ('PMU tdie2', float('nan')),
            ('PMU tdie3', 55.0),
            ('PMU tdie4', 57.0),
            ('NAND CH0 temp', 35.0),
        ])
        self.assertAlmostEqual(hid['cpu_avg_c'], 56.0)
        self.assertAlmostEqual(hid['ssd_c'], 35.0)

        tdev = _module.summarize_sensors([('PMU tdev1', 41.0), ('PMU tdev2', 43.0)])
        self.assertAlmostEqual(tdev['cpu_avg_c'], 42.0)

        self.assertIsNone(_module.summarize_sensors([('TB0T', 31.0), ('TH0a', 32.0), ('Tg04', 55.0)]))
        self.assertIsNone(_module.summarize_sensors([('Tp01', -127.0)]))

        # Power-gated P-core sentinels (<= 15C or repeated exact 40.0C) are ignored
        gated = _module.summarize_sensors([
            ('Tp00', 40.0), ('Tp01', 40.0), ('Tp2Q', 5.2),
            ('Te04', 55.0), ('Te05', 57.0),
        ])
        self.assertAlmostEqual(gated['cpu_avg_c'], 56.0)
        self.assertAlmostEqual(gated['cpu_max_c'], 57.0)

        self.assertEqual(_module.properties(None), ['drawing=on', 'icon.color=0xff6c7086', 'label=--'])

    def test_read_summary_falls_back_to_hid_when_smc_fails_or_lacks_cpu(self):
        with patch.object(_module, 'read_smc_temperatures', return_value=[('TB0T', 31.0)]), \
             patch.object(_module, 'read_hid_temperatures', return_value=[('PMU tdie1', 55.0)]):
            summary = _module.read_summary()
            self.assertAlmostEqual(summary['cpu_avg_c'], 55.0)

        with patch.object(_module, 'read_smc_temperatures', side_effect=AttributeError('missing')), \
             patch.object(_module, 'read_hid_temperatures', side_effect=OSError('unavailable')):
            self.assertIsNone(_module.read_summary())

    def test_smc_key_cache_roundtrip_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            cache_file = cache_dir / 'smc-temp-keys.json'
            with patch.object(_module, 'CACHE_DIR', cache_dir), \
                 patch.object(_module, 'SMC_CACHE', cache_file):
                _module._save_smc_key_cache(3514, {})
                self.assertFalse(cache_file.exists())

                _module._save_smc_key_cache(3514, {b'Tp01': (4, b'flt '), b'Te04': (2, b'sp78')})
                loaded = _module._load_smc_key_cache(3514)
                self.assertEqual(loaded, {b'Tp01': (4, b'flt '), b'Te04': (2, b'sp78')})

                self.assertIsNone(_module._load_smc_key_cache(9999))
                cache_file.write_text('["not-a-dict"]')
                self.assertIsNone(_module._load_smc_key_cache(3514))
                cache_file.write_text('{bad json')
                self.assertIsNone(_module._load_smc_key_cache(3514))

                cache_file.write_text(json.dumps({
                    'version': _module.SMC_CACHE_VERSION,
                    'total_keys': 3514,
                    'prefixes': _module._prefix_tag(),
                    'keys': {},
                }))
                self.assertIsNone(_module._load_smc_key_cache(3514))

    def test_read_smc_temperatures_cold_filter_popup_gating_and_self_heal(self):
        table = {
            b'Tp01': (b'flt ', struct.pack('<f', 75.0)),
            b'Tp02': (b'flt ', struct.pack('<f', 0.0)),  # idle power-gated core kept in cache
            b'Te04': (b'flt ', struct.pack('<f', 65.0)),
            b'Tpx0': (b'flt ', struct.pack('<f', 99.0)),
            b'TC0P': (b'flt ', struct.pack('<f', 60.0)),
            b'Tg04': (b'flt ', struct.pack('<f', 58.0)),
            b'TH0a': (b'flt ', struct.pack('<f', 32.0)),
            b'TB0T': (b'flt ', struct.pack('<f', 30.0)),
            b'TpXX': (b'ui32', b'\x00\x00\x00\x01'),
        }
        fake_io = _FakeIOKit(table).install()
        fake_libc = type('FakeLibc', (), {'mach_task_self': _FakeIOKit._fn(1)})()

        def fake_cdll(path):
            return fake_io if path and 'IOKit' in path else fake_libc

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            cache_file = cache_dir / 'smc-temp-keys.json'
            with patch.object(_module, 'CACHE_DIR', cache_dir), \
                 patch.object(_module, 'SMC_CACHE', cache_file), \
                 patch.object(C, 'CDLL', side_effect=fake_cdll):
                # Cold scan filters out unused Tpx0 / TC0P / TpXX from saved cache
                cold = _module.read_smc_temperatures(include_popup=False)
                self.assertEqual([k for k, _ in cold], ['Tp01', 'Te04', 'Tpx0', 'TC0P'])
                saved = json.loads(cache_file.read_text())['keys']
                self.assertEqual(set(saved.keys()), {'Tp01', 'Tp02', 'Te04', 'Tg04', 'TH0a', 'TB0T'})

                # Power-gated Tp02 becomes active later and is included without rescanning
                table[b'Tp02'] = (b'flt ', struct.pack('<f', 85.0))
                fake_io.read_bytes_keys.clear()
                warm_cpu = _module.read_smc_temperatures(include_popup=False)
                self.assertEqual([k for k, _ in warm_cpu], ['Tp01', 'Tp02', 'Te04'])
                self.assertEqual(fake_io.read_bytes_keys, [b'#KEY', b'Tp01', b'Tp02', b'Te04'])

                # Warm poll with include_popup=True reads secondary sensors too
                fake_io.read_bytes_keys.clear()
                warm_all = _module.read_smc_temperatures(include_popup=True)
                self.assertEqual([k for k, _ in warm_all], ['Tp01', 'Tp02', 'Te04', 'Tg04', 'TH0a', 'TB0T'])

                # Stale cache returning no valid CPU reading self-heals by unlinking cache
                table[b'Tp01'] = (b'flt ', struct.pack('<f', 0.0))
                table[b'Tp02'] = (b'flt ', struct.pack('<f', 0.0))
                table[b'Te04'] = (b'flt ', struct.pack('<f', 0.0))
                self.assertEqual(_module.read_smc_temperatures(include_popup=False), [])
                self.assertFalse(cache_file.exists())

    def test_smc_read_key_uses_key_info_cache_without_keyinfo_call(self):
        calls = []
        raw_flt = struct.pack('<f', 71.25)

        def fake_call(io, conn, inp, out=None, size=None):
            calls.append(inp[42])
            buf = bytearray(80)
            buf[48:52] = raw_flt
            return bytes(buf)

        with patch.object(_module, '_smc_call', side_effect=fake_call):
            dt, raw = _module._smc_read_key(None, None, b'Tp01', key_info_cache={b'Tp01': (4, b'flt ')})
        self.assertEqual(calls, [_module.SMC_CMD_READ_BYTES])
        self.assertEqual(dt, b'flt ')
        self.assertEqual(raw, raw_flt)

    def test_color_thresholds(self):
        self.assertEqual(_module.temp_color(74.9), '0xffa6e3a1')
        self.assertEqual(_module.temp_color(75.0), '0xfff9e2af')
        self.assertEqual(_module.temp_color(87.9), '0xfff9e2af')
        self.assertEqual(_module.temp_color(88.0), '0xfffab387')
        self.assertEqual(_module.temp_color(95.9), '0xfffab387')
        self.assertEqual(_module.temp_color(96.0), '0xfff38ba8')

    def test_popup_items_format_and_hide_missing_secondary_sensors(self):
        summary = {'cpu_avg_c': 84.0, 'cpu_max_c': 95.0, 'gpu_c': 73.0, 'ssd_c': 35.0, 'battery_c': None}
        args = _module.popup_items(summary, 'mocha.temp')
        self.assertIn('label=CPU: 183°F (peak 203°F)', args)
        self.assertIn('label=GPU: 163°F', args)
        self.assertIn('label=SSD: 95°F', args)
        bat_idx = args.index('mocha.temp.bat')
        self.assertEqual(args[bat_idx + 1], 'drawing=off')

    def test_main_handles_mouse_exit_empty_summary_and_popup_flag(self):
        with patch.dict('os.environ', {'NAME': 'mocha.temp', 'SENDER': 'mouse.exited.global'}), \
             patch.object(_module.subprocess, 'run') as mock_run:
            _module.main()
            mock_run.assert_called_once_with(
                [_module.SBAR, '--set', 'mocha.temp', 'popup.drawing=off'],
                check=False,
                timeout=5,
            )

        with patch.dict('os.environ', {'NAME': 'mocha.temp', 'SENDER': 'routine'}), \
             patch.object(_module, 'read_summary', return_value=None), \
             patch.object(_module.subprocess, 'run') as mock_run, \
             patch.object(_module.sys, 'argv', ['temp.py']):
            _module.main()
            mock_run.assert_called_once_with(
                [_module.SBAR, '--set', 'mocha.temp', 'drawing=on', 'icon.color=0xff6c7086', 'label=--'],
                check=False,
                timeout=5,
            )

        summary = {'cpu_avg_c': 80.0, 'cpu_max_c': 90.0, 'gpu_c': 65.0, 'ssd_c': 32.0, 'battery_c': 30.0}
        with patch.dict('os.environ', {'NAME': 'mocha.temp', 'SENDER': 'mouse.clicked'}), \
             patch.object(_module, 'read_summary', return_value=summary) as mock_read, \
             patch.object(_module.subprocess, 'run') as mock_run, \
             patch.object(_module.sys, 'argv', ['temp.py', '--popup']):
            _module.main()
            mock_read.assert_called_once_with(include_popup=True)
            cmd = mock_run.call_args.args[0]
            self.assertIn('mocha.temp.gpu', cmd)


if __name__ == '__main__':
    unittest.main()
