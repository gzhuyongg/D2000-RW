# -*- coding: utf-8 -*-
"""FT4222 I2C 状态位测试：探测 0x68 并读取完整状态（含 BUS_ERROR）。"""
import time

import ft4222

out = []


def log(m):
    print(m)
    out.append(m)


log("devices=%r" % [ft4222.getDeviceInfoDetail(i, False)
                    for i in range(ft4222.createDeviceInfoList())])

dev = ft4222.openByLocation(26)
dev.i2cMaster_Init(100000)
log("I2C init ok (100k)")

for trial in range(3):
    try:
        dev.i2cMaster_Write(0x68, bytes([0x00]))
        log("write done")
    except Exception as e:
        log("write 0x68 exception: %r" % (e,))
    time.sleep(0.01)
    st = dev.i2cMaster_GetStatus()
    log("  trial %d: status=0x%02X (0x01 BUSY 0x02 BUS_ERROR 0x04 ADDR_NACK 0x08 DATA_NACK 0x20 IDLE)"
        % (trial, st))
    time.sleep(0.05)

# 换 400k 再试一次
try:
    dev.uninitialize()
except Exception:
    pass
dev = ft4222.openByLocation(26)
dev.i2cMaster_Init(400000)
log("I2C init ok (400k)")
try:
    dev.i2cMaster_Write(0x68, bytes([0x00]))
except Exception as e:
    log("write 0x68 exception: %r" % (e,))
time.sleep(0.01)
log("  400k status=0x%02X" % dev.i2cMaster_GetStatus())

open("ft4222_diag_out.txt", "w", encoding="utf-8").write("\n".join(out))
