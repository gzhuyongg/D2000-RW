# -*- coding: utf-8 -*-
"""FT4222 后端真机测试：SMBus 连接/读，SPI 连接/读"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ftdi_smbus as fs

out = []


def log(s):
    out.append(str(s))


def run(label, fn):
    try:
        log("%-28s OK  %s" % (label, fn()))
    except Exception as e:
        log("%-28s ERR %s: %s" % (label, type(e).__name__, e))


for addr in (0x68, 0x50, 0x48, 0x2C, 0x60):
    try:
        bus = fs.open_bus(fs.MODE_SMBUS, 100, addr7=addr)
        log("open SMBus addr=0x%02X -> %s probe_ok=%s speed=%s"
            % (addr, bus.device_desc, bus.probe_ok, getattr(bus, "i2c_kbps", "?")))
        run("  read_regs(reg0,n=4)", lambda: bus.read_regs(addr, 0, 4))
        bus.close()
    except Exception as e:
        log("open SMBus addr=0x%02X ERR %s: %s" % (addr, type(e).__name__, e))

try:
    bus = fs.open_bus(fs.MODE_SPI, 1000, wires=4, dummy=True)
    log("open SPI -> %s probe_ok=%s spi_khz=%s" % (bus.device_desc, bus.probe_ok,
                                                   getattr(bus, "spi_khz", "?")))
    run("  read_regs(reg0,n=4)", lambda: bus.read_regs(None, 0, 4))
    bus.close()
except Exception as e:
    log("open SPI ERR %s: %s" % (type(e).__name__, e))

with open(os.path.join(HERE, "ft4222_hw_out.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out))
