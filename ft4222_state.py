# -*- coding: utf-8 -*-
"""FT4222 芯片状态查询：mode / version / clock / 各模式下 SPI 初始化"""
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

lib.FT4222_GetVersion.argtypes = [c_void_p, POINTER(c_uint32)]
lib.FT4222_GetVersion.restype = c_int
lib.FT4222_GetChipMode.argtypes = [c_void_p, POINTER(c_ubyte)]
lib.FT4222_GetChipMode.restype = c_int
lib.FT4222_GetClock.argtypes = [c_void_p, POINTER(c_int)]
lib.FT4222_GetClock.restype = c_int
lib.FT4222_UnInitialize.argtypes = [c_void_p]
lib.FT4222_UnInitialize.restype = c_int

h = c_void_p()
log("FT_Open st=%d" % d2xx.FT_Open(0, byref(h)))

ver = c_uint32(0)
log("GetVersion st=%d ver=0x%08X" % (lib.FT4222_GetVersion(h, byref(ver)), ver.value))
mode = c_ubyte(0xFF)
log("GetChipMode st=%d mode=%d" % (lib.FT4222_GetChipMode(h, byref(mode)), mode.value))
clk = c_int(-1)
log("GetClock st=%d clk=%d" % (lib.FT4222_GetClock(h, byref(clk)), clk.value))

log("UnInitialize st=%d" % lib.FT4222_UnInitialize(h))
log("after uninit, GetChipMode st=%d mode=%d" % (lib.FT4222_GetChipMode(h, byref(mode)), mode.value))

st = lib.FT4222_SPIMaster_Init(h, c_int(0), c_int(5), c_int(0), c_int(0), c_ubyte(0x01))
log("SPIMaster_Init after uninit st=%d" % st)

log("I2C_Init st=%d" % lib.FT4222_I2CMaster_Init(h, c_uint32(100)))
log("I2C status=0x%02X" % (lambda s: (lib.FT4222_I2CMaster_GetStatus(h, byref(s)), s.value)[1])(c_ubyte(0)))

d2xx.FT_Close(h)
with open(os.path.join(HERE, "ft4222_state_out.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out))
