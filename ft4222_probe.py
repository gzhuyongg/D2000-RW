# -*- coding: utf-8 -*-
"""FT4222 I2C/SPI API 用法探针：验证 libFT4222 绑定与地址格式（真机）"""
import ctypes
import os
import sys
import time
from ctypes import POINTER, byref, c_int, c_ubyte, c_uint16, c_uint32, c_void_p

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ftdi_smbus

out = []


def log(s):
    out.append(str(s))
    print(s)


d2xx, d2xx_src = ftdi_smbus.load_d2xx_dll()
log("D2XX: %s" % d2xx_src)
devs = ftdi_smbus.list_ftdi_devices(d2xx)
log("devices: %s" % devs)

lib = ctypes.WinDLL(os.path.join(HERE, "LibFT4222-64.dll"))
lib.FT4222_I2CMaster_Init.argtypes = [c_void_p, c_uint32]
lib.FT4222_I2CMaster_Init.restype = c_int
lib.FT4222_I2CMaster_Write.argtypes = [c_void_p, c_uint16, POINTER(c_ubyte), c_uint16, POINTER(c_uint16)]
lib.FT4222_I2CMaster_Write.restype = c_int
lib.FT4222_I2CMaster_Read.argtypes = [c_void_p, c_uint16, POINTER(c_ubyte), c_uint16, POINTER(c_uint16)]
lib.FT4222_I2CMaster_Read.restype = c_int
lib.FT4222_I2CMaster_GetStatus.argtypes = [c_void_p, POINTER(c_ubyte)]
lib.FT4222_I2CMaster_GetStatus.restype = c_int
lib.FT4222_I2CMaster_Reset.argtypes = [c_void_p]
lib.FT4222_I2CMaster_Reset.restype = c_int

h = c_void_p()
st = d2xx.FT_Open(0, byref(h))
log("FT_Open st=%d handle=%s" % (st, h))


def i2c_write(addr, data):
    buf = (c_ubyte * len(data))(*data)
    n = c_uint16(0)
    st = lib.FT4222_I2CMaster_Write(h, addr, buf, len(data), byref(n))
    return st, n.value


def i2c_read(addr, n):
    buf = (c_ubyte * n)()
    got = c_uint16(0)
    st = lib.FT4222_I2CMaster_Read(h, addr, buf, n, byref(got))
    return st, got.value, bytes(buf[:got.value])


try:
    for kbps in (100, 400, 1000):
        st = lib.FT4222_I2CMaster_Init(h, kbps)
        log("I2CMaster_Init(%d) st=%d" % (kbps, st))
        if st == 0:
            break
    time.sleep(0.05)

    # 地址格式验证：0x68 = D0>>1（7 位）；0xD0 = 8 位写地址
    for addr in (0xD0, 0x68):
        for label, fn in (("read1@reg0", lambda a: i2c_read(a, 1)),
                          ("write[00]", lambda a: i2c_write(a, [0x00]))):
            try:
                r = fn(addr)
                log("addr=0x%02X %-12s -> %s" % (addr, label, r))
            except Exception as e:
                log("addr=0x%02X %-12s EXC %s" % (addr, label, e))

    # 若某格式成功，试 SiT 块读：写 reg，再读 count+data
    for addr in (0x68, 0xD0):
        st, n = i2c_write(addr, [0x00])
        if st == 0:
            st2, got, data = i2c_read(addr, 9)
            log("块读试: addr=0x%02X write st=%d read st=%d got=%d data=%s"
                % (addr, st, st2, got, data.hex(" ")))

    cstat = c_ubyte(0)
    lib.FT4222_I2CMaster_GetStatus(h, byref(cstat))
    log("controller status=0x%02X" % cstat.value)
finally:
    try:
        lib.FT4222_I2CMaster_Reset(h)
    except Exception:
        pass
    d2xx.FT_Close(h)
    log("closed")

with open(os.path.join(HERE, "ft4222_probe_out.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out))
