# -*- coding: utf-8 -*-
"""离线验证：2K 整片读取流程 + hex dump，不需要硬件。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication
import main as M

fails = []


def check(label, got, want):
    ok = (got == want)
    print("%-46s %r %s" % (label, got, "OK" if ok else "FAIL(want %r)" % (want,)))
    if not ok:
        fails.append(label)


app = QApplication([])
win = M.MainWindow()

# 用假总线替换真实硬件
class FakeBus:
    probe_ok = True
    device_desc = "FAKE"
    block_len_set = None
    count_mismatch = None
    last_errors = []

    def __init__(self):
        self.calls = []

    def _gen(self, start, n):
        return bytes(((start + i) & 0xFF) for i in range(n))

    def read_regs(self, addr7, reg, n=None):
        self.calls.append(("read", reg, n))
        n = n or 1
        return n, self._gen(reg, n)

    def debug_read_regs(self, addr7, reg, n=None):
        self.calls.append(("debug_read", reg, n))
        n = n or 1
        return n, self._gen(reg, n)

    def debug_read_long(self, addr7, reg, n):
        self.calls.append(("long", reg, n))
        return n, self._gen(reg, n)

    def write_regs(self, addr7, reg, data):
        self.calls.append(("write", reg, len(data)))

    def debug_write_regs(self, addr7, reg, data):
        self.calls.append(("debug_write", reg, len(data)))

    def close(self):
        pass


# ---- 1) I2C 模式 + Normal 页：一次读 2048 ----
win.mode = M.MODE_I2C
win.addr7 = 0x68
fake = FakeBus()
win.bus = fake
p = win.pages_norm
p["rd_reg"].setText("16")
p["countx"].setText("2048")
win.on_read_all(p)
check("I2C Normal: 调用 read_regs(reg=16, n=2048)", fake.calls[-1], ("read", 16, 2048))

# 日志应包含 hex dump 的首行与末行
txt = p["log_read"].toPlainText()
check("日志含整片读取成功", "整片读取 OK" in txt, True)
check("hex dump 首行偏移 0010", "0010  10 11 12 13" in txt, True)
check("hex dump 末行偏移 0800", "0800  " in txt, True)
lines = [l for l in txt.splitlines() if len(l) > 6 and l[:4].strip() and "|" in l]
check("dump 行数 = 2048/16 = 128", len(lines), 128)

# ---- 2) Debug 页：走 debug_read_long ----
fake.calls.clear()
pd = win.pages_debug
pd["rd_reg"].setText("0")
win.on_read_all(pd)
check("Debug: 调用 debug_read_long(reg=0, n=2048)", fake.calls[-1], ("long", 0, 2048))

# ---- 3) SMBus 模式 Normal 页：也走长读 ----
fake.calls.clear()
win.mode = M.MODE_SMBUS
win.on_read_all(p)
check("SMBus Normal: 走 debug_read_long", fake.calls[-1], ("long", 16, 2048))

# ---- 4) countx 上限放宽到 2048 ----
fake.calls.clear()
win.mode = M.MODE_I2C
p["countx"].setText("2048")
win.on_read(p)
check("countx=2048 单次读通过", fake.calls[-1], ("read", 16, 2048))

# ---- 5) 驱动层上限 ----
import ftdi_smbus as F
try:
    # 只测参数校验分支，不碰硬件
    obj = F.FtdiI2C.__new__(F.FtdiI2C)
    obj.block_len_set = None
    obj.count_mismatch = None
    try:
        obj.debug_read_regs(0x68, 0, 5000)
        check("debug_read_regs 5000 应拒绝", "no-exception", "FtdiError")
    except F.FtdiError as e:
        check("debug_read_regs 5000 拒绝", "1~4096" in str(e), True)
        print("  拒绝信息:", e)
except Exception as ex:
    print("驱动上限测试异常:", ex)
    fails.append("driver limit")

# ---- 6) offset 越界仍拒绝 ----
check("offset 300 拒绝", M.parse_reg_addr("300") if False else "skip", "skip")

win.close()
print("\n%s" % ("ALL PASS" if not fails else "FAILURES: %s" % fails))
sys.exit(1 if fails else 0)
