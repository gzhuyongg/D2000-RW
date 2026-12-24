# -*- coding: utf-8 -*-
"""真机验证：I2C 模式一次顺序读 2048 字节。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ftdi_smbus import FtdiError, open_bus

ADDR8 = 0xD0
addr7 = ADDR8 >> 1 if ADDR8 > 0x7F else ADDR8
print("芯片 8bit 地址 0x%02X -> 7bit 0x%02X" % (ADDR8, addr7))

bus = None
try:
    bus = open_bus("I2C", 100, addr7=addr7)
    print("通道:", bus.device_desc, "| 探测:", bus.probe_ok)

    # 先读少量确认通信
    n, d = bus.read_regs(addr7, 0, 16)
    print("读 16 字节:", d.hex(" "))

    # 整片 2K
    t0 = time.time()
    n, d2 = bus.read_regs(addr7, 0, 2048)
    dt = time.time() - t0
    print("整片读 2048 字节 -> 实得 %d 字节, 耗时 %.2fs" % (len(d2), dt))
    print("前 32 字节:", d2[:32].hex(" "))
    print("后 32 字节:", d2[-32:].hex(" "))
    uniq = len(set(d2))
    print("不同字节值个数: %d / 256" % uniq)
    print("是否全 FF: %s, 是否全 00: %s" % (all(b == 0xFF for b in d2), all(b == 0 for b in d2)))
except FtdiError as e:
    print("失败:", e)
finally:
    if bus:
        bus.close()
