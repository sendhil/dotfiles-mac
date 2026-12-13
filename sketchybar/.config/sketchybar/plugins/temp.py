#!/usr/bin/env python3
"""macOS AppleSMC (with IOHID fallback) temperature widget for SketchyBar. Python stdlib only."""
import ctypes as C
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys

SBAR = 'sketchybar'
CACHE_DIR = Path.home() / 'Library/Caches/dotfiles-sketchybar'
SMC_CACHE = CACHE_DIR / 'smc-temp-keys.json'
SMC_CACHE_VERSION = 4

CF_UTF8 = 0x08000100
CF_NUMBER_SINT32 = 3
HID_TEMP_EVENT = 15
HID_TEMP_FIELD = 15 << 16

SMC_KERNEL_INDEX = 2
SMC_CMD_READ_BYTES = 5
SMC_CMD_READ_INDEX = 8
SMC_CMD_READ_KEYINFO = 9
SMC_PREFIXES = (b'Tp', b'Te', b'Tg', b'TC', b'TG', b'TH', b'TB')
SMC_CPU_PREFIXES = (b'Tp', b'Te', b'TC')
SMC_TEMP_TYPES = (b'flt ', b'sp78')


def c_to_f(celsius):
    return celsius * 9.0 / 5.0 + 32.0


def temp_color(celsius):
    if celsius >= 96:
        return '0xfff38ba8'
    if celsius >= 88:
        return '0xfffab387'
    if celsius >= 75:
        return '0xfff9e2af'
    return '0xffa6e3a1'


def decode_smc_value(data_type, raw):
    if data_type == b'flt ' and len(raw) == 4:
        return struct.unpack('<f', raw)[0]
    if data_type == b'sp78' and len(raw) == 2:
        return struct.unpack('>h', raw)[0] / 256.0
    return None


def _smc_call(io, conn, inp, out=None, size=None):
    if out is None:
        out = C.create_string_buffer(80)
    if size is None:
        size = C.c_size_t(80)
    else:
        size.value = 80
    kr = io.IOConnectCallStructMethod(conn, SMC_KERNEL_INDEX, bytes(inp), 80, out, C.byref(size))
    if kr != 0 or out.raw[40] != 0:
        return None
    return out.raw


def _smc_read_key(io, conn, key_bytes, key_info_cache=None, out=None, size=None):
    if key_info_cache is not None and key_bytes in key_info_cache:
        data_size, data_type = key_info_cache[key_bytes]
    else:
        inp = bytearray(80)
        inp[0:4] = key_bytes[::-1]
        inp[42] = SMC_CMD_READ_KEYINFO
        inf = _smc_call(io, conn, inp, out=out, size=size)
        if not inf:
            return None, None
        data_size = struct.unpack('<I', inf[28:32])[0]
        data_type = inf[32:36][::-1]
        if key_info_cache is not None:
            key_info_cache[key_bytes] = (data_size, data_type)
    if data_size == 0 or data_size > 32:
        return data_type, None
    inp = bytearray(80)
    inp[0:4] = key_bytes[::-1]
    struct.pack_into('<I', inp, 28, data_size)
    inp[42] = SMC_CMD_READ_BYTES
    res = _smc_call(io, conn, inp, out=out, size=size)
    if not res:
        return data_type, None
    return data_type, res[48:48 + data_size]


def _prefix_tag():
    return [p.decode('latin1') for p in SMC_PREFIXES]


def _load_smc_key_cache(total_keys):
    try:
        data = json.loads(SMC_CACHE.read_text())
        if (
            not isinstance(data, dict)
            or data.get('version') != SMC_CACHE_VERSION
            or data.get('total_keys') != total_keys
            or data.get('prefixes') != _prefix_tag()
        ):
            return None
        entries = data.get('keys')
        if not isinstance(entries, dict) or not entries:
            return None
        cache = {}
        for k, meta in entries.items():
            if not (isinstance(k, str) and len(k) == 4 and isinstance(meta, list) and len(meta) == 2):
                return None
            dsz, dtype = meta
            if type(dsz) is not int or not (1 <= dsz <= 32) or not isinstance(dtype, str) or len(dtype) != 4:
                return None
            cache[k.encode('latin1')] = (dsz, dtype.encode('latin1'))
        return cache or None
    except (OSError, ValueError, UnicodeEncodeError):
        return None


def _save_smc_key_cache(total_keys, key_info_cache):
    if not key_info_cache:
        return
    try:
        CACHE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = SMC_CACHE.with_name(f'{SMC_CACHE.name}.{os.getpid()}.tmp')
        payload = {
            'version': SMC_CACHE_VERSION,
            'total_keys': total_keys,
            'prefixes': _prefix_tag(),
            'keys': {
                kb.decode('latin1'): [dsz, dt.decode('latin1')]
                for kb, (dsz, dt) in key_info_cache.items()
            },
        }
        tmp.write_text(json.dumps(payload))
        tmp.replace(SMC_CACHE)
    except OSError:
        pass


def _is_plain_cpu_key(key_bytes):
    return key_bytes[:2] in (b'Tp', b'Te') and key_bytes[:3] not in (b'Tpx', b'Tex')


def _is_any_cpu_key(key_bytes):
    return key_bytes[:2] in SMC_CPU_PREFIXES


def read_smc_temperatures(include_popup=False):
    """Return list of (smc_key, celsius) from AppleSMC without sudo."""
    io = C.CDLL('/System/Library/Frameworks/IOKit.framework/IOKit')
    libc = C.CDLL(None)
    P = C.c_void_p

    libc.mach_task_self.argtypes = []
    libc.mach_task_self.restype = C.c_uint32
    io.IOServiceMatching.argtypes = [C.c_char_p]
    io.IOServiceMatching.restype = P
    io.IOServiceGetMatchingService.argtypes = [C.c_uint32, P]
    io.IOServiceGetMatchingService.restype = C.c_uint32
    io.IOServiceOpen.argtypes = [C.c_uint32, C.c_uint32, C.c_uint32, C.POINTER(C.c_uint32)]
    io.IOServiceOpen.restype = C.c_int32
    io.IOServiceClose.argtypes = [C.c_uint32]
    io.IOServiceClose.restype = C.c_int32
    io.IOObjectRelease.argtypes = [C.c_uint32]
    io.IOObjectRelease.restype = C.c_int32
    io.IOConnectCallStructMethod.argtypes = [C.c_uint32, C.c_uint32, P, C.c_size_t, P, C.POINTER(C.c_size_t)]
    io.IOConnectCallStructMethod.restype = C.c_int32

    service = io.IOServiceGetMatchingService(0, io.IOServiceMatching(b'AppleSMC'))
    if not service:
        return []
    conn = C.c_uint32(0)
    try:
        if io.IOServiceOpen(service, libc.mach_task_self(), 0, C.byref(conn)) != 0:
            return []
    finally:
        io.IOObjectRelease(service)

    readings = []
    out = C.create_string_buffer(80)
    size = C.c_size_t(80)
    try:
        _, raw_count = _smc_read_key(io, conn, b'#KEY', key_info_cache={b'#KEY': (4, b'ui32')}, out=out, size=size)
        if not raw_count or len(raw_count) != 4:
            return []
        total_keys = struct.unpack('>I', raw_count)[0]
        key_info_cache = _load_smc_key_cache(total_keys)
        if key_info_cache is None:
            candidate_keys = []
            inp = bytearray(80)
            inp[42] = SMC_CMD_READ_INDEX
            for idx in range(total_keys):
                struct.pack_into('<I', inp, 44, idx)
                res = _smc_call(io, conn, inp, out=out, size=size)
                if res:
                    kb = res[0:4][::-1]
                    if kb[:2] in SMC_PREFIXES:
                        candidate_keys.append(kb)
            key_info_cache = {}
            temp_cache = {}
            all_readings = []
            for kb in candidate_keys:
                dt, raw = _smc_read_key(io, conn, kb, key_info_cache=key_info_cache, out=out, size=size)
                if dt not in SMC_TEMP_TYPES or kb not in key_info_cache:
                    continue
                dsz, _ = key_info_cache[kb]
                if not (1 <= dsz <= 32):
                    continue
                temp_cache[kb] = key_info_cache[kb]
                if not raw:
                    continue
                val = decode_smc_value(dt, raw)
                if val is not None and math.isfinite(val) and 15.0 < val < 130.0:
                    all_readings.append((kb, val))
            has_plain_cpu = any(_is_plain_cpu_key(kb) for kb in temp_cache)
            if has_plain_cpu:
                temp_cache = {
                    kb: meta for kb, meta in temp_cache.items()
                    if _is_plain_cpu_key(kb) or not _is_any_cpu_key(kb)
                }
            _save_smc_key_cache(total_keys, temp_cache)
            return [
                (kb.decode('latin1', errors='replace'), val)
                for kb, val in all_readings
                if include_popup or _is_any_cpu_key(kb)
            ]

        has_cpu_reading = False
        for kb in key_info_cache:
            if not include_popup and not _is_any_cpu_key(kb):
                continue
            dt, raw = _smc_read_key(io, conn, kb, key_info_cache=key_info_cache, out=out, size=size)
            if not raw:
                continue
            val = decode_smc_value(dt, raw)
            if val is not None and math.isfinite(val) and 15.0 < val < 130.0:
                if _is_any_cpu_key(kb):
                    has_cpu_reading = True
                readings.append((kb.decode('latin1', errors='replace'), val))
        if not has_cpu_reading:
            try:
                SMC_CACHE.unlink(missing_ok=True)
            except OSError:
                pass
            return []
    finally:
        if conn.value:
            io.IOServiceClose(conn.value)
    return readings


def read_hid_temperatures():
    """Fallback: return list of (product_name, celsius) from IOHIDEventSystemClient."""
    cf = C.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    io = C.CDLL('/System/Library/Frameworks/IOKit.framework/IOKit')
    P = C.c_void_p

    cf.CFRelease.argtypes = [P]
    cf.CFGetTypeID.argtypes = [P]
    cf.CFGetTypeID.restype = C.c_ulong
    cf.CFStringGetTypeID.argtypes = []
    cf.CFStringGetTypeID.restype = C.c_ulong
    cf.CFDictionaryCreateMutable.argtypes = [P, C.c_long, P, P]
    cf.CFDictionaryCreateMutable.restype = P
    cf.CFDictionarySetValue.argtypes = [P, P, P]
    cf.CFNumberCreate.argtypes = [P, C.c_long, P]
    cf.CFNumberCreate.restype = P
    cf.CFStringCreateWithCString.argtypes = [P, C.c_char_p, C.c_uint32]
    cf.CFStringCreateWithCString.restype = P
    cf.CFStringGetCString.argtypes = [P, C.c_char_p, C.c_long, C.c_uint32]
    cf.CFStringGetCString.restype = C.c_bool
    cf.CFArrayGetCount.argtypes = [P]
    cf.CFArrayGetCount.restype = C.c_long
    cf.CFArrayGetValueAtIndex.argtypes = [P, C.c_long]
    cf.CFArrayGetValueAtIndex.restype = P

    io.IOHIDEventSystemClientCreate.argtypes = [P]
    io.IOHIDEventSystemClientCreate.restype = P
    io.IOHIDEventSystemClientSetMatching.argtypes = [P, P]
    io.IOHIDEventSystemClientCopyServices.argtypes = [P]
    io.IOHIDEventSystemClientCopyServices.restype = P
    io.IOHIDServiceClientCopyProperty.argtypes = [P, P]
    io.IOHIDServiceClientCopyProperty.restype = P
    io.IOHIDServiceClientCopyEvent.argtypes = [P, C.c_int64, P, C.c_uint32]
    io.IOHIDServiceClientCopyEvent.restype = P
    io.IOHIDEventGetFloatValue.argtypes = [P, C.c_uint32]
    io.IOHIDEventGetFloatValue.restype = C.c_double

    def cfstr(text):
        return cf.CFStringCreateWithCString(None, text.encode('utf-8'), CF_UTF8)

    client = io.IOHIDEventSystemClientCreate(None)
    if not client:
        return []

    readings = []
    matching = services = k_page = k_usage = v_page = v_usage = k_product = None
    try:
        key_cb = C.addressof(C.c_byte.in_dll(cf, 'kCFTypeDictionaryKeyCallBacks'))
        val_cb = C.addressof(C.c_byte.in_dll(cf, 'kCFTypeDictionaryValueCallBacks'))
        k_page = cfstr('PrimaryUsagePage')
        k_usage = cfstr('PrimaryUsage')
        k_product = cfstr('Product')
        page_num = C.c_int32(0xff00)
        usage_num = C.c_int32(5)
        v_page = cf.CFNumberCreate(None, CF_NUMBER_SINT32, C.byref(page_num))
        v_usage = cf.CFNumberCreate(None, CF_NUMBER_SINT32, C.byref(usage_num))
        matching = cf.CFDictionaryCreateMutable(None, 0, key_cb, val_cb)
        cf.CFDictionarySetValue(matching, k_page, v_page)
        cf.CFDictionarySetValue(matching, k_usage, v_usage)
        io.IOHIDEventSystemClientSetMatching(client, matching)

        services = io.IOHIDEventSystemClientCopyServices(client)
        if not services:
            return []
        str_type_id = cf.CFStringGetTypeID()
        buf = C.create_string_buffer(256)
        for i in range(cf.CFArrayGetCount(services)):
            svc = cf.CFArrayGetValueAtIndex(services, i)
            if not svc:
                continue
            ev = io.IOHIDServiceClientCopyEvent(svc, HID_TEMP_EVENT, None, 0)
            if not ev:
                continue
            try:
                temp = io.IOHIDEventGetFloatValue(ev, HID_TEMP_FIELD)
            finally:
                cf.CFRelease(ev)
            if not (math.isfinite(temp) and 15.0 < temp < 130.0):
                continue
            name = 'sensor'
            prop = io.IOHIDServiceClientCopyProperty(svc, k_product)
            if prop:
                try:
                    if cf.CFGetTypeID(prop) == str_type_id and cf.CFStringGetCString(prop, buf, len(buf), CF_UTF8):
                        name = buf.value.decode('utf-8', errors='replace')
                finally:
                    cf.CFRelease(prop)
            readings.append((name, temp))
    finally:
        for ref in (services, matching, k_page, k_usage, k_product, v_page, v_usage, client):
            if ref:
                cf.CFRelease(ref)
    return readings


def summarize_sensors(readings):
    """Aggregate raw (name, celsius) pairs into cpu_avg, cpu_max, gpu, ssd, battery."""
    clean = [(n, float(v)) for n, v in readings if math.isfinite(v) and 15.0 < v < 130.0]
    if not clean:
        return None

    # Apple Silicon SMC core sensors (Tp* P-cores, Te* E-cores) excluding aggregate Tpx*/Tex*
    # and power-gated P-core cluster sentinel readings (<= 15C or repeated exact 40.0C).
    tp_vals = [v for n, v in clean if n.startswith('Tp') and not n.startswith('Tpx')]
    if sum(v == 40.0 for v in tp_vals) >= 2:
        tp_vals = [v for v in tp_vals if v != 40.0]
    te_vals = [v for n, v in clean if n.startswith('Te') and not n.startswith('Tex')]
    cpu_vals = tp_vals + te_vals
    if not cpu_vals:
        cpu_vals = [v for n, v in clean if n.startswith(('Tp', 'Te'))]
    if not cpu_vals:
        # Intel SMC CPU proximity / die keys (TC0P, TC0D, TC0E, TC0F, TCXC)
        cpu_vals = [v for n, v in clean if n.startswith('TC') and len(n) == 4]
    if not cpu_vals:
        # IOHID fallback (PMU tdie* / PMU tdev*)
        cpu_vals = [v for n, v in clean if n.startswith('PMU tdie')]
    if not cpu_vals:
        cpu_vals = [v for n, v in clean if 'die' in n.lower() or 'cpu' in n.lower()]
    if not cpu_vals:
        cpu_vals = [v for n, v in clean if n.startswith('PMU tdev')]
    if not cpu_vals:
        return None

    gpu_vals = [v for n, v in clean if n.startswith(('Tg', 'TG'))]
    ssd_vals = [v for n, v in clean if n.startswith('TH') or 'nand' in n.lower() or 'ssd' in n.lower()]
    bat_vals = [v for n, v in clean if n.startswith('TB') or 'battery' in n.lower()]

    return {
        'cpu_avg_c': sum(cpu_vals) / len(cpu_vals),
        'cpu_max_c': max(cpu_vals),
        'gpu_c': sum(gpu_vals) / len(gpu_vals) if gpu_vals else None,
        'ssd_c': sum(ssd_vals) / len(ssd_vals) if ssd_vals else None,
        'battery_c': sum(bat_vals) / len(bat_vals) if bat_vals else None,
    }


def properties(summary):
    if not summary:
        return ['drawing=on', 'icon.color=0xff6c7086', 'label=--']
    avg_c = summary['cpu_avg_c']
    avg_f = round(c_to_f(avg_c))
    return [
        'drawing=on',
        f'icon.color={temp_color(avg_c)}',
        f'label={avg_f}°F',
    ]


def popup_items(summary, item_name):
    if not summary:
        return []
    avg_f = round(c_to_f(summary['cpu_avg_c']))
    max_f = round(c_to_f(summary['cpu_max_c']))
    args = [
        '--set', f'{item_name}.cpu',
        f'label=CPU: {avg_f}°F (peak {max_f}°F)',
        f'icon.color={temp_color(summary["cpu_avg_c"])}',
    ]
    for key, label in (('gpu_c', 'GPU'), ('ssd_c', 'SSD'), ('battery_c', 'Battery')):
        suffix = 'bat' if key == 'battery_c' else key.split('_')[0]
        val = summary.get(key)
        if val is not None:
            args += ['--set', f'{item_name}.{suffix}', 'drawing=on', f'label={label}: {round(c_to_f(val))}°F']
        else:
            args += ['--set', f'{item_name}.{suffix}', 'drawing=off']
    return args


def read_summary(include_popup=False):
    try:
        smc = read_smc_temperatures(include_popup=include_popup)
    except (OSError, AttributeError):
        smc = []
    summary = summarize_sensors(smc)
    if summary:
        return summary
    try:
        return summarize_sensors(read_hid_temperatures())
    except (OSError, AttributeError):
        return None


def main():
    item_name = os.environ.get('NAME', 'mocha.temp')
    if '--dump' in sys.argv:
        print(read_summary(include_popup=True))
        return

    if os.environ.get('SENDER') == 'mouse.exited.global':
        subprocess.run([SBAR, '--set', item_name, 'popup.drawing=off'], check=False, timeout=5)
        return

    include_popup = '--popup' in sys.argv
    summary = read_summary(include_popup=include_popup)
    args = ['--set', item_name, *properties(summary)]
    if include_popup:
        args += popup_items(summary, item_name)
    subprocess.run([SBAR, *args], check=False, timeout=5)


if __name__ == '__main__':
    main()
