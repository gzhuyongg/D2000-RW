# -*- coding: utf-8 -*-
"""对照实验：SPI 首字节 FF 的来源。
A) CS 拉低后加延时再发地址/读
B) 不加延时（现状）
C) 多读 1 字节丢弃首字节
"""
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
    say("通道: %s" % bus.device_desc)
    addr = bytes([0x00 | 0x80])   # 读地址 0

    # B) 现状：CS 后立刻时钟
    bus._spi_select(True)
    bus._spi_out(addr)
    d = bus._spi_in(6)
    bus._spi_select(False)
    say("B 现状      : %s" % d.hex(" "))

    # A) CS 延时 1ms
    bus._spi_select(True)
    time.sleep(0.001)
    bus._spi_out(addr)
    d = bus._spi_in(6)
    bus._spi_select(False)
    say("A CS延时1ms : %s" % d.hex(" "))

    # A2) CS 延时 10ms
    bus._spi_select(True)
    time.sleep(0.01)
    bus._spi_out(addr)
    d = bus._spi_in(6)
    bus._spi_select(False)
    say("A2 CS延时10ms: %s" % d.hex(" "))

    # C) 多读 1 字节丢首字节
    bus._spi_select(True)
    bus._spi_out(addr)
    d = bus._spi_in(7)
    bus._spi_select(False)
    say("C 读7丢首   : %s" % d[1:].hex(" "))

    # 换个地址验证哑字节是否恒定
    for reg in (0x01, 0x02):
        bus._spi_select(True)
        bus._spi_out(bytes([reg | 0x80]))
        d = bus._spi_in(4)
        bus._spi_select(False)
        say("reg=0x%02X 现状: %s" % (reg, d.hex(" ")))
finally:
    if 'bus' in dir() and bus:
        bus.close()
    base = os.path.dirname(os.path.abspath(__file__))
    open(os.path.join(base, "spi_ff_out.txt"), "w", encoding="utf-8").write("\n".join(out))
