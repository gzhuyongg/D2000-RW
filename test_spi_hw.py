# -*- coding: utf-8 -*-
"""真机验证：SPI 4 线制读取（修复长度字段后）。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ftdi_smbus import FtdiError, open_bus

out = []


def log(msg):
    print(msg)
    out.append(str(msg))


bus = None
try:
    bus = open_bus("SPI", 1000, wires=4)
    log("通道: %s | 探测: %s" % (bus.device_desc, bus.probe_ok))

    # 连续读 20 字节（复现用户操作）
    t0 = time.time()
    n, d = bus.read_regs(None, 0x00, 20)
    log("读 20 字节 OK: %s (%.2fs)" % (d.hex(" "), time.time() - t0))

    # 再读不同数量
    for cnt in (1, 2, 8, 64):
        nn, dd = bus.read_regs(None, 0x00, cnt)
        log("读 %2d 字节: %s" % (cnt, dd.hex(" ")))

    # 写-读回环：把 reg0 原值写回
    _, orig = bus.read_regs(None, 0x00, 4)
    bus.write_regs(None, 0x00, orig)
    _, back = bus.read_regs(None, 0x00, 4)
    log("写-读回环: %s 一致=%s" % (back.hex(" "), back == orig))
    log("ALL OK")
except FtdiError as e:
    log("失败: %s" % e)
finally:
    if bus:
        bus.close()
    open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "spi_hw_out.txt"), "w", encoding="utf-8").write("\n".join(out))
