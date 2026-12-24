# -*- coding: utf-8 -*-
"""总线诊断：在所有 FTDI 接口上扫描 I2C 地址，找出有应答的设备和通道。只读探测，不做任何写入。"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ftdi_smbus import FtdiSmbus, list_ftdi_devices, load_d2xx_dll

dll, src = load_d2xx_dll()
devs = list_ftdi_devices(dll)
print("D2XX:", src)
for i, s, d in devs:
    print("  [%d] %-24s S/N=%s" % (i, d, s))
print()

for i, s, d in devs:
    print("=== 尝试接口 [%d] %s ===" % (i, d))
    bus = None
    try:
        bus = FtdiSmbus(device_index=i)
        bus.connect(100)
        found = []
        for addr in range(0x08, 0x78):
            try:
                if bus.probe(addr):
                    found.append(addr)
            except Exception:
                pass
        if found:
            print("  有应答的 7 位地址: %s" % ", ".join("0x%02X" % a for a in found))
            print("  对应 8 位写地址:   %s" % ", ".join("0x%02X" % (a << 1) for a in found))
        else:
            print("  无任何设备应答（总线可能没接在这条通道，或 SDA/SCL 无上拉）")
    except Exception as e:
        print("  初始化失败: %s" % e)
    finally:
        if bus:
            bus.close()
    print()
