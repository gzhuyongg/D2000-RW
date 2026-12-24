# -*- coding: utf-8 -*-
"""真机验证：丢弃哑字节后的 SPI 读取。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ftdi_smbus import FtdiError, open_bus

out = []
def say(m):
    out.append(str(m))
    print(m)

try:
    bus = open_bus("SPI", 1000, wires=4)
    say("通道: %s | 探测: %s" % (bus.device_desc, bus.probe_ok))

    for cnt in (1, 2, 20, 64):
        n, d = bus.read_regs(None, 0x00, cnt)
        say("读 %2d 字节: %s%s" % (cnt, d[:12].hex(" "), " ..." if cnt > 12 else ""))
        say("        首字节=0x%02X (应为有效数据而非 0xFF/哑字节)" % d[0])

    # 写-读回环
    _, orig = bus.read_regs(None, 0x00, 4)
    bus.write_regs(None, 0x00, orig)
    _, back = bus.read_regs(None, 0x00, 4)
    say("写-读回环: %s 一致=%s" % (back.hex(" "), back == orig))
    say("ALL OK" if back == orig else "MISMATCH")
except FtdiError as e:
    say("失败: %s" % e)
finally:
    if 'bus' in dir() and bus:
        bus.close()
    base = os.path.dirname(os.path.abspath(__file__))
    open(os.path.join(base, "spi_ff_hw.txt"), "w", encoding="utf-8").write("\n".join(out))
