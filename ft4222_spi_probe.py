# -*- coding: utf-8 -*-
"""FT4222 SPI 初始化参数试验（排 status=6 INVALID_PARAMETER）"""
import ctypes
import os
import sys
from ctypes import POINTER, byref, c_int, c_ubyte, c_uint16, c_uint32, c_void_p

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ftdi_smbus as fs

out = []
def log(s):
    out.append(str(s))

d2xx, _ = fs.load_d2xx_dll()
lib, src = fs.load_ft4222_dll()
log("libFT4222: %s" % src)

h = c_void_p()
st = d2xx.FT_Open(0, byref(h))
log("FT_Open st=%d" % st)

log("SPI_Reset st=%d" % lib.FT4222_SPI_Reset(h))
for smode in (0,):
    for div in (5, 4, 6):
        for sso in (0x01, 0x00):
            st = lib.FT4222_SPIMaster_Init(h, c_int(smode), c_int(div), c_int(0), c_int(0), c_ubyte(sso))
            log("SPIMaster_Init(mode=%d div=%d cpol=0 cpha=0 sso=0x%02X) st=%d"
                % (smode, div, sso, st))
            if st == 0:
                rbuf = (c_ubyte * 8)()
                wbuf = (c_ubyte * 1)(0x80)
                got = c_uint16(0)
                st2 = lib.FT4222_SPIMaster_MultiReadWrite(h, rbuf, wbuf, c_ubyte(1),
                                                          c_uint16(0), c_uint16(8), byref(got))
                log("   MultiReadWrite st=%d got=%d data=%s"
                    % (st2, got.value, bytes(rbuf[:got.value]).hex(" ")))
                lib.FT4222_SPI_Reset(h)

# 先 I2C 再 SPI（同一进程内切换）验证是否互斥
log("I2C init st=%d" % lib.FT4222_I2CMaster_Init(h, c_uint32(100)))
log("after I2C, SPI init st=%d" % lib.FT4222_SPIMaster_Init(h, c_int(0), c_int(5), c_int(0), c_int(0), c_ubyte(0x01)))

d2xx.FT_Close(h)
with open(os.path.join(HERE, "ft4222_spi_out.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out))
