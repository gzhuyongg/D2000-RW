# -*- coding: utf-8 -*-
"""真机验证：稳定性、单读/块读、写回、以及不同起止寄存器。"""
import sys
import collections

sys.path.insert(0, r"C:\Users\nw3idt\WorkBuddy\2026-11-05-15-11-46\D2000-RW")
from ftdi_smbus import FtdiSmbus, FtdiError

out = []


def log(s):
    out.append(str(s))
    print(s, flush=True)


bus = FtdiSmbus(probe_addr=0x68)
log("通道: %s | 探测: %s" % (bus.device_desc, bus.probe_ok))
bus.connect(100)

seq = ""
res = collections.Counter()
for i in range(30):
    try:
        c, d = bus.read_regs(0x68, 0x00)
        res[(c, d.hex(" "))] += 1
        seq += "O"
    except FtdiError as e:
        seq += "x"
log("30 次块读: " + seq)
for k, v in res.most_common(5):
    log("   %2d 次  count=%d  data=%s" % (v, k[0], k[1]))

# 写 → 读 交替 10 轮（模拟用户实际操作顺序）
seq2 = ""
for i in range(10):
    c, orig = bus.read_regs(0x68, 0x00)
    try:
        bus.write_regs(0x68, 0x00, orig)   # 原值写回，不改变配置
        seq2 += "W"
    except FtdiError as e:
        seq2 += "w"
    try:
        c2, d2 = bus.read_regs(0x68, 0x00)
        seq2 += "O" if d2 == orig else "D"
    except FtdiError:
        seq2 += "x"
log("读-写-读 x10: " + seq2)

# 指定数量读（方式与原版一致：先写块长度到索引 7）
for n in (1, 2, 4, 8):
    try:
        c, d = bus.read_regs(0x68, 0x00, n)
        log("读 %d 个: count=%d data=%s" % (n, c, d.hex(" ")))
    except FtdiError as e:
        log("读 %d 个 失败: %s" % (n, e))

# 不同起始寄存器
for reg in (1, 3, 5):
    try:
        c, d = bus.read_regs(0x68, reg)
        log("起始 reg%d: count=%d data=%s" % (reg, c, d.hex(" ")))
    except FtdiError as e:
        log("起始 reg%d 失败: %s" % (reg, e))

# 恢复块长度为 8 并确认
bus.set_block_len(0x68, 8)
c, d = bus.read_regs(0x68, 0x00)
log("恢复后: count=%d data=%s" % (c, d.hex(" ")))
bus.close()
log("DONE")
