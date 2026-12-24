# -*- coding: utf-8 -*-
"""I2C/SMBus 全地址扫描：对每个 FTDI 通道扫描 0x03-0x77，找出有 ACK 的地址。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ftdi_smbus import FtdiI2C, FtdiError, list_ftdi_devices


def main():
    bus = FtdiI2C()
    devices = list_ftdi_devices(bus.dll)
    if not devices:
        print("未检测到 FTDI 设备")
        return 1
    print("检测到 %d 个接口:" % len(devices))
    for idx, sn, desc in devices:
        print("  [Ifc %d] %s (S/N %s)" % (idx, desc, sn))

    found = []
    for idx, sn, desc in devices:
        try:
            bus._open_index(idx)
            bus._init_mpsse()
            bus._set_clock(100)
        except FtdiError as e:
            print("[Ifc %d] %s: MPSSE 初始化失败: %s" % (idx, desc, e))
            bus._close_handle()
            continue
        acked = []
        try:
            for a in range(0x03, 0x78):
                try:
                    if bus.probe(a):
                        acked.append(a)
                except FtdiError:
                    pass
                time.sleep(0.002)
        finally:
            bus._close_handle()
        tag = "%s (S/N %s)" % (desc, sn)
        if acked:
            print("[Ifc %d] %s: ACK 地址: %s"
                  % (idx, tag, ", ".join("0x%02X" % a for a in acked)))
            found.append((idx, tag, acked))
        else:
            print("[Ifc %d] %s: 0x03-0x77 全部无 ACK" % (idx, tag))

    print()
    if not found:
        print("结论：两个通道上没有任何地址应答 → 属硬件层问题（供电/接线/上拉），不是地址错。")
    else:
        print("结论：芯片有应答，请核对 Add 框里填的地址（注意 Add 是 16 进制）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
