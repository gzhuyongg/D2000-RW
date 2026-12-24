# -*- coding: utf-8 -*-
"""FT4222 I2C 总线扫描：找出有应答（非 ADDRESS_NACK）的地址"""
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

d2xx, _ = ftdi_smbus.load_d2xx_dll()
lib = ctypes.WinDLL(os.path.join(HERE, "LibFT4222-64.dll"))
lib.FT4222_I2CMaster_Init.argtypes = [c_void_p, c_uint32]; lib.FT4222_I2CMaster_Init.restype = c_int
lib.FT4222_I2CMaster_Write.argtypes = [c_void_p, c_uint16, POINTER(c_ubyte), c_uint16, POINTER(c_uint16)]
lib.FT4222_I2CMaster_Write.restype = c_int
lib.FT4222_I2CMaster_Read.argtypes = [c_void_p, c_uint16, POINTER(c_ubyte), c_uint16, POINTER(c_uint16)]
lib.FT4222_I2CMaster_Read.restype = c_int
lib.FT4222_I2CMaster_GetStatus.argtypes = [c_void_p, POINTER(c_ubyte)]
lib.FT4222_I2CMaster_GetStatus.restype = c_int

h = c_void_p()
st = d2xx.FT_Open(0, byref(h))
log("FT_Open st=%d" % st)
log("I2C init st=%d" % lib.FT4222_I2CMaster_Init(h, 100))
time.sleep(0.05)


def cstat():
    s = c_ubyte(0)
    lib.FT4222_I2CMaster_GetStatus(h, byref(s))
    return s.value


def wait_status(timeout=0.3):
    """轮询直到控制器不 BUSY（0x01），返回稳定后的状态字。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        cs = cstat()
        if not (cs & 0x01):
            return cs
        time.sleep(0.001)
    return cstat()


def write(addr, data):
    buf = (c_ubyte * len(data))(*data)
    n = c_uint16(0)
    return lib.FT4222_I2CMaster_Write(h, addr, buf, len(data), byref(n))


def read(addr, n):
    buf = (c_ubyte * n)()
    g = c_uint16(0)
    st = lib.FT4222_I2CMaster_Read(h, addr, buf, n, byref(g))
    return st, bytes(buf[:g.value])


log("idle status=0x%02X" % cstat())
found = []
for addr7 in range(0x08, 0x78):
    a = addr7 & 0xFF
    st = write(a, [0x00])
    cs = wait_status()
    if not (cs & 0x04):     # 0x04 = ADDRESS_NACK
        found.append((hex(a), st, hex(cs)))
    time.sleep(0.002)
log("7-bit scan(no shift) hits: %s" % found)

found2 = []
for addr7 in range(0x08, 0x78):
    a = (addr7 << 1) & 0xFF
    if a == 0:
        continue
    st = write(a, [0x00])
    cs = wait_status()
    if not (cs & 0x04):
        found2.append((hex(a), st, hex(cs)))
    time.sleep(0.002)
log("8-bit scan(shifted) hits: %s" % found2)
log("final status=0x%02X" % wait_status())

d2xx.FT_Close(h)
with open(os.path.join(HERE, "ft4222_scan_out.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out))
