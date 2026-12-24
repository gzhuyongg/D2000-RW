# -*- coding: utf-8 -*-
"""诊断 FTDI 设备状态：枚举 + 尝试打开（结果写 UTF-8 文件）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ctypes import byref, c_void_p, c_ulong, create_string_buffer
from ftdi_smbus import FT_OK, load_d2xx_dll

out = []
def say(msg):
    out.append(str(msg))

dll, src = load_d2xx_dll()
say("D2XX: %s" % src)

num = c_ulong(0)
st = dll.FT_CreateDeviceInfoList(byref(num))
say("CreateDeviceInfoList status=%d count=%d" % (st, num.value))

flags = c_ulong(0); typ = c_ulong(0); chid = c_ulong(0); locid = c_ulong(0)
sn = create_string_buffer(64); desc = create_string_buffer(64)
for i in range(num.value):
    hp = c_void_p()
    st = dll.FT_GetDeviceInfoDetail(c_ulong(i), byref(flags), byref(typ),
                                    byref(chid), byref(locid), sn, desc, byref(hp))
    say("  [%d] st=%d flags=0x%04X desc=%s sn=%s port_open=%s"
        % (i, st, flags.value, desc.value.decode(errors="replace"),
           sn.value.decode(errors="replace"), bool(flags.value & 2)))

h = c_void_p()
for i in range(num.value):
    st = dll.FT_Open(i, byref(h))
    say("FT_Open(%d) status=%d ok=%s" % (i, st, bool(h.value)))
    if st == FT_OK and h.value:
        dll.FT_Close(h)
        h = c_void_p()

base = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(base, "diag_out3.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print("\n".join(out))
