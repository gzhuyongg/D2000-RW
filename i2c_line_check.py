# -*- coding: utf-8 -*-
"""检测各通道 I2C 总线电平：把 SCL/SDA 置为输入，读回实际电平。

- 都读到 1：线上有上拉（或悬空被拉高）→ 说明有器件/上拉
- 读到 0：线被拉低（短路、无上拉、或器件把线拉死）
可以用来区分「没接上拉」和「什么都没接」。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ftdi_smbus import FtdiI2C, FtdiError, list_ftdi_devices

# MPSSE 指令：设置低字节方向并立即回读
SCL_BIT = 1 << 0
SDA_BIT = 1 << 1


def check(di, desc, sn):
    from ctypes import c_ubyte
    bus = FtdiI2C()
    try:
        bus._open_index(di)
        bus._init_mpsse()
        bus._set_clock(100)
    except FtdiError as e:
        print("[Ifc %d] %s: 打不开: %s" % (di, desc, e))
        bus._close_handle()
        return
    try:
        # 1) SCL/SDA 都设为输入（高阻），外部上拉决定电平
        bus._write_raw(bytes([0x80, 0x00, 0x00]))   # 方向=全输入
        time.sleep(0.01)
        bus._write_raw(bytes([0x80, 0x00, 0x00]))
        vals = []
        for _ in range(5):
            bus._write_raw(bytes([0x81]))           # 读低字节
            r = bus._read_raw(1, 1.0)
            vals.append(r[0] if r else -1)
            time.sleep(0.005)
        low = [v & 0xFF for v in vals]
        scl = ["H" if (v & SCL_BIT) else "L" for v in low]
        sda = ["H" if (v & SDA_BIT) else "L" for v in low]
        print("[Ifc %d] %s (S/N %s): SCL=%s  SDA=%s  (原始: %s)"
              % (di, desc, sn, "".join(scl), "".join(sda),
                 " ".join("0x%02X" % v for v in low)))

        # 2) 输出高再读（判断输出高时是否被外部拉低=短路/无上拉）
        bus._write_raw(bytes([0x80, 0x03, 0x03]))   # 方向=输出, SCL/SDA 高
        time.sleep(0.01)
        bus._write_raw(bytes([0x81]))
        r = bus._read_raw(1, 1.0)
        v = (r[0] & 0xFF) if r else -1
        print("          输出高后回读: 0x%02X (SCL=%s SDA=%s)"
              % (v, "H" if (v & SCL_BIT) else "L", "H" if (v & SDA_BIT) else "L"))
        # 恢复空闲
        bus._write_raw(bytes([0x80, 0x03, 0x03]))
    finally:
        bus._close_handle()


def main():
    bus = FtdiI2C()
    devs = list_ftdi_devices(bus.dll)
    if not devs:
        print("未检测到 FTDI 设备")
        return 1
    for di, sn, desc in devs:
        try:
            check(di, desc, sn)
        except Exception as e:
            print("[Ifc %d] 检测异常: %s" % (di, e))
    print()
    print("判读：SCL/SDA 都 H → 上有上拉电阻，总线空闲正常；"
          "有 L → 缺上拉/线被拉死；读值与输出不一致 → 接线异常")
    return 0


if __name__ == "__main__":
    sys.exit(main())
