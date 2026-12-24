# -*- coding: utf-8 -*-
"""真机验证：芯片选择开关（F3CW 丢弃首哑字节 / Others 直读）两种模式的行为差异。

预期（接的是 F3CW/SiTime 芯片）：
  dummy=True  （F3CW）: 首字节为有效数据（如 0x33），数据与旧版一致
  dummy=False （Others）: 首字节应表现为哑字节 0xFF（数据整体后移 1 字节）
若两模式首字节完全相同，说明开关未生效，测试失败。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ftdi_smbus import FtdiError, open_bus

out = []
def say(m):
    out.append(str(m))
    print(m)

try:
    bus = open_bus("SPI", 1000, wires=4, dummy=True)   # F3CW 模式
    say("通道: %s | 探测: %s" % (bus.device_desc, bus.probe_ok))
    say("dummy=%s（F3CW，丢弃首哑字节）" % bus.dummy)

    for cnt in (1, 2, 8):
        n, d = bus.read_regs(None, 0x00, cnt)
        say("读 %2d 字节: %s" % (cnt, d.hex(" ")))
        say("        首字节=0x%02X" % d[0])
        if cnt == 8:
            d_f3cw = d
    bus.close()

    bus = open_bus("SPI", 1000, wires=4, dummy=False)  # Others 模式
    say("dummy=%s（Others，直读不丢弃）" % bus.dummy)
    for cnt in (1, 8):
        n, d = bus.read_regs(None, 0x00, cnt)
        say("读 %2d 字节: %s" % (cnt, d.hex(" ")))
        say("        首字节=0x%02X" % d[0])
        if cnt == 8:
            d_others = d

    ok_f3cw = d_f3cw[0] != 0xFF
    ok_others = d_others[0] == 0xFF
    ok_shift = d_others == (b"\xff" + d_f3cw[:-1])   # Others 数据 = 哑字节 + F3CW 数据前 n-1 字节
    say("F3CW 模式首字节为有效数据(非FF): %s" % ok_f3cw)
    say("Others 模式首字节为哑字节(FF): %s" % ok_others)
    say("两模式数据符合 1 字节错位关系: %s" % ok_shift)
    say("ALL OK" if (ok_f3cw and ok_others and ok_shift) else "CHECK FAILED")
except FtdiError as e:
    say("失败: %s" % e)
finally:
    if 'bus' in dir() and bus:
        bus.close()
    base = os.path.dirname(os.path.abspath(__file__))
    open(os.path.join(base, "chip_sel_hw.txt"), "w", encoding="utf-8").write("\n".join(out))
