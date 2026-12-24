# -*- coding: utf-8 -*-
"""检查当前加载的 ftd2xx.dll 版本，并用 FT_GetDeviceInfoDetail 重新枚举。"""
import ctypes
from ctypes import byref, c_char_p, c_int, c_ulong, c_ubyte, c_void_p, create_string_buffer

import ftdi_smbus as fs

out = []


def log(m):
    print(m)
    out.append(m)


dll, src = fs.load_d2xx_dll()
log("dll path: %s" % src)

libver = c_ulong(0)
st = dll.FT_GetLibraryVersion(byref(libver))
log("FT_GetLibraryVersion st=%d ver=%d.%d.%d" % (st, libver.value >> 16,
                                                 (libver.value >> 8) & 0xFF,
                                                 libver.value & 0xFF))

num = c_ulong(0)
dll.FT_CreateDeviceInfoList(byref(num))
log("device count=%d" % num.value)
for i in range(max(1, num.value)):
    flags = c_ulong(0)
    typ = c_ulong(0)
    devid = c_ulong(0)
    locid = c_ulong(0)
    sn = create_string_buffer(16)
    desc = create_string_buffer(64)
    h = c_void_p()
    st = dll.FT_GetDeviceInfoDetail(c_ulong(i), byref(flags), byref(typ),
                                    byref(devid), byref(locid), sn, desc, byref(h))
    log("  [%d] st=%d flags=0x%X type=0x%X devid=0x%08X loc=0x%X sn=%r desc=%r handle_open=%s"
        % (i, st, flags.value, typ.value, devid.value, locid.value,
           sn.value.decode("ascii", "replace"), desc.value.decode("ascii", "replace"),
           bool(h)))

open("ft4222_diag_out.txt", "w", encoding="utf-8").write("\n".join(out))
