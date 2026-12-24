# -*- coding: utf-8 -*-
"""冒烟测试：不依赖硬件，验证 UI 构建 + 输入解析 + 驱动模块加载。"""
import os
import sys
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

failures = []

# 1) 输入解析
from main import (parse_chip_addr, parse_reg_addr, parse_hex_values, parse_int,
                  is_driver_error)
import main as _main

def check(fn, arg, want, label):
    try:
        got = fn(arg)
        ok = (got == want)
    except Exception as e:
        got = "EXC: %s" % e
        ok = False
    print("%-38s %r -> %r %s" % (label, arg, got, "OK" if ok else "FAIL"))
    if not ok:
        failures.append(label)

check(parse_chip_addr, "70", 0x70, "chip addr hex")
check(parse_chip_addr, "0x70", 0x70, "chip addr 0x prefix")
check(parse_chip_addr, "E0", 0x70, "chip addr 8bit -> 7bit")
check(parse_reg_addr, "10", 10, "reg addr decimal")
check(lambda t: parse_reg_addr(t, 0xFFFF), "300", 300, "reg addr >255 allowed with max_val")
check(lambda t: parse_reg_addr(t, 0xFFFF), "65535", 65535, "reg addr 2-byte max")
check(parse_hex_values, "AA 0B, 0C", b"\xAA\x0B\x0C", "hex values mixed sep")
check(parse_hex_values, "0x08 0xFF", b"\x08\xFF", "hex values 0x prefix")
check(lambda t: parse_int(t, "countx"), "4", 4, "countx int")

def check_err(fn, arg, label):
    try:
        fn(arg)
        print("%-38s no-exception FAIL" % label)
        failures.append(label)
    except ValueError:
        print("%-38s raises ValueError OK" % label)

check_err(parse_chip_addr, "", "chip addr empty")
check_err(parse_reg_addr, "0x10", "reg addr 0x rejected")
check_err(parse_reg_addr, "300", "reg addr 1-byte overflow")
check_err(lambda t: parse_reg_addr(t, 0xFFFF), "65536", "reg addr 2-byte overflow")
check_err(parse_hex_values, "100", "value overflow")

# 1b) For / Stop 循环控制（纯逻辑，不需要硬件）
from main import parse_for_count, dbg_validate_loops, dbg_execute_plan

check(parse_for_count, "5", 5, "for count int")
check(parse_for_count, "1000000", 1000000, "for count upper bound")
check(parse_for_count, "infinite", None, "for count infinite")
check(parse_for_count, "InFInite", None, "for count infinite any case")
check(parse_for_count, "inf", None, "for count inf alias")
check_err(parse_for_count, "", "for count empty")
check_err(parse_for_count, "0", "for count zero rejected")
check_err(parse_for_count, "1000001", "for count overflow")
check_err(parse_for_count, "abc", "for count non-numeric")

assert dbg_validate_loops([]) is None
assert dbg_validate_loops([("for", 3), ("write", 0, b"\x01"), ("stop",)]) is None
assert dbg_validate_loops([("for", 2), ("for", 2), ("stop",), ("stop",)]) is None
assert dbg_validate_loops([("for", 3), ("write", 0, b"\x01")]) is not None   # 缺 Stop
assert dbg_validate_loops([("stop",)]) is not None                          # 孤立 Stop
assert dbg_validate_loops([("stop",), ("for", 2)]) is not None              # 顺序写反
print("For/Stop 静态配对校验 OK")


def _run_plan(plan, abort_after=None):
    """用计数回调跑一遍执行计划，返回 (finished, steps, 调用记录)。"""
    calls = []
    state = {"abort": False, "n": 0}

    def execute(cmd, step):
        state["n"] += 1
        if abort_after is not None and state["n"] >= abort_after:
            state["abort"] = True
        calls.append((step, cmd[0]))

    finished, steps = dbg_execute_plan(
        plan, execute,
        should_abort=lambda: state["abort"],
        on_iteration=lambda n, ctx: calls.append(("iter", n)))
    return finished, steps, calls


_f, _s, _calls = _run_plan([("for", 3), ("write", 0, b"\x01"), ("stop",)])
assert _f is True and sum(1 for c in _calls if c[1] == "write") == 3   # 循环体 3 次
assert _calls.count(("iter", 2)) == 1 and _calls.count(("iter", 3)) == 1
assert _s == 5                                               # for + 3×write + stop

_f, _s, _calls = _run_plan([("for", 2), ("for", 2), ("read", 0, 1),
                            ("stop",), ("stop",)])
assert _f is True and sum(1 for c in _calls if c[1] == "read") == 4    # 2×2 嵌套

_f, _s, _calls = _run_plan([("for", None), ("write", 0, b"\x01"), ("stop",)],
                           abort_after=8)
assert _f is False and sum(1 for c in _calls if c[1] == "write") >= 4
print("For/Stop 有限循环、嵌套、infinite 中断 OK")

# 2) 驱动模块
import ftdi_smbus

try:
    dll, src = ftdi_smbus.load_d2xx_dll()
    print("D2XX 加载自:", src)
    devs = ftdi_smbus.list_ftdi_devices(dll)
    print("FTDI 设备数:", len(devs))
    for i, s, d in devs:
        print("  [%d] %s S/N=%s" % (i, d, s))
except ftdi_smbus.FtdiError as e:
    print("驱动错误（无硬件时正常）:", e)

# 3) UI 构建
from PyQt5.QtWidgets import QApplication
from main import MainWindow

app = QApplication([])
win = MainWindow()
assert win.windowTitle() == "SiT Register debug tool"
assert [win.cb_conn.itemText(i) for i in range(win.cb_conn.count())] == ["SMBus", "I2C", "SPI"]
assert win.cb_conn.currentText() == "SMBus"
# 芯片选择下拉框（默认 Normal PLL，读取不丢哑字节；F3CW 需要丢首哑字节）
assert [win.cb_chip.itemText(i) for i in range(win.cb_chip.count())] == \
    ["Normal PLL", "F3CW(RC38XXX)"]
assert win.cb_chip.currentText() == "Normal PLL"
assert win.spi_dummy is False
assert win.ed_speed.text() == "100"
assert win.pages_norm["countx"].text() == "1"
# Debug mode 页：命令构建 + Run 按钮
assert win.pages_debug["cmd_run"].text() == "Run"
assert not win.pages_debug["cmd_run"].isEnabled()
assert win.lb_chip.text() == "Address"
assert win.stack_addr.currentIndex() == 0
# 地址扫描区：无地址输入框，改为 Scan 按钮 + 地址列表
assert win.btn_scan.text() == "Scan Addr"
assert win.btn_scan.isEnabled()
assert win.list_addr.count() == 1 and win._selected_addr() is None
assert win.cb_reg2.text() == "2-byte register address (0-65535)"
assert not win.cb_reg2.isVisibleTo(win)          # SMBus 无双字节选项
assert win.pages_norm["read_all"].isHidden()             # SMBus 无 2KB Read
assert not win.pages_debug["cmd_run"].isHidden()         # Debug 页 Run 不受影响
assert win._reg_addr_max() == 255
# 标签页结构
assert win.tabs.count() == 2
assert win.tabs.tabText(0) == "Normal operation"
assert win.tabs.tabText(1) == "Debug mode"
assert win.pages_norm["wt_reg"].placeholderText() == "0-255"
assert win.pages_norm["wt_val"].placeholderText() == "Hex, e.g. 0x08 0xFF"

# 地址列表填充与选择（离线，不涉及硬件）
win._set_addr_items([0x0B, 0x50])
assert win.list_addr.count() == 2 and win._selected_addr() == 0x0B
assert win.list_addr.item(0).text() == "0x0B  (W 0x16)"   # 同时显示 8 位写地址
win.list_addr.setCurrentRow(1)
assert win._selected_addr() == 0x50
win._set_addr_items([])
assert win._selected_addr() is None       # 空结果占位项不可作为连接地址

# Debug 页命令队列（离线逻辑，不涉及硬件）
win.pages_debug["w_off"].setText("10")
win.pages_debug["w_cnt"].setText("2")
win.pages_debug["w_val"].setText("0xAA 0x0B")
win.on_dbg_add_write(win.pages_debug)
win.pages_debug["r_off"].setText("20")
win.pages_debug["r_cnt"].setText("3")
win.on_dbg_add_read(win.pages_debug)
win.pages_debug["d_ms"].setText("100")
win.on_dbg_add_delay(win.pages_debug)
assert [c[0] for c in win.pages_debug["cmds"]] == ["write", "read", "delay"]
assert win.pages_debug["cmds"][0] == ("write", 10, b"\xAA\x0B")
assert win.pages_debug["cmds"][1] == ("read", 20, 3)
assert win.pages_debug["cmds"][2] == ("delay", 100)
win.on_dbg_clear(win.pages_debug)
assert len(win.pages_debug["cmds"]) == 0 and win.pages_debug["proc"].count() == 0

# 命令删除 / 上移下移（离线逻辑）
win.pages_debug["w_off"].setText("1")
win.pages_debug["w_cnt"].setText("1")
win.pages_debug["w_val"].setText("0x01")
win.on_dbg_add_write(win.pages_debug)
win.pages_debug["r_off"].setText("2")
win.pages_debug["r_cnt"].setText("1")
win.on_dbg_add_read(win.pages_debug)
win.pages_debug["d_ms"].setText("5")
win.on_dbg_add_delay(win.pages_debug)
assert [c[0] for c in win.pages_debug["cmds"]] == ["write", "read", "delay"]

win.pages_debug["proc"].setCurrentRow(1)      # 选中 Read
win.on_dbg_move(win.pages_debug, -1)          # 上移
assert [c[0] for c in win.pages_debug["cmds"]] == ["read", "write", "delay"]
assert win.pages_debug["proc"].currentRow() == 0
win.on_dbg_move(win.pages_debug, -1)          # 已在顶部，不动
assert [c[0] for c in win.pages_debug["cmds"]] == ["read", "write", "delay"]
win.on_dbg_move(win.pages_debug, +1)          # 下移回去
assert [c[0] for c in win.pages_debug["cmds"]] == ["write", "read", "delay"]

win.pages_debug["proc"].setCurrentRow(1)      # 删除 Read
win.on_dbg_delete(win.pages_debug)
assert [c[0] for c in win.pages_debug["cmds"]] == ["write", "delay"]
assert win.pages_debug["proc"].count() == 2
win.on_dbg_delete(win.pages_debug)            # 再删 Delay
assert [c[0] for c in win.pages_debug["cmds"]] == ["write"]
win.on_dbg_delete(win.pages_debug)            # 删 Write，列表清空
assert win.pages_debug["cmds"] == [] and win.pages_debug["proc"].count() == 0
win.on_dbg_delete(win.pages_debug)            # 空列表再删不报错
win.on_dbg_clear(win.pages_debug)

# Debug 页 Run 流程（假总线，验证执行顺序与 Result 输出）
class _FakeBus:
    device_desc = "FAKE"
    probe_ok = True
    def close(self):
        pass
    def debug_write_regs(self, a, o, v):
        self.wrote = (o, bytes(v))
    def debug_read_regs(self, a, o, n):
        return n, bytes([0x55, 0x66][:n])

win.bus = _FakeBus()
win.pages_debug["w_off"].setText("0")
win.pages_debug["w_cnt"].setText("2")
win.pages_debug["w_val"].setText("0x11 0x22")
win.on_dbg_add_write(win.pages_debug)
win.pages_debug["r_off"].setText("5")
win.pages_debug["r_cnt"].setText("2")
win.on_dbg_add_read(win.pages_debug)
win.pages_debug["d_ms"].setText("10")
win.on_dbg_add_delay(win.pages_debug)
win.on_dbg_run(win.pages_debug)
_res = win.pages_debug["result"].toPlainText()
assert "Write OK" in _res and "Read OK" in _res and "Delay" in _res and "Done" in _res
assert win.bus.wrote == (0, b"\x11\x22")
win.pages_debug["res_clear"].click()          # Result 清空按钮
assert win.pages_debug["result"].toPlainText() == ""

# Debug 页 For/Stop：Command Builder 两个新行 + 列表显示
assert win.pages_debug["f_cnt"].placeholderText() == "5 or infinite"
win.on_dbg_clear(win.pages_debug)
win.pages_debug["f_cnt"].setText("3")
win.on_dbg_add_for(win.pages_debug)
win.pages_debug["w_off"].setText("0")
win.pages_debug["w_cnt"].setText("1")
win.pages_debug["w_val"].setText("0x33")
win.on_dbg_add_write(win.pages_debug)
win.on_dbg_add_stop(win.pages_debug)
assert [c[0] for c in win.pages_debug["cmds"]] == ["for", "write", "stop"]
assert win.pages_debug["cmds"][0] == ("for", 3)
assert win.pages_debug["cmds"][2] == ("stop",)
assert win.pages_debug["proc"].item(0).text() == "For    3 times"
assert win.pages_debug["proc"].item(2).text() == "Stop   (end of For loop)"

win.on_dbg_clear(win.pages_debug)
win.pages_debug["f_cnt"].setText("infinite")
win.on_dbg_add_for(win.pages_debug)
assert win.pages_debug["cmds"][0] == ("for", None)
assert win.pages_debug["proc"].item(0).text() == "For    infinite"


class _CountingBus:
    """假总线：统计写入次数，用于验证循环体真的被执行 N 次。"""
    device_desc = "FAKE"
    probe_ok = True
    def __init__(self):
        self.writes = 0
        self.wrote = None
    def close(self):
        pass
    def debug_write_regs(self, a, o, v):
        self.writes += 1
        self.wrote = (o, bytes(v))
    def debug_read_regs(self, a, o, n):
        return n, bytes([0x55, 0x66][:n])


# For 3 + Write + Stop -> 写入 3 次
win.bus = _CountingBus()
win.on_dbg_clear(win.pages_debug)
win.pages_debug["f_cnt"].setText("3")
win.on_dbg_add_for(win.pages_debug)
win.on_dbg_add_write(win.pages_debug)
win.on_dbg_add_stop(win.pages_debug)
win.on_dbg_run(win.pages_debug)
_res = win.pages_debug["result"].toPlainText()
assert win.bus.writes == 3, win.bus.writes
assert win.bus.wrote == (0, b"\x33")
assert "For 3 times" in _res and "For loop finished" in _res and "Done" in _res
assert "For iteration 2/3" in _res and "For iteration 3/3" in _res
assert win.pages_debug["cmd_run"].text() == "Run"          # 结束后按钮复原
assert win.pages_debug["cmd_run"].isEnabled()

# 缺 Stop：静态校验拦下，一次总线操作都不做
win.on_dbg_clear(win.pages_debug)
win.on_dbg_add_for(win.pages_debug)      # f_cnt 仍为 3
win.on_dbg_add_write(win.pages_debug)
_before = win.bus.writes
with mock.patch.object(_main.QMessageBox, "warning") as _wb:
    win.on_dbg_run(win.pages_debug)
assert _wb.called and win.bus.writes == _before
assert win.pages_debug["cmd_run"].text() == "Run"


# For infinite：模拟运行中点红色 Stop，必须能退出
class _AbortBus(_CountingBus):
    def debug_write_regs(self, a, o, v):
        self.writes += 1
        win._dbg_abort = True          # 等价于用户点下 Stop 按钮


win.bus = _AbortBus()
win.on_dbg_clear(win.pages_debug)
win.pages_debug["f_cnt"].setText("infinite")
win.on_dbg_add_for(win.pages_debug)
win.on_dbg_add_write(win.pages_debug)
win.on_dbg_add_stop(win.pages_debug)
win.on_dbg_run(win.pages_debug)
_res = win.pages_debug["result"].toPlainText()
assert win.bus.writes == 1, win.bus.writes               # 中断后不再继续
assert "Stopped by user" in _res
assert win.pages_debug["cmd_run"].text() == "Run"
assert win._dbg_running is False and win._dbg_abort is False

win.on_dbg_clear(win.pages_debug)
win.bus = None
win._set_connected(False)   # 还原未连接状态

# 切到 I2C：仍是地址扫描区、出现双字节选项、速率默认 100
win.cb_conn.setCurrentText("I2C")
assert win.lb_chip.text() == "Address" and win.stack_addr.currentIndex() == 0
assert win.ed_speed.text() == "100"
assert win.btn_connect.text() == "Connection"
assert win.cb_reg2.isVisibleTo(win)                  # 双字节选项仅 I2C 显示
assert not win.pages_norm["read_all"].isHidden()      # 2KB Read 仅 I2C 显示
assert not win.pages_debug["cmd_run"].isHidden()      # Debug 页 Run 始终可见
assert win.pages_norm["wt_reg"].placeholderText() == "0-255"
win.cb_reg2.setChecked(True)
assert win._reg_addr_max() == 65535                  # 勾选后范围扩大
assert win.pages_norm["wt_reg"].placeholderText() == "0-65535"
win.cb_reg2.setChecked(False)
assert win._reg_addr_max() == 255

# 切到 SPI：地址区变线制下拉、扫描结果行隐藏、速率默认 1000
win.cb_conn.setCurrentText("SPI")
assert win.lb_chip.text() == "SPI Wire" and win.stack_addr.currentIndex() == 1
assert not win.row_found.isVisibleTo(win)            # SPI 无地址扫描
assert win.pages_norm["read_all"].isHidden()             # SPI 也无 2KB Read
assert win.ed_speed.text() == "1000"
assert win.btn_connect.text() == "Connection"
assert [win.cb_wires.itemText(i) for i in range(win.cb_wires.count())] == ["4-wire", "3-wire"]

win.cb_conn.setCurrentText("SMBus")   # 还原默认，便于后续断言
assert win.ed_speed.text() == "100" and win.stack_addr.currentIndex() == 0
assert win.row_found.isVisibleTo(win) and not win.cb_reg2.isVisibleTo(win)
assert win.pages_norm["read_all"].isHidden()             # 切回 SMBus 又隐藏

# 2KB Read 模式守卫：SMBus 下即使绕过隐藏的按钮直接调用，也只提示不读总线
with mock.patch.object(_main, "QMessageBox") as _m3:
    win.on_read_all(win.pages_norm)
    assert _m3.information.called, "非 I2C 模式应弹出提示"
    assert "only available in I2C" in _m3.information.call_args[0][2]
assert win.bus is None
print("2KB Read 仅 I2C 可用 OK")

# 未连接时读写按钮应禁用
assert not win.pages_norm["write"].isEnabled() and not win.pages_norm["read"].isEnabled()
assert not win.pages_debug["write"].isEnabled() and not win.pages_debug["read"].isEnabled()
assert not win.btn_disconnect.isEnabled()
assert win.btn_connect.isEnabled()
# 未连接时实例化驱动：应抛 FtdiError（无硬件）而非崩溃
try:
    bus = ftdi_smbus.FtdiSmbus()
    print("驱动实例化成功（检测到设备）:", bus.device_desc)
    bus.close()
except ftdi_smbus.FtdiError as e:
    print("驱动实例化报错（无硬件时正常）:", e)
# 换电脑后「FT_Open failed, status=3」应被判为 PC 驱动问题，
# 而不是显示 "No device found - check power / wiring / pull-ups"。
assert is_driver_error(["D2XX: 0 FTDI interface(s) visible",
                        "Ifc 0: cannot open any FTDI interface"])
assert is_driver_error(["All FTDI interfaces failed to initialize:\n"
                        "FT_Open failed, status=3 (FT_DEVICE_NOT_OPENED)"])
assert not is_driver_error(["D2XX: 1 FTDI interface(s) visible"])
assert not is_driver_error(["Ifc 0 0x0B: I2C bus error"])
win._set_addr_items([], driver_error=True)
assert "driver problem" in win.list_addr.item(0).text()
win._set_addr_items([])
assert "pull-ups" in win.list_addr.item(0).text()
print("驱动故障提示分支 OK")

print("UI 构建与初始状态 OK")
win.close()

# ---------------------------------------------------------------------------
# 首次运行自动装驱动：已装时静默跳过；驱动文件缺失时只给提示，都不弹 UAC
# ---------------------------------------------------------------------------
with mock.patch.object(_main.driver_setup, "is_driver_installed",
                       return_value=True), \
     mock.patch.object(_main, "QMessageBox") as _mbox:
    _note = _main._ensure_driver_ui()
assert _note is None, "已装驱动时应完全静默"
assert not _mbox.called, "已装驱动时不应弹任何对话框"
print("已装驱动 -> 静默跳过，不弹 UAC OK")

with mock.patch.object(_main.driver_setup, "is_driver_installed",
                       return_value=False), \
     mock.patch.object(_main.driver_setup, "driver_files_present",
                       return_value=False), \
     mock.patch.object(_main, "QMessageBox") as _mbox2:
    _note2 = _main._ensure_driver_ui()
assert _note2 and "missing" in _note2.lower()
assert not _mbox2.called
print("驱动文件缺失 -> 只写日志提示，不弹窗 OK")

# ---------------------------------------------------------------------------
# 固定 16 列读取显示 + 2KB 分段长读日志
# ---------------------------------------------------------------------------
_lines = _main.hex_dump_lines(bytes(range(32)), base=0x0FF0)
assert len(_lines) == 3, _lines
assert _lines[0].strip().startswith("00 01 02")          # 列号表头 = 16 列
assert _lines[1].startswith("0FF0  00 01 02")
assert _lines[2].startswith("1000  10 11 12")            # 跨 0x100 偏移继续递增
assert len(_main.hex_dump_lines(bytes(2048))) == 129       # 表头 + 128 行
print("hex dump：16 列表头 / 绝对偏移 / 2048 字节分 128 行 OK")

import ftdi_smbus as _fs


class _SegBus:
    """假总线：按 256 字节页返回「页号」数据，模拟芯片真实的后续内容。"""
    device_desc = "FAKE"
    probe_ok = True

    def __init__(self):
        self.reg_addr_bytes = 2
        self.read_segments = []
        self.calls = []

    def close(self):
        pass

    def read_regs(self, addr, reg, n):
        self.calls.append((reg, n))
        segs = _fs.plan_i2c_read(reg, n, self.reg_addr_bytes)
        self.read_segments = segs
        data = b"".join(bytes([(o >> 8) & 0xFF]) * c for o, c in segs)
        return len(data), data


_win2 = _main.MainWindow()
_win2.cb_conn.setCurrentText("I2C")
_win2.cb_reg2.setChecked(True)
_win2.bus = _SegBus()
_win2.addr7 = 0x0B
_rd = _win2.pages_norm

# 普通 Read：378 字节应排成 16 列表格而不是一整串
_rd["countx"].setText("378")
_rd["rd_reg"].setText("0")
_rd["log_read"].clear()
_win2.on_read(_rd)
_txt = _rd["log_read"].toPlainText()
assert "Read OK" in _txt and "16 values per row" in _txt
assert "00 01 02" in _txt and "0000  " in _txt and "0010  " in _txt
assert "0x00 0x00" not in _txt                            # 不再是旧的一整串
print("普通 Read：结果固定 16 列带偏移 OK")

# 2KB Read：8 段、逐段重发偏移、日志列出每段范围
_rd["rd_reg"].setText("0")
_rd["log_read"].clear()
_win2.on_read_all(_rd)
_txt = _rd["log_read"].toPlainText()
assert "Bulk read OK" in _txt and "8 segments" in _txt
assert "0x0000..0x00FF" in _txt and "0x0700..0x07FF" in _txt
assert "0700  " in _txt and "01 01 01" in _txt            # 第二页起是新数据
print("2KB Read：分段重发偏移 / 段范围日志 OK")

# 1 字节地址模式：明确提示会回卷，且不再误报分段
_win2.cb_reg2.setChecked(False)
_win2.bus.reg_addr_bytes = 1
_rd["log_read"].clear()
_win2.on_read_all(_rd)
_txt = _rd["log_read"].toPlainText()
assert "1-byte register address mode wraps" in _txt
assert "8 segments" not in _txt
print("2KB Read：1 字节模式回卷提示 OK")

# 2 字节地址越界：提前拦下，不访问总线
_win2.cb_reg2.setChecked(True)
_win2.bus.reg_addr_bytes = 2
_rd["rd_reg"].setText("65000")
_before = len(_win2.bus.calls)
with mock.patch.object(_main, "QMessageBox") as _m4:
    _win2.on_read_all(_rd)
    assert _m4.warning.called
assert len(_win2.bus.calls) == _before
print("2KB Read：offset 越界拦截 OK")
_win2.close()

print("\n%s" % ("ALL PASS" if not failures else "FAILURES: %s" % failures))
sys.exit(1 if failures else 0)
