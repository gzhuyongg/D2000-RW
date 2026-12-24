# -*- coding: utf-8 -*-
"""FT4222 SPI 读取缓冲区语义试验"""
import ctypes
import os
import sys
from ctypes import POINTER, byref, c_int, c_ubyte, c_uint16, c_void_p

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ftdi_smbus as fs

out = []
def log(s):
    out.append(str(s))

d2xx, _ = fs.load_d2xx_dll()
lib, _src = fs.load_ft4222_dll()
lib.FT4222_GetMaxTransferSize.argtypes = [c_void_p, POINTER(c_uint16)]
lib.FT4222_GetMaxTransferSize.restype = c_int
lib.FT4222_SPIMaster_SingleRead.argtypes = [c_void_p, POINTER(c_ubyte), c_uint16,
                                            POINTER(c_uint16), c_ubyte]
lib.FT4222_SPIMaster_SingleRead.restype = c_int

h = c_void_p()
log("FT_Open st=%d" % d2xx.FT_Open(0, byref(h)))
mts = c_uint16(0)
log("GetMaxTransferSize st=%d size=%d" % (lib.FT4222_GetMaxTransferSize(h, byref(mts)), mts.value))
log("SPI init st=%d" % lib.FT4222_SPIMaster_Init(h, c_int(1), c_int(6), c_int(0), c_int(0), c_ubyte(0x01)))

# 1) SingleWrite 地址，再 SingleRead
w = (c_ubyte * 1)(0x80)
got = c_uint16(0)
log("SingleWrite st=%d" % lib.FT4222_SPIMaster_SingleWrite(h, w, c_uint16(1), byref(got), c_ubyte(0)))

for extra in (0, 1):
    n = 4
    total = 1 + n + extra
    rbuf = (c_ubyte * total)()
    wb = (c_ubyte * 1)(0x80)
    g = c_uint16(0)
    st = lib.FT4222_SPIMaster_MultiReadWrite(h, rbuf, wb, c_ubyte(1), c_uint16(0),
                                             c_uint16(n + extra), byref(g))
    log("MultiRead single=1 multiRead=%d buf=%d -> st=%d got=%d data=%s"
        % (n + extra, total, st, g.value, bytes(rbuf[:g.value]).hex(" ")))

    rbuf2 = (c_ubyte * total)()
    g2 = c_uint16(0)
    st2 = lib.FT4222_SPIMaster_SingleRead(h, rbuf2, c_uint16(n + extra), byref(g2), c_ubyte(1))
    log("SingleRead  n=%d buf=%d -> st=%d got=%d data=%s"
        % (n + extra, total, st2, g2.value, bytes(rbuf2[:g2.value]).hex(" ")))

d2xx.FT_Close(h)
with open(os.path.join(HERE, "spi2_out.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out))
