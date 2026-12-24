"""FT4222 I2C 总线诊断：直接调 libFT4222，打印每个地址的真实 status。

目的：确认 status=0x26 (ERROR bit) 是否只是「地址 NACK」的伴随位，
      以及总线上是否真的有器件 ACK（上拉是否已生效）。
"""
import sys, time
sys.path.insert(0, '.')
import ftdi_smbus as fs
from ctypes import byref, c_void_p, c_ubyte, c_uint16, c_uint32

dll, _ = fs.load_d2xx_dll()
lib, lib_src = fs.load_ft4222_dll()
print("libFT4222:", lib_src)

devs = fs.list_ftdi_devices(dll)
print("devices:", devs)
cand = [i for i, s, d in devs if "FT4222" in d.upper()]
if not cand:
    print("NO FT4222"); sys.exit(1)

h = c_void_p()
st = dll.FT_Open(fs.c_int(cand[0]), byref(h))
print("FT_Open:", st)
if st != 0:
    sys.exit(1)

st = lib.FT4222_I2CMaster_Init(h, c_uint32(100))
print("I2CMaster_Init(100kHz):", st)
st = lib.FT4222_I2CMaster_Reset(h)
print("I2CMaster_Reset:", st)


def raw_status():
    s = c_ubyte(0)
    lib.FT4222_I2CMaster_GetStatus(h, byref(s))
    return s.value


def read_once(addr, n=1):
    buf = (c_ubyte * max(1, n))()
    got = c_uint16(0)
    st = lib.FT4222_I2CMaster_Read(h, c_uint16(addr), buf, c_uint16(n), byref(got))
    # 等 busy 清掉
    s = c_ubyte(0)
    t0 = time.time()
    while True:
        lib.FT4222_I2CMaster_GetStatus(h, byref(s))
        if not (s.value & 0x01):
            break
        if time.time() - t0 > 0.3:
            break
        time.sleep(0.001)
    return st, got.value, s.value, bytes(buf[:got.value])


print("status right after Reset: 0x%02X" % raw_status())
print()
print("=== 逐地址探测（打印 status 位分解） ===")
BITS = [(0x01, "BUSY"), (0x02, "ERROR"), (0x04, "ADDR_NACK"),
        (0x08, "DATA_NACK"), (0x10, "ARB_LOST"), (0x20, "b5"), (0x40, "b6"), (0x80, "b7")]
acked = []
status_hist = {}
for a in range(0x03, 0x78):
    st, got, s, data = read_once(a)
    status_hist[s] = status_hist.get(s, 0) + 1
    # ACK 判定：status 无 ADDR_NACK 且确实读到字节
    if not (s & 0x04) and got > 0:
        acked.append((a, s, data))
    if a in (0x03, 0x04, 0x0B, 0x0C, 0x50, 0x68, 0x77) or (not (s & 0x04) and got > 0):
        bits = " ".join(name for m, name in BITS if s & m)
        print("  0x%02X: st=%-5d got=%d status=0x%02X [%s] data=%s"
              % (a, st, got, s, bits, data.hex(' ') if data else '-'))

print()
print("=== status 取值分布（全 0x03-0x77） ===")
for s, c in sorted(status_hist.items()):
    bits = " ".join(name for m, name in BITS if s & m)
    print("  0x%02X [%s] x %d" % (s, bits, c))

print()
print("=== 有器件应答的地址（无 ADDR_NACK 且读到数据） ===")
if acked:
    for a, s, d in acked:
        print("  0x%02X status=0x%02X data=%s" % (a, s, d.hex(' ')))
else:
    print("  无 —— 全地址均为 ADDR_NACK（0x04 置位）")

try:
    lib.FT4222_I2CMaster_Reset(h)
except Exception:
    pass
dll.FT_Close(h)
