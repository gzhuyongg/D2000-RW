# -*- coding: utf-8 -*-
"""
SiT register RW 工具（重写版）

对照原 D2000.exe 的「寄存器读写」页签重写，仅保留：
  - 总线初始化（连接方式 SMBus/I2C/SPI、芯片地址或线制、连接/断开、速率）
  - 寄存器写入（支持连续多寄存器，空格或逗号分隔十六进制值）
  - 寄存器读取（按 countx 连续读取，支持整片读取 2K）
  - Normal operation / Debug mode 双标签页

已移除：SBI 功能、电压电流测量。

运行：python main.py   （依赖 PyQt5；ftd2xx.dll 自动从原程序 _internal 目录加载）
"""

import os
import sys
import time

from PyQt5.QtCore import QEvent, QPointF, Qt
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap, QPen
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QSizeGrip, QSizePolicy, QStackedWidget, QTabWidget,
    QVBoxLayout, QWidget,
)

from ftdi_smbus import (
    DEFAULT_SPEED_KHZ, MODE_I2C, MODE_SMBUS, MODE_SPI, FtdiError, FtdiSmbus,
    REG_ADDR_1BYTE, REG_ADDR_2BYTE, open_bus, reg_addr_max, scan_addresses,
    D2XX_OPEN_HINT,
)
import driver_setup

# 只有这些才是「PC / FTDI 驱动层」故障；普通 I2C NACK 不算，
# 否则会把总线上芯片无应答误报成驱动问题。
DRIVER_ERROR_KEYS = (
    "FT_Open failed", "All FTDI interfaces failed", "No FTDI USB device",
    "No usable ftd2xx.dll", "FT_CreateDeviceInfoList failed",
    "FT_GetDeviceInfoList failed", "cannot open any FTDI interface",
    "D2XX: 0 FTDI interface(s) visible", "FT_DEVICE_NOT_OPENED",
)


def is_driver_error(lines):
    """判断扫描结果里是否包含 PC 侧驱动/占用故障，而不是芯片无应答。"""
    return any(any(k in str(line) for k in DRIVER_ERROR_KEYS)
               for line in (lines or []))


# 芯片选择：F3CW(RC38XXX) 在 SPI 地址后输出 1 个哑字节，读取需丢弃首字节；
# Others 视为无哑字节的普通 SPI 芯片，直读不丢弃
CHIP_F3CW = "F3CW(RC38XXX)"
CHIP_NORMAL_PLL = "Normal PLL"

# ---------------------------------------------------------------------------
# 全局蓝色主题（Fusion 风格 + QSS）
# ---------------------------------------------------------------------------
APP_QSS = """
/* ============ 全局 ============ */
QWidget { background-color: #F1F5F9; color: #0F172A;
          font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif; }
QLabel { background: transparent; }

/* ============ 分组卡片 ============ */
QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    margin-top: 14px;
    font-weight: bold;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: #1D4ED8;
}

/* ============ 主按钮 ============ */
QPushButton {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
    border-radius: 7px;
    padding: 5px 14px;
    font-weight: bold;
}
QPushButton:hover { background-color: #1D4ED8; }
QPushButton:pressed { background-color: #1E40AF; }
QPushButton:disabled {
    background-color: #CBD5E1;
    color: #F8FAFC;
    border-color: #CBD5E1;
}

/* ============ 次按钮 ============ */
QPushButton#btnSecondary {
    background-color: #FFFFFF;
    color: #1D4ED8;
    border: 1px solid #93C5FD;
}
QPushButton#btnSecondary:hover { background-color: #EFF6FF; }
QPushButton#btnSecondary:pressed { background-color: #DBEAFE; }
QPushButton#btnSecondary:disabled {
    background-color: #F8FAFC;
    color: #CBD5E1;
    border-color: #E2E8F0;
}

/* ============ 输入区 ============ */
QLineEdit, QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 4px 8px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QPlainTextEdit:focus { border: 1px solid #2563EB; }
QPlainTextEdit { font-family: "Cascadia Mono", Consolas, "Courier New", monospace; font-size: 12px; }

/* ============ 命令列表 ============ */
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 3px;
}
QListWidget::item { padding: 4px 8px; border-radius: 5px; }
QListWidget::item:selected { background-color: #DBEAFE; color: #1E3A8A; }
QListWidget::item:hover { background-color: #EFF6FF; }

/* ============ 地址扫描结果（横向列表） ============ */
QListWidget#addrList { padding: 1px; }
QListWidget#addrList::item {
    padding: 2px 9px; margin-right: 4px;
    border: 1px solid #CBD5E1; border-radius: 5px;
    background-color: #F8FAFC; color: #334155;
}
QListWidget#addrList::item:selected { background-color: #2563EB; color: #FFFFFF; border-color: #1D4ED8; }
QListWidget#addrList::item:hover { background-color: #DBEAFE; }

/* ============ 复选框 ============ */
QCheckBox { spacing: 6px; color: #0F172A; }
QCheckBox::indicator {
    width: 15px; height: 15px;
    border: 1px solid #93C5FD; border-radius: 4px; background-color: #FFFFFF;
}
QCheckBox::indicator:checked { background-color: #2563EB; border-color: #1D4ED8; }
QCheckBox:disabled { color: #94A3B8; }

/* ============ 下拉框 ============ */
QComboBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 4px 8px;
    color: #0F172A;
}
QComboBox:focus { border: 1px solid #2563EB; }
QComboBox:disabled { background-color: #F8FAFC; color: #94A3B8; }
QComboBox QAbstractItemView {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    selection-background-color: #DBEAFE;
    selection-color: #1E3A8A;
}

/* ============ 标签页 ============ */
QTabWidget::pane {
    border: 1px solid #E2E8F0;
    border-radius: 9px;
    background-color: #FFFFFF;
    top: -1px;
}
QTabBar::tab {
    background: #E2E8F0;
    color: #475569;
    padding: 7px 20px;
    border: 1px solid #CBD5E1;
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    margin-right: 2px;
    font-size: 8pt;
    font-weight: bold;
}
QTabBar::tab:selected { background: #2563EB; color: #FFFFFF; border-color: #1D4ED8; }
QTabBar::tab:!selected:hover { background: #CBD5E1; }

/* ============ 标题栏 ============ */
#titleBar { background: #FFFFFF; border-bottom: 2px solid #2563EB; }
#titleBar QLabel { background: transparent; }
QPushButton#tbBtn {
    background: transparent; border: none; color: #475569;
    font-size: 14px; font-weight: bold; padding: 4px 12px; border-radius: 6px;
}
QPushButton#tbBtn:hover { background: #EFF6FF; color: #1D4ED8; }
QPushButton#tbClose:hover { background: #DC2626; color: #FFFFFF; }

/* ============ 滚动条 ============ */
QMenuBar { background-color: #F1F5F9; }
QScrollBar:vertical { background: #F1F5F9; width: 10px; border-radius: 5px; }
QScrollBar::handle:vertical { background: #94A3B8; border-radius: 5px; min-height: 24px; }
QScrollBar::horizontal { background: #F1F5F9; height: 10px; border-radius: 5px; }
QScrollBar::handle:horizontal { background: #94A3B8; border-radius: 5px; min-width: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
"""


# ---------------------------------------------------------------------------
# 输入解析
# ---------------------------------------------------------------------------
def parse_chip_addr(text):
    """Chip address: parsed as hex. >0x7F is treated as 8-bit write address, shifted to 7-bit."""
    s = text.strip()
    if not s:
        raise ValueError("Chip address is empty")
    v = int(s.lower().replace("0x", ""), 16)
    if v > 0x7F:
        v >>= 1
    if not (0 <= v <= 0x7F):
        raise ValueError("Chip address out of range: %s" % s)
    return v


def parse_reg_addr(text, max_val=0xFF):
    """offset address: decimal (no 0x prefix).

    max_val 由寄存器地址字节宽度决定：1 字节 = 0xFF(255)，2 字节 = 0xFFFF(65535)。
    """
    s = text.strip()
    if not s:
        raise ValueError("offset address is empty")
    if s.lower().startswith("0x"):
        raise ValueError("offset address must be decimal (no 0x prefix)")
    try:
        v = int(s, 10)
    except ValueError:
        raise ValueError("offset address must be a decimal number: %s" % s)
    if not (0 <= v <= max_val):
        raise ValueError("offset address out of range 0-%d: %d" % (max_val, v))
    return v


def parse_hex_values(text):
    """Register values: hex, separated by spaces / commas (incl. full-width comma)."""
    s = text.replace("，", ",").replace(",", " ").strip()
    if not s:
        raise ValueError("Register value is empty")
    out = []
    for tok in s.split():
        v = int(tok.lower().replace("0x", ""), 16)
        if not (0 <= v <= 0xFF):
            raise ValueError("Register value out of range: %s" % tok)
        out.append(v)
    return bytes(out)


def parse_int(text, name):
    s = text.strip()
    if not s:
        raise ValueError("%s is empty" % name)
    return int(s, 10)


def hex_dump_lines(data, base=0, width=16):
    """把字节流排成固定 16 列（每行 16 个数）的对齐表格，便于逐列对比。

    首行是列号 00..0F；之后每行以绝对偏移开头，末尾附 ASCII 预览。
    偏移用十六进制，因此 0x100 之后的段落也能直接和前一段对齐比较。
    """
    data = bytes(data)
    lines = ["      " + " ".join("%02X" % i for i in range(width)) + "   ASCII"]
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        hexs = " ".join("%02X" % b for b in chunk).ljust(width * 3 - 1)
        ascii_ = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append("%04X  %s  |%s|" % ((base + off) & 0xFFFFFFFF, hexs, ascii_))
    return lines


def parse_for_count(text):
    """For 循环次数：1-1000000 的整数，或 'infinite'（大小写不敏感）返回 None。

    None 表示无限循环，运行时由 Debug 页的 Stop 按钮中断。
    """
    s = text.strip()
    if not s:
        raise ValueError("For count is empty (enter a number or 'infinite')")
    if s.lower() in ("infinite", "inf"):
        return None
    try:
        v = int(s, 10)
    except ValueError:
        raise ValueError("For count must be a number or 'infinite': %s" % s)
    if not (1 <= v <= 1000000):
        raise ValueError("For count out of range 1-1000000: %d" % v)
    return v


def dbg_validate_loops(cmds):
    """Debug 命令表静态校验：每个 For 必须有一个 Stop 与之配对（允许嵌套）。

    返回 None 表示通过，否则返回可直接展示给用户的错误说明。
    """
    stack = []
    for i, cmd in enumerate(cmds, 1):
        if cmd[0] == "for":
            stack.append(i)
        elif cmd[0] == "stop":
            if not stack:
                return ("Step %d: 'Stop' has no matching 'For'. "
                        "Put a 'For' command before the loop body." % i)
            stack.pop()
    if stack:
        return ("Step %d: 'For' has no matching 'Stop'. "
                "Add a 'Stop' command after the loop body." % stack[-1])
    return None


def dbg_execute_plan(cmds, execute, should_abort=None, on_iteration=None):
    """迭代执行 Debug 命令表，处理 For / Stop 循环（支持嵌套、无限循环中断）。

    cmds              : 命令元组列表，("for", n|None) / ("stop",) / 普通命令
    execute(cmd, step): 执行单条命令（含 For / Stop 的日志输出），可抛 FtdiError
    should_abort()    : 每步调用；返回 True 时立即停止（UI 层在此刷新事件队列）
    on_iteration(n, ctx): 即将进入下一轮时回调，n 为下一轮序号，
                          ctx = {"n": int|None, "iter": 已完成轮数, ...}

    返回 (finished, steps)；finished=False 表示被用户中断。
    For 与 Stop 之间的命令为循环体；次数由 For 指定，None = infinite。
    """
    pc = 0
    step = 0
    loops = []
    aborted = False
    while pc < len(cmds):
        if should_abort is not None and should_abort():
            aborted = True
            break
        cmd = cmds[pc]
        kind = cmd[0]
        if kind == "for":
            n = cmd[1]                       # None = infinite
            loops.append({"start": pc + 1, "remaining": n,
                          "n": n, "iter": 0})
            step += 1
            execute(cmd, step)
            pc += 1
            continue
        if kind == "stop":
            if loops:
                ctx = loops[-1]
                ctx["iter"] += 1
                more = (ctx["remaining"] is None) or (ctx["remaining"] > 1)
                if more:
                    if ctx["remaining"] is not None:
                        ctx["remaining"] -= 1
                    if on_iteration is not None:
                        on_iteration(ctx["iter"] + 1, ctx)
                    pc = ctx["start"]       # 跳回循环体第一条命令
                else:
                    loops.pop()
                    step += 1
                    execute(cmd, step)
                    pc += 1
                continue
            pc += 1                         # 孤立 Stop（校验应先拦下），安全跳过
            continue
        step += 1
        execute(cmd, step)
        pc += 1
    return (not aborted, step)


# ---------------------------------------------------------------------------
# SiTime logo（打包内置的官方 logo 图片）
# ---------------------------------------------------------------------------
def _res_path(name):
    """开发时取源码目录；PyInstaller 打包后取解包目录。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def make_title_logo(h=26):
    """标题栏 logo：完整 SiTime wordmark（红块+黑Time）等比缩放到高度 h。"""
    pm = QPixmap(_res_path("sitime_wordmark.png"))
    if pm.isNull():
        return pm
    return pm.scaledToHeight(h, Qt.SmoothTransformation)


class TitleBar(QWidget):
    """无边框窗口的自定义标题栏：logo + 加粗蓝色标题 + 最小化/最大化/关闭。"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setObjectName("titleBar")
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 4, 4)
        lay.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(make_title_logo(26))
        lay.addWidget(logo, 0, Qt.AlignBottom)
        title = QLabel("Register debug tool")
        tf = QFont()
        tf.setPointSize(13)
        tf.setBold(True)
        title.setFont(tf)
        title.setStyleSheet("color:#1D4ED8;")
        lay.addWidget(title, 0, Qt.AlignBottom)
        lay.addStretch(1)

        def tb_btn(text, name):
            b = QPushButton(text)
            b.setObjectName(name)
            b.setFixedSize(36, 28)
            return b

        self.btn_min = tb_btn("—", "tbBtn")
        self.btn_max = tb_btn("□", "tbBtn")
        self.btn_close = tb_btn("✕", "tbClose")
        for b in (self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(b)
        self.btn_min.clicked.connect(win.showMinimized)
        self.btn_max.clicked.connect(self._toggle_max)
        self.btn_close.clicked.connect(win.close)
        self._drag = None

    def _toggle_max(self):
        if self.win.isMaximized():
            self.win.showNormal()
        else:
            self.win.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.win.isMaximized():
            self._drag = e.globalPos() - self.win.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and (e.buttons() & Qt.LeftButton):
            self.win.move(e.globalPos() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        self._toggle_max()


# ---------------------------------------------------------------------------
# 主窗口
# ---------------------------------------------------------------------------
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SiT Register debug tool")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setWindowIcon(QIcon(QPixmap(_res_path("sitime_logo.png"))))
        self.resize(920, 844)
        self.bus = None
        self.addr7 = None
        self.mode = MODE_SMBUS
        self.wires = 4
        self.reg_addr_bytes = REG_ADDR_1BYTE   # 寄存器地址字节宽度（I2C 可切 2 字节）
        self.spi_dummy = False         # SPI 读取是否丢弃首哑字节（Normal PLL=不丢弃；F3CW=丢弃）
        self._build_ui()
        self._wire()
        self.on_mode_changed(self.cb_conn.currentText())
        self._set_connected(False)

    # ---- UI 构建 ----
    def _build_ui(self):
        f11 = QFont(); f11.setPointSize(11)
        self.f11 = f11
        f12 = QFont(); f12.setPointSize(12)
        self.f12 = f12
        f14 = QFont(); f14.setPointSize(14)
        self.f14 = f14
        # 顶部行标签：小号加粗（蓝色由 blue_label 设置）
        f9b = QFont(); f9b.setPointSize(9); f9b.setBold(True)
        self.f9b = f9b
        # 顶部行输入控件：小一号
        f10 = QFont(); f10.setPointSize(10)
        self.f10 = f10
        # 操作区字段标签：加粗
        flb = QFont(); flb.setPointSize(11); flb.setBold(True)
        self.flb = flb

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(TitleBar(self))
        body = QWidget()
        pad = QVBoxLayout(body)
        pad.setContentsMargins(8, 8, 8, 8)
        root.addWidget(body, 1)
        self._grip = QSizeGrip(self)

        # ---------- 初始化 ----------
        gb_init = QGroupBox("Initialization")
        vb_init = QVBoxLayout(gb_init)
        vb_init.setSpacing(6)
        hb = QHBoxLayout()

        def blue_label(text, font):
            lb = QLabel(text)
            lb.setFont(font)
            pal = lb.palette()
            pal.setColor(QPalette.WindowText, QColor(0x1D, 0x4E, 0xD8))
            lb.setPalette(pal)
            return lb

        lb_chip_sel = blue_label("Chip_SEL", f9b)
        self.cb_chip = QComboBox()
        self.cb_chip.addItems([CHIP_NORMAL_PLL, CHIP_F3CW])
        self.cb_chip.setFont(f10)
        self.cb_chip.setToolTip(
            "F3CW(RC38XXX): SPI reads discard the leading dummy byte after the address (chip-inherent, 0xFF)\n"
            "Normal PLL: ordinary PLL chips without dummy byte, reads are taken as-is")

        lb_conn = blue_label("Protocol", f9b)
        self.cb_conn = QComboBox()
        self.cb_conn.addItems([MODE_SMBUS, MODE_I2C, MODE_SPI])
        self.cb_conn.setFont(f10)

        self.lb_chip = blue_label("Address", f9b)
        fbtn = QFont(); fbtn.setPointSize(10); fbtn.setBold(True)
        self.btn_scan = QPushButton("Scan Addr")
        self.btn_scan.setFont(fbtn)      # 蓝底白字主按钮（与 Connection 同款）
        self.btn_scan.setToolTip(
            "Scan the SMBus / I2C bus (0x03-0x77) and list every device that ACKs")
        self.cb_wires = QComboBox()
        self.cb_wires.addItems(["4-wire", "3-wire"])
        self.cb_wires.setFont(f10)

        # 地址扫描按钮(SMBus/I2C) 与 SPI 线制 共用一个位置，按连接方式切换
        self.stack_addr = QStackedWidget()
        self.stack_addr.addWidget(self.btn_scan)
        self.stack_addr.addWidget(self.cb_wires)
        self.stack_addr.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.stack_addr.setMaximumWidth(120)

        self.btn_connect = QPushButton("Connection")
        self.btn_connect.setFont(fbtn)
        self.btn_disconnect = QPushButton("Disconnect")
        self.btn_disconnect.setFont(fbtn)
        self.btn_disconnect.setObjectName("btnSecondary")

        self.lb_speed = blue_label("Baud rate", f9b)
        self.ed_speed = QLineEdit(str(DEFAULT_SPEED_KHZ[MODE_SMBUS])); self.ed_speed.setFont(f10)
        self.ed_speed.setPlaceholderText("10~6000")
        self.ed_speed.setMinimumWidth(150)

        hb.addWidget(lb_chip_sel)
        hb.addWidget(self.cb_chip, 2)
        hb.addSpacing(8)
        hb.addWidget(lb_conn)
        hb.addWidget(self.cb_conn, 2)
        hb.addSpacing(8)
        hb.addWidget(self.lb_chip)
        hb.addWidget(self.stack_addr, 1)
        hb.addSpacing(8)
        hb.addWidget(self.lb_speed)
        hb.addWidget(self.ed_speed, 2)
        hb.addWidget(self.btn_connect)
        hb.addWidget(self.btn_disconnect)
        vb_init.addLayout(hb)

        # ---------- 第二行：扫描到的地址列表 + I2C 双字节寄存器地址选项 ----------
        self.row_found = QWidget()
        hb_found = QHBoxLayout(self.row_found)
        hb_found.setContentsMargins(0, 0, 0, 0)
        lb_found = blue_label("Found addresses:", f9b)
        self.list_addr = QListWidget()
        self.list_addr.setObjectName("addrList")
        self.list_addr.setFlow(QListWidget.LeftToRight)
        self.list_addr.setWrapping(False)
        self.list_addr.setSelectionMode(QListWidget.SingleSelection)
        self.list_addr.setFixedHeight(30)
        self.list_addr.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_addr.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list_addr.setToolTip(
            "All 7-bit addresses that ACKed. Click one to select it, then press Connection "
            "(double-click connects directly).")
        QListWidgetItem("Click 'Scan Addr' to find devices", self.list_addr)
        self.cb_reg2 = QCheckBox("2-byte register address (0-65535)")
        self.cb_reg2.setFont(f10)
        self.cb_reg2.setToolTip(
            "I2C only: send the register offset as 2 bytes (high byte first), "
            "allowing offset addresses 0-65535")
        hb_found.addWidget(lb_found)
        hb_found.addWidget(self.list_addr, 1)
        hb_found.addWidget(self.cb_reg2)
        vb_init.addWidget(self.row_found)
        pad.addWidget(gb_init)

        # ---------- 操作区：Normal operation / Debug mode 两个标签页 ----------
        self.tabs = QTabWidget()
        pg_norm, self.pages_norm = self._build_op_page(debug=False)
        pg_dbg, self.pages_debug = self._build_debug_page()
        self.tabs.addTab(pg_norm, "Normal operation")
        self.tabs.addTab(pg_dbg, "Debug mode")
        pad.addWidget(self.tabs, 1)

    def _build_op_page(self, debug=False):
        """构建 Normal operation 页（countx + 寄存器写入 + 寄存器读取）。"""
        f12, f14 = self.f12, self.f14
        flb = self.flb
        fbtn = QFont(); fbtn.setPointSize(10); fbtn.setBold(True)
        page = QWidget()
        root = QVBoxLayout(page)
        p = {"debug": debug}

        # countx
        hb2 = QHBoxLayout()
        lb4 = QLabel("Register count per access (countx)"); lb4.setFont(flb)
        ed_countx = QLineEdit("1"); ed_countx.setFont(f12)
        ed_countx.setAlignment(Qt.AlignCenter)
        ed_countx.setFixedWidth(120)
        hb2.addWidget(lb4)
        hb2.addWidget(ed_countx)
        hb2.addStretch(1)
        root.addLayout(hb2)
        p["countx"] = ed_countx

        # 寄存器写入
        gb_wt = QGroupBox("Register Write" + (" (raw, no byte count)" if debug else "")); gb_wt.setFont(f14)
        vb_wt = QVBoxLayout(gb_wt)
        hb_h = QHBoxLayout()
        lb5 = QLabel("Offset address"); lb5.setFont(flb)
        lb6 = QLabel("Register values (hex, separate with space)"); lb6.setFont(flb)
        # 标签与下方输入框列对齐：寄存器值标签在其输入框上方居中
        hb_h.addWidget(lb5, 2)
        hb_h.addWidget(lb6, 4, Qt.AlignCenter)
        hb_h.addStretch(2)
        vb_wt.addLayout(hb_h)
        hb_w = QHBoxLayout()
        ed_wt_reg = QLineEdit(); ed_wt_reg.setPlaceholderText("Decimal")
        ed_wt_val = QLineEdit(); ed_wt_val.setPlaceholderText("Hex, e.g. 0x08 0xFF")
        btn_write = QPushButton("Send")
        btn_write.setFont(fbtn)
        hb_w.addWidget(ed_wt_reg, 2)
        hb_w.addWidget(ed_wt_val, 4)
        hb_w.addWidget(btn_write)
        hb_w.addStretch(2)
        vb_wt.addLayout(hb_w)
        log_write = QPlainTextEdit()
        log_write.setReadOnly(True)
        vb_wt.addWidget(log_write)
        hb_w2 = QHBoxLayout()
        hb_w2.addStretch(1)
        btn_wt_clear = QPushButton("Clear")
        btn_wt_clear.setFont(fbtn)
        btn_wt_clear.setObjectName("btnSecondary")
        hb_w2.addWidget(btn_wt_clear)
        hb_w2.addStretch(1)
        vb_wt.addLayout(hb_w2)
        # v17: 暂存写入区，稍后与读取区左右并排
        p.update(wt_reg=ed_wt_reg, wt_val=ed_wt_val, write=btn_write,
                 log_write=log_write, wt_clear=btn_wt_clear)

        # 寄存器读取
        gb_rd = QGroupBox("Register Read" + (" (raw, no block count)" if debug else "")); gb_rd.setFont(f14)
        vb_rd = QVBoxLayout(gb_rd)
        lb7 = QLabel("Offset address"); lb7.setFont(flb)
        vb_rd.addWidget(lb7)
        hb_r = QHBoxLayout()
        ed_rd_reg = QLineEdit(); ed_rd_reg.setPlaceholderText("Decimal")
        btn_read = QPushButton("Read")
        btn_read.setFont(fbtn)
        btn_read_all = QPushButton("2KB Read")
        btn_read_all.setFont(fbtn)
        btn_read_all.setToolTip(
            "I2C mode only: read 2048 bytes as 256-byte segments, re-issuing the "
            "absolute offset at each page so data past 0xFF is read instead of "
            "wrapping back to 0x00. Tick '2-byte register address' before connecting "
            "to address offsets above 255.")
        hb_r.addWidget(ed_rd_reg, 2)
        hb_r.addWidget(btn_read)
        hb_r.addWidget(btn_read_all)
        hb_r.addStretch(5)
        vb_rd.addLayout(hb_r)
        log_read = QPlainTextEdit()
        log_read.setReadOnly(True)
        # 固定 16 列表格不能被自动软换行打散；窗口窄时用横向滚动条查看。
        log_read.setLineWrapMode(QPlainTextEdit.NoWrap)
        vb_rd.addWidget(log_read)
        hb_r2 = QHBoxLayout()
        hb_r2.addStretch(1)
        btn_rd_clear = QPushButton("Clear")
        btn_rd_clear.setFont(fbtn)
        btn_rd_clear.setObjectName("btnSecondary")
        hb_r2.addWidget(btn_rd_clear)
        hb_r2.addStretch(1)
        vb_rd.addLayout(hb_r2)
        # v17: Write / Read 左右并排（等宽）
        op_row = QHBoxLayout()
        op_row.addWidget(gb_wt, 1)
        op_row.addWidget(gb_rd, 1)
        root.addLayout(op_row, 1)
        p.update(rd_reg=ed_rd_reg, read=btn_read, read_all=btn_read_all,
                 log_read=log_read, rd_clear=btn_rd_clear)

        # 信号
        btn_write.clicked.connect(lambda: self.on_write(p))
        btn_read.clicked.connect(lambda: self.on_read(p))
        btn_read_all.clicked.connect(lambda: self.on_read_all(p))
        btn_wt_clear.clicked.connect(log_write.clear)
        btn_rd_clear.clicked.connect(log_read.clear)

        return page, p

    def _build_debug_page(self):
        """调试模式页：左侧 Debug process / Result 框（含 Run/Clear），右侧 Write / Read / Delay 命令行。

        返回 (页面Widget, 控件字典)。
        """
        flb, f12 = self.flb, self.f12
        fbtn = QFont(); fbtn.setPointSize(10); fbtn.setBold(True)
        page = QWidget()
        root = QHBoxLayout(page)
        p = {"debug": True, "cmds": []}
        # 运行时状态：Run 按钮在循环中变成 Stop，用于中断 infinite 循环
        self._dbg_running = False
        self._dbg_abort = False

        # ---- 左列：Debug process + Result ----
        vb_left = QVBoxLayout()
        lb_proc = QLabel("Debug process"); lb_proc.setFont(flb)
        vb_left.addWidget(lb_proc)
        hb_run = QHBoxLayout()
        btn_run = QPushButton("Run"); btn_run.setFont(fbtn)
        btn_clear = QPushButton("Clear"); btn_clear.setFont(fbtn)
        btn_clear.setObjectName("btnSecondary")
        btn_up = QPushButton("Up"); btn_up.setFont(fbtn)
        btn_up.setObjectName("btnSecondary"); btn_up.setFixedWidth(56)
        btn_down = QPushButton("Down"); btn_down.setFont(fbtn)
        btn_down.setObjectName("btnSecondary"); btn_down.setFixedWidth(70)
        btn_del = QPushButton("Delete"); btn_del.setFont(fbtn)
        btn_del.setObjectName("btnSecondary"); btn_del.setFixedWidth(84)
        hb_run.addWidget(btn_run)
        hb_run.addWidget(btn_clear)
        hb_run.addStretch(1)
        hb_run.addWidget(btn_up)
        hb_run.addWidget(btn_down)
        hb_run.addWidget(btn_del)
        vb_left.addLayout(hb_run)
        ed_proc = QListWidget(); ed_proc.setFont(f12)
        ed_proc.setDragDropMode(QListWidget.InternalMove)
        ed_proc.setSelectionMode(QListWidget.SingleSelection)
        ed_proc.setAlternatingRowColors(True)
        vb_left.addWidget(ed_proc, 5)
        hb_res = QHBoxLayout()
        lb_res = QLabel("Result"); lb_res.setFont(flb)
        btn_res_clear = QPushButton("Clear"); btn_res_clear.setFont(fbtn)
        btn_res_clear.setObjectName("btnSecondary")
        btn_res_clear.setFixedWidth(78)
        hb_res.addWidget(lb_res)
        hb_res.addStretch(1)
        hb_res.addWidget(btn_res_clear)
        vb_left.addLayout(hb_res)
        ed_res = QPlainTextEdit(); ed_res.setReadOnly(True)
        # infinite 循环会持续写日志，限制最大行数避免内存无限增长
        ed_res.setMaximumBlockCount(3000)
        vb_left.addWidget(ed_res, 4)
        root.addLayout(vb_left, 6)

        # ---- 右列：Write / Read / Delay 命令构建（卡片化） ----
        gb_build = QGroupBox("Command Builder"); gb_build.setFont(self.f14)
        vb_right = QVBoxLayout(gb_build)
        vb_right.setSpacing(10)
        vb_right.setContentsMargins(14, 16, 14, 14)

        # 表头：字段名对齐说明
        head = QHBoxLayout()
        head.addSpacing(52)
        for txt, w in (("Offset", 96), ("CountX", 78), ("Value (hex)", 160)):
            lb = QLabel(txt); lb.setFont(self.f9b)
            lb.setFixedWidth(w)
            head.addWidget(lb)
        head.addStretch(1)
        vb_right.addLayout(head)

        def field(ph, w):
            e = QLineEdit(); e.setFont(f12); e.setPlaceholderText(ph)
            e.setFixedWidth(w)
            return e

        def add_row(label, color, fields, on_add):
            hb = QHBoxLayout()
            lb = QLabel(label); lb.setFont(flb)
            lb.setFixedWidth(48)
            lb.setStyleSheet("color:%s;" % color)
            hb.addWidget(lb)
            for e in fields:
                hb.addWidget(e)
            b = QPushButton("Add"); b.setFont(fbtn)
            b.setFixedWidth(70)
            hb.addWidget(b)
            hb.addStretch(1)
            vb_right.addLayout(hb)
            b.clicked.connect(on_add)
            return b

        e_wo = field("0", 96)
        e_wc = field("1", 78)
        e_wv = field("0x08 0xFF", 160)
        add_row("Write", "#2563EB", [e_wo, e_wc, e_wv],
                lambda: self.on_dbg_add_write(p))

        e_ro = field("0", 96)
        e_rc = field("1", 78)
        add_row("Read", "#059669", [e_ro, e_rc],
                lambda: self.on_dbg_add_read(p))

        e_dm = field("100 ms", 96)
        add_row("Delay", "#D97706", [e_dm],
                lambda: self.on_dbg_add_delay(p))

        # 循环控制：For <次数|infinite> ... Stop 之间为循环体（可嵌套）
        e_fn = field("5 or infinite", 96)
        e_fn.setToolTip("Loop iterations (1-1000000) or 'infinite'. "
                        "Every 'For' must be paired with a 'Stop'.")
        add_row("For", "#7C3AED", [e_fn],
                lambda: self.on_dbg_add_for(p))

        lb_stop_note = QLabel("loop end")
        lb_stop_note.setFont(self.f10)
        lb_stop_note.setFixedWidth(96)       # 与 For 输入框同宽，Add 按钮对齐
        lb_stop_note.setStyleSheet("color:#64748B;")
        add_row("Stop", "#DC2626", [lb_stop_note],
                lambda: self.on_dbg_add_stop(p))

        tip = QLabel("提示：命令按列表顺序执行；拖动或使用 Up/Down 调整顺序，\n"
                     "选中后按 Delete 键删除。执行前请先连接设备。\n"
                     "For <次数|infinite> 与 Stop 之间为循环范围（可嵌套）；\n"
                     "infinite 循环请点运行中的红色 Stop 按钮中断。")
        tip.setFont(self.f10)
        tip.setStyleSheet("color:#64748B; padding-top:10px;")
        tip.setWordWrap(True)
        vb_right.addStretch(1)
        vb_right.addWidget(tip)
        root.addWidget(gb_build, 5)

        p.update(cmd_run=btn_run, cmd_clear=btn_clear, proc=ed_proc, result=ed_res,
                 res_clear=btn_res_clear,
                 w_off=e_wo, w_cnt=e_wc, w_val=e_wv, r_off=e_ro, r_cnt=e_rc,
                 d_ms=e_dm, f_cnt=e_fn)
        # 连接状态复用 write/read/read_all 键（统一控制 Run 按钮可用性）
        p["write"] = p["read"] = p["read_all"] = btn_run
        btn_run.clicked.connect(lambda: self.on_dbg_run(p))
        btn_clear.clicked.connect(lambda: self.on_dbg_clear(p))
        btn_up.clicked.connect(lambda: self.on_dbg_move(p, -1))
        btn_down.clicked.connect(lambda: self.on_dbg_move(p, +1))
        btn_del.clicked.connect(lambda: self.on_dbg_delete(p))
        btn_res_clear.clicked.connect(ed_res.clear)
        # 拖动排序后同步命令列表
        ed_proc.model().rowsMoved.connect(lambda *a: self._dbg_sync(p))
        # Delete 键删除选中命令
        ed_proc.installEventFilter(self)
        return page, p

    def on_dbg_add_write(self, p):
        try:
            off = parse_reg_addr(p["w_off"].text(), self._reg_addr_max())
            cnt = parse_int(p["w_cnt"].text(), "CountX")
            if not (1 <= cnt <= 2048):
                raise ValueError("CountX must be between 1 and 2048")
            vals = parse_hex_values(p["w_val"].text())
            if len(vals) != cnt:
                raise ValueError("Value Hex has %d value(s) but CountX=%d"
                                 % (len(vals), cnt))
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return
        hexs = " ".join("0x%02X" % b for b in vals)
        self._dbg_add_cmd(p, ("write", off, vals))

    def on_dbg_add_read(self, p):
        try:
            off = parse_reg_addr(p["r_off"].text(), self._reg_addr_max())
            cnt = parse_int(p["r_cnt"].text(), "CountX")
            if not (1 <= cnt <= 2048):
                raise ValueError("CountX must be between 1 and 2048")
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return
        self._dbg_add_cmd(p, ("read", off, cnt))

    def on_dbg_add_delay(self, p):
        try:
            ms = parse_int(p["d_ms"].text(), "Delay(ms)")
            if not (1 <= ms <= 3600000):
                raise ValueError("Delay must be between 1 and 3600000 ms")
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return
        self._dbg_add_cmd(p, ("delay", ms))

    def on_dbg_add_for(self, p):
        """For 命令：循环次数（1-1000000）或 'infinite'（存为 None）。"""
        try:
            n = parse_for_count(p["f_cnt"].text())
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return
        self._dbg_add_cmd(p, ("for", n))

    def on_dbg_add_stop(self, p):
        """Stop 命令：与 For 配对，标记循环体结束。"""
        self._dbg_add_cmd(p, ("stop",))

    # ---- 命令列表维护：列表控件是唯一数据源，cmds 从它同步 ----
    @staticmethod
    def _dbg_cmd_text(cmd):
        if cmd[0] == "write":
            _, off, vals = cmd
            return "Write  offset=%d  count=%d  values=%s" % (
                off, len(vals), " ".join("0x%02X" % b for b in vals))
        if cmd[0] == "read":
            _, off, cnt = cmd
            return "Read   offset=%d  count=%d" % (off, cnt)
        if cmd[0] == "for":
            return "For    %s" % ("infinite" if cmd[1] is None
                                  else "%d times" % cmd[1])
        if cmd[0] == "stop":
            return "Stop   (end of For loop)"
        return "Delay  %d ms" % cmd[1]

    def _dbg_sync(self, p):
        lw = p["proc"]
        p["cmds"] = [lw.item(i).data(Qt.UserRole) for i in range(lw.count())]

    def _dbg_add_cmd(self, p, cmd):
        it = QListWidgetItem(self._dbg_cmd_text(cmd))
        it.setData(Qt.UserRole, cmd)
        if cmd[0] == "for":
            it.setForeground(QColor("#7C3AED"))
        elif cmd[0] == "stop":
            it.setForeground(QColor("#DC2626"))
        p["proc"].addItem(it)
        p["proc"].setCurrentItem(it)
        p["proc"].scrollToItem(it)
        self._dbg_sync(p)

    def on_dbg_delete(self, p):
        lw = p["proc"]
        row = lw.currentRow()
        if row < 0:
            return
        lw.takeItem(row)
        lw.setCurrentRow(min(row, lw.count() - 1))
        self._dbg_sync(p)

    def on_dbg_move(self, p, delta):
        """delta=-1 上移一行，+1 下移一行。"""
        lw = p["proc"]
        row = lw.currentRow()
        if row < 0:
            return
        tgt = row + delta
        if not (0 <= tgt < lw.count()):
            return
        it = lw.takeItem(row)
        lw.insertItem(tgt, it)
        lw.setCurrentRow(tgt)
        self._dbg_sync(p)

    def on_dbg_clear(self, p):
        p["proc"].clear()
        p["cmds"].clear()

    def on_dbg_run(self, p):
        """执行 Debug 命令表；循环中按钮变成 Stop，再次点击即中断。"""
        if getattr(self, "_dbg_running", False):
            self._dbg_abort = True          # 运行中点击 = 请求中断
            return
        if not self.bus:
            QMessageBox.warning(self, "Not Connected", "Please click Connection first")
            return
        self._dbg_sync(p)   # 以列表当前顺序为准（含拖动排序）
        cmds = list(p["cmds"])
        if not cmds:
            QMessageBox.warning(self, "Empty", "Debug process is empty")
            return
        err = dbg_validate_loops(cmds)
        if err:
            QMessageBox.warning(self, "Loop Error", err)
            return

        log = p["result"]
        btn = p["cmd_run"]
        self._dbg_running = True
        self._dbg_abort = False
        btn.setText("Stop")
        btn.setStyleSheet("background-color:#DC2626; color:#FFFFFF;")
        btn.setEnabled(True)

        def should_abort():
            QApplication.processEvents()    # 保证 Stop 按钮可点、日志实时刷新
            return self._dbg_abort

        def on_iteration(n, ctx):
            total = "infinite" if ctx["n"] is None else str(ctx["n"])
            self._log(log, "---- For iteration %d/%s ----" % (n, total))

        def execute(cmd, step):
            kind = cmd[0]
            if kind == "for":
                n = cmd[1]
                self._log(log, "[%d] For %s -- begin loop"
                          % (step, "infinite" if n is None else "%d times" % n))
                return
            if kind == "stop":
                self._log(log, "[%d] For loop finished" % step)
                return
            QApplication.processEvents()
            try:
                if kind == "write":
                    _, off, vals = cmd
                    self._hw_op(log, lambda o=off, v=vals:
                                self.bus.debug_write_regs(self.addr7, o, v))
                    hexs = " ".join("0x%02X" % b for b in vals)
                    note = ""
                    if self.mode == MODE_SMBUS:
                        # SiT 块协议：写必须带字节计数，否则芯片丢弃整笔事务
                        note = " (block write, byte count = %d)" % len(vals)
                    self._log(log, "[%d] Write OK: offset[%d..%d] <= %s%s"
                              % (step, off, off + len(vals) - 1, hexs, note))
                elif kind == "read":
                    _, off, cnt = cmd
                    count, data = self._hw_op(log, lambda o=off, c=cnt:
                                              self.bus.debug_read_regs(self.addr7, o, c))
                    hexs = " ".join("0x%02X" % b for b in data)
                    note = ""
                    if self.mode == MODE_SMBUS:
                        # SiT 块协议：读回送的首字节是块长度计数，已自动剥离
                        note = " (block read, byte count = %d)" % count
                    self._log(log, "[%d] Read OK: offset[%d..%d] => %s%s"
                              % (step, off, off + count - 1, hexs, note))
                else:
                    ms = cmd[1]
                    self._log(log, "[%d] Delay %d ms..." % (step, ms))
                    end = time.time() + ms / 1000.0
                    while time.time() < end:
                        QApplication.processEvents()
                        if self._dbg_abort:
                            return
                        time.sleep(min(0.05, max(0.0, end - time.time())))
                    self._log(log, "[%d] Delay done" % step)
            except FtdiError as e:
                self._log(log, "[%d] Failed: %s" % (step, e))
                raise

        try:
            finished, steps = dbg_execute_plan(
                cmds, execute, should_abort=should_abort,
                on_iteration=on_iteration)
            if finished:
                self._log(log, "Done (%d step(s) executed)" % steps)
            else:
                self._log(log, "Stopped by user")
        except FtdiError:
            pass            # 具体错误已在 execute 里记录
        finally:
            self._dbg_running = False
            self._dbg_abort = False
            btn.setText("Run")
            btn.setStyleSheet("")
            btn.setEnabled(self.bus is not None)

    def eventFilter(self, obj, ev):
        """Debug process 列表：按 Delete 键删除选中命令。"""
        if obj is self.pages_debug.get("proc") and ev.type() == QEvent.KeyPress \
                and ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.on_dbg_delete(self.pages_debug)
            return True
        return super().eventFilter(obj, ev)

    # ---- 信号 ----
    def _wire(self):
        self.cb_conn.currentTextChanged.connect(self.on_mode_changed)
        self.btn_connect.clicked.connect(self.on_connect)
        self.btn_disconnect.clicked.connect(self.on_disconnect)
        self.btn_scan.clicked.connect(self.on_scan)
        self.list_addr.itemDoubleClicked.connect(self._on_addr_double_click)
        self.cb_reg2.stateChanged.connect(lambda *_: self._update_reg_placeholders())

    # ---- 连接方式联动 ----
    def on_mode_changed(self, mode):
        self.mode = mode
        is_spi = (mode == MODE_SPI)
        self.stack_addr.setCurrentIndex(1 if is_spi else 0)
        self.lb_chip.setText("SPI Wire" if is_spi else "Address")
        self.lb_speed.setText("Rate" if is_spi else "Baud rate")
        self.btn_connect.setText("Connection")
        self.wires = 3 if self.cb_wires.currentText().startswith("3") else 4
        self.ed_speed.setText(str(DEFAULT_SPEED_KHZ.get(mode, 100)))
        # SPI 无地址概念：隐藏扫描结果行；双字节寄存器地址选项仅 I2C 可用
        self.row_found.setVisible(not is_spi)
        self.cb_reg2.setVisible(mode == MODE_I2C)
        # 2KB 顺序长读只对 I2C 的 EEPROM 有意义；SMBus / SPI 下隐藏该按钮。
        # 只操作 Normal 页：Debug 页的 "read_all" 键复用的是 Run 按钮，不能隐藏。
        self.pages_norm["read_all"].setVisible(mode == MODE_I2C)
        # 换协议后旧的扫描结果不再适用
        self.list_addr.clear()
        QListWidgetItem("Click 'Scan Addr' to find devices", self.list_addr)
        self._update_reg_placeholders()

    def _reg_addr_max(self):
        """当前允许的最大 offset address（随 I2C 双字节选项变化）。"""
        if self.bus is not None:
            return reg_addr_max(self.reg_addr_bytes)   # 已连接：严格按连接时的字节宽度
        width = (REG_ADDR_2BYTE if (self.mode == MODE_I2C and self.cb_reg2.isChecked())
                 else REG_ADDR_1BYTE)
        return reg_addr_max(width)

    def _update_reg_placeholders(self):
        """把各输入框的 offset 范围提示同步到当前寄存器地址字节宽度。"""
        tip = "0-127" if self.mode == MODE_SPI else "0-%d" % self._reg_addr_max()
        for p in (self.pages_norm, self.pages_debug):
            if "wt_reg" not in p:
                continue
            for key in ("wt_reg", "rd_reg"):
                p[key].setPlaceholderText(tip)
                p[key].setToolTip("Offset address, decimal. Range follows the "
                                  "register address width (I2C 2-byte option: 0-65535).")
        if "w_off" in self.pages_debug:
            for key in ("w_off", "r_off"):
                self.pages_debug[key].setPlaceholderText(tip)
                self.pages_debug[key].setToolTip("Offset address, decimal.")

    # ---- 状态 ----
    def _set_connected(self, ok):
        for p in (self.pages_norm, self.pages_debug):
            p["write"].setEnabled(ok)
            p["read"].setEnabled(ok)
            p["read_all"].setEnabled(ok)
        self.btn_connect.setEnabled(not ok)
        self.btn_disconnect.setEnabled(ok)
        self.cb_conn.setEnabled(not ok)
        self.cb_chip.setEnabled(not ok)
        self.cb_wires.setEnabled(not ok)
        self.btn_scan.setEnabled(not ok)
        self.list_addr.setEnabled(not ok)
        self.cb_reg2.setEnabled(not ok)
        self.ed_speed.setEnabled(not ok)

    def _log(self, box, msg):
        box.appendPlainText("[%s] %s" % (time.strftime("%H:%M:%S"), msg))

    # ---- 地址扫描 ----
    def _selected_addr(self):
        """返回地址列表中当前选中的 7 位地址；未选中/空态时返回 None。"""
        it = self.list_addr.currentItem()
        if it is None:
            return None
        v = it.data(Qt.UserRole)
        return int(v) if v is not None else None

    def _set_addr_items(self, hits, driver_error=False):
        """把扫描到的地址填进列表（同时显示 8 位写地址，便于对照芯片手册）。"""
        self.list_addr.clear()
        if not hits:
            msg = ("PC / FTDI driver problem - see the log for details"
                   if driver_error else
                   "No device found - check power / wiring / pull-ups")
            QListWidgetItem(msg, self.list_addr)
            return
        for a in hits:
            it = QListWidgetItem("0x%02X  (W 0x%02X)" % (a, (a << 1) & 0xFF))
            it.setData(Qt.UserRole, a)
            self.list_addr.addItem(it)
        self.list_addr.setCurrentRow(0)

    def on_scan(self):
        """扫描 SMBus / I2C 总线，列出所有应答的 7 位地址。"""
        mode = self.cb_conn.currentText()
        if mode == MODE_SPI:
            QMessageBox.information(self, "Scan", "SPI has no device addresses; nothing to scan.")
            return
        try:
            speed = parse_int(self.ed_speed.text(), "Baud rate")
            if not (10 <= speed <= 6000):
                raise ValueError("Speed must be between 10 and 6000 kbps")
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return
        # 扫描要独占适配器：已连接时先断开
        if self.bus:
            try:
                self.bus.close()
            except Exception:
                pass
            self.bus = None
            self._set_connected(False)
            self._log(self.pages_norm["log_write"], "Disconnected before address scan")

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            dummy = (self.cb_chip.currentText() == CHIP_F3CW)
            hits, desc, errors = scan_addresses(mode, speed, wires=4, dummy=dummy)
        except FtdiError as e:
            msg = str(e)
            if is_driver_error([msg]):
                msg += "\n\n" + D2XX_OPEN_HINT
            QMessageBox.critical(self, "Scan Failed", msg)
            hits, desc, errors = [], "", [str(e)]
        finally:
            QApplication.restoreOverrideCursor()

        drv_err = is_driver_error(errors)
        self._set_addr_items(hits, driver_error=drv_err)
        for box in (self.pages_norm["log_write"], self.pages_norm["log_read"]):
            self._log(box, "%s address scan 0x03-0x77 @ %d kHz on %s"
                      % (mode, speed, desc or "adapter"))
            if hits:
                self._log(box, "Found %d device(s): %s"
                          % (len(hits), ", ".join("0x%02X" % a for a in hits)))
                self._log(box, "  (7-bit address; 8-bit write = addr<<1). "
                               "Select one in 'Found addresses', then click Connection.")
            elif drv_err:
                self._log(box, "PC / FTDI driver problem - NOT a chip power, "
                               "wiring or pull-up issue.")
                self._log(box, "  %s" % D2XX_OPEN_HINT)
            else:
                self._log(box, "No device acked -> check chip power, SCL/SDA wiring "
                               "(ADBUS0=SCL, ADBUS1=SDA), 4.7k pull-ups and common GND.")
            diag = [line for line in errors if str(line).startswith("D2XX:")]
            rest = [line for line in errors if not str(line).startswith("D2XX:")]
            for line in diag[:6]:
                self._log(box, "  %s" % line)
            for line in rest[:4]:
                self._log(box, "  scan note: %s" % line)

    def _on_addr_double_click(self, _item=None):
        """双击某个扫描到的地址直接连接（未选中/空态时忽略）。"""
        if self.bus or self._selected_addr() is None:
            return
        self.on_connect()

    # ---- 事件 ----
    def on_connect(self):
        mode = self.cb_conn.currentText()
        try:
            speed = parse_int(self.ed_speed.text(), "Baud rate")
            if not (10 <= speed <= 6000):
                raise ValueError("Speed must be between 10 and 6000 kbps")
            if mode == MODE_SPI:
                addr = None
                wires = 3 if self.cb_wires.currentText().startswith("3") else 4
                reg_bytes = REG_ADDR_1BYTE
            else:
                addr = self._selected_addr()
                if addr is None:
                    QMessageBox.information(
                        self, "No Address Selected",
                        "Click 'Scan Addr' first, then select one of the found addresses.")
                    return
                wires = 4
                reg_bytes = (REG_ADDR_2BYTE if (mode == MODE_I2C and self.cb_reg2.isChecked())
                             else REG_ADDR_1BYTE)
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            # F3CW(RC38XXX)：SPI 读取丢弃首哑字节；Others：直读不丢弃
            dummy = (self.cb_chip.currentText() == CHIP_F3CW)
            self.bus = open_bus(mode, speed, addr7=addr, wires=wires, dummy=dummy,
                                reg_addr_bytes=reg_bytes)
            self.addr7 = addr
            self.mode = mode
            self.wires = wires
            self.reg_addr_bytes = reg_bytes
            self.spi_dummy = dummy
        except FtdiError as e:
            self.bus = None
            QMessageBox.critical(self, "Connect Failed", str(e))
            self._log(self.pages_norm["log_write"], "Connect failed: %s" % e)
            return
        finally:
            QApplication.restoreOverrideCursor()

        self._set_connected(True)
        width_note = (", 2-byte register address (0-65535)"
                      if reg_bytes == REG_ADDR_2BYTE else "")
        if mode == MODE_SPI:
            self._log(self.pages_norm["log_write"], "SPI connected: %s, %d-wire, speed %d kHz, chip %s (%s)%s"
                      % (self.bus.device_desc, wires, speed,
                         self.cb_chip.currentText(),
                         "reads discard leading dummy byte" if dummy else "reads as-is",
                         " (data confirmed)" if self.bus.probe_ok else " (MISO has no valid data now)"))
        elif self.bus.probe_ok:
            self._log(self.pages_norm["log_write"],
                      "%s connected: %s, chip address 0x%02X (ack confirmed), speed %d kHz%s"
                      % (mode, self.bus.device_desc, addr, speed, width_note))
        else:
            self._log(self.pages_norm["log_write"], "%s connected: %s, speed %d kHz. Note: address 0x%02X not acked"
                      " (chip not powered or not wired to this adapter)'s data lines; reads/writes will re-check"
                      % (mode, self.bus.device_desc, speed, addr))
            for line in getattr(self.bus, "last_errors", []):
                self._log(self.pages_norm["log_write"], line)
            self._log_scan_hint()
        if mode == MODE_SPI:
            for line in getattr(self.bus, "last_errors", []):
                self._log(self.pages_norm["log_write"], line)

    def _log_scan_hint(self):
        """连接时地址不应答：在当前总线上快速探测，并提示用 Scan Addr 刷新列表。"""
        log = self.pages_norm["log_write"]
        if not self.bus:
            return
        hits = []
        try:
            for a in range(0x03, 0x78):
                try:
                    if self.bus.probe(a):
                        hits.append(a)
                except Exception:
                    pass
        except Exception:
            return
        if hits:
            self._log(log, "Quick probe found: %s" % ", ".join("0x%02X" % a for a in hits))
        else:
            self._log(log, "Quick probe: no device acked -> check power, SCL/SDA wiring, "
                           "pull-ups and common GND.")
        self._log(log, "  -> Click 'Scan Addr' to refresh the address list, then select the correct device.")

    def _reconnect_probe(self):
        """断开并按当前连接方式重连（用于通道自愈）。"""
        if self.bus:
            try:
                self.bus.close()
            except Exception:
                pass
        self.bus = None
        try:
            speed = int(self.ed_speed.text().strip() or
                        str(DEFAULT_SPEED_KHZ.get(self.mode, 100)), 10)
        except ValueError:
            speed = DEFAULT_SPEED_KHZ.get(self.mode, 100)
        bus = open_bus(self.mode, speed, addr7=self.addr7, wires=self.wires,
                      dummy=self.spi_dummy, reg_addr_bytes=self.reg_addr_bytes)
        self.bus = bus
        self._set_connected(True)
        return bus

    def _probe_desc(self):
        if self.mode == MODE_SPI:
            return "MISO has no valid data"
        return "address 0x%02X not acked" % (self.addr7 or 0)

    def _hw_op(self, logbox, fn):
        """执行硬件操作 fn()。若连接时未确认到设备，先重探通道；失败后再重探并重试一次。"""
        if self.bus.probe_ok is False:
            self._log(logbox, "%s, re-probing channels..." % self._probe_desc())
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self._reconnect_probe()
            except FtdiError as e:
                raise FtdiError("Re-probe failed: %s" % e)
            finally:
                QApplication.restoreOverrideCursor()
            if self.bus.probe_ok:
                self._log(logbox, "Reconnected: %s (%s)"
                          % (self.bus.device_desc,
                             "MISO data valid" if self.mode == MODE_SPI
                             else "address 0x%02X acked" % (self.addr7 or 0)))
        try:
            return fn()
        except FtdiError as e:
            if self.bus.probe_ok is False:
                self._log(logbox, "Operation failed (%s), retrying after channel re-probe..." % e)
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    self._reconnect_probe()
                except FtdiError:
                    raise
                finally:
                    QApplication.restoreOverrideCursor()
                if self.bus.probe_ok:
                    self._log(logbox, "Reconnected: %s (%s)"
                              % (self.bus.device_desc,
                                 "MISO data valid" if self.mode == MODE_SPI
                                 else "address 0x%02X acked" % (self.addr7 or 0)))
                    return fn()
            raise

    def on_disconnect(self):
        if self.bus:
            try:
                self.bus.close()
            except Exception:
                pass
            self.bus = None
        self._set_connected(False)
        self._log(self.pages_norm["log_write"], "%s disconnected" % self.mode)

    def on_write(self, p):
        if not self.bus:
            QMessageBox.warning(self, "Not Connected", "Please click Connection first")
            return
        log = p["log_write"]
        tag = "Debug" if p["debug"] else "Normal"
        try:
            reg = parse_reg_addr(p["wt_reg"].text(), self._reg_addr_max())
            data = parse_hex_values(p["wt_val"].text())
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._hw_op(log, lambda: self.bus.debug_write_regs(self.addr7, reg, data)
                        if p["debug"]
                        else self.bus.write_regs(self.addr7, reg, data))
        except FtdiError as e:
            self._log(log, "Write failed: %s" % e)
            QMessageBox.critical(self, "Write Failed", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()

        hexs = " ".join("0x%02X" % b for b in data)
        if len(data) == 1:
            self._log(log, "[%s] Write OK: offset[%d] <= %s" % (tag, reg, hexs))
        else:
            self._log(log, "[%s] Write OK: offset[%d..%d] <= %s"
                      % (tag, reg, reg + len(data) - 1, hexs))

    def on_read(self, p):
        if not self.bus:
            QMessageBox.warning(self, "Not Connected", "Please click Connection first")
            return
        log = p["log_read"]
        tag = "Debug" if p["debug"] else "Normal"
        try:
            reg = parse_reg_addr(p["rd_reg"].text(), self._reg_addr_max())
            n = parse_int(p["countx"].text(), "countx")
            if not (1 <= n <= 2048):
                raise ValueError("countx must be between 1 and 2048")
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            count, data = self._hw_op(
                log,
                lambda: self.bus.debug_read_regs(self.addr7, reg, n) if p["debug"]
                else self.bus.read_regs(self.addr7, reg, n))
        except FtdiError as e:
            self._log(log, "Read failed: %s" % e)
            QMessageBox.critical(self, "Read Failed", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()

        hexs = " ".join("0x%02X" % b for b in data)
        if getattr(self.bus, "block_len_set", None):
            self._log(log, "Block length (index 7) set to %d, %d bytes returned"
                      % (self.bus.block_len_set, count))
        if count == 1:
            self._log(log, "[%s] Read OK: offset[%d] => %s" % (tag, reg, hexs))
        else:
            # 固定 16 列输出：长长的一串数值软换行后没法对比，排成表格后
            # 每行偏移固定、同一列永远是同一字节序号，便于和另一次读取比对。
            self._log(log, "[%s] Read OK: %d bytes, offset[%d..%d]"
                      " (16 values per row, offset at left)"
                      % (tag, count, reg, reg + count - 1))
            self._dump_hex(log, data, base=reg)

    def on_read_all(self, p):
        """I2C 专用：从 offset address 起读 2048 字节（整片 2K）。

        芯片的顺序读偏移只在低 8 位自增，一次读满 256 字节后指针回到 0x00，
        继续读只会重复开头的数据。底层 read_regs 会按 256 字节页分段、每段
        重新下发绝对偏移，因此 0x100 之后的内容是真实数据而不是回卷副本。
        """
        # 2KB 顺序长读只对 I2C EEPROM 有意义。SMBus 走 Index Block（每次读都要
        # 先回送字节计数），SPI 按帧访问，都不适用；UI 已隐藏按钮，这里再兜一层。
        if self.mode != MODE_I2C:
            QMessageBox.information(
                self, "2KB Read",
                "2KB Read is only available in I2C mode.\n"
                "Select I2C in Protocol, then click Connection again.")
            return
        if not self.bus:
            QMessageBox.warning(self, "Not Connected", "Please click Connection first")
            return
        log = p["log_read"]
        tag = "Debug" if p["debug"] else "Normal"
        try:
            start = parse_reg_addr(p["rd_reg"].text(), self._reg_addr_max())
        except ValueError as e:
            QMessageBox.warning(self, "Input Error", str(e))
            return
        total = 2048
        space = self._reg_addr_max() + 1
        two_byte = space > 0x100
        if two_byte and start + total > space:
            QMessageBox.warning(
                self, "2KB Read",
                "Offset %d + 2048 exceeds the 2-byte address space (0-65535).\n"
                "Use a start offset <= %d." % (start, space - total))
            return
        if not two_byte and start + total > 0x100:
            self._log(log, "[%s] Note: 1-byte register address mode wraps at 0x100; "
                      "the first 256 bytes will repeat after that. Tick "
                      "'2-byte register address (0-65535)' BEFORE connecting to read "
                      "the data beyond offset 255." % tag)

        QApplication.setOverrideCursor(Qt.WaitCursor)
        t0 = time.time()
        try:
            # 仅 I2C：底层按 256 字节页分段重发偏移，避免地址回卷。
            count, data = self._hw_op(
                log, lambda: self.bus.read_regs(self.addr7, start, total))
        except FtdiError as e:
            self._log(log, "Bulk read failed: %s" % e)
            QMessageBox.critical(self, "Bulk Read Failed", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()

        dt = time.time() - t0
        segs = getattr(self.bus, "read_segments", None) or []
        if len(segs) > 1:
            self._log(log, "[%s] Bulk read OK: %d bytes from offset=%d in %.2fs "
                      "(%d segments, offset re-issued at each 256-byte page)"
                      % (tag, count, start, dt, len(segs)))
            self._log(log, "[%s] Segment offsets: %s"
                      % (tag, ", ".join("0x%04X..0x%04X" % (o, o + c - 1)
                                        for o, c in segs)))
        else:
            self._log(log, "[%s] Bulk read OK: %d bytes from offset=%d in %.2fs"
                      % (tag, count, start, dt))
        self._dump_hex(log, data, base=start)

    def _dump_hex(self, log, data, base=0):
        """固定 16 列输出（列号 + 绝对偏移 + 16 个值 + ASCII）。"""
        for line in hex_dump_lines(data, base):
            log.appendPlainText(line)

    # ---- 关闭窗口时清理 ----
    def resizeEvent(self, event):
        # 无边框窗口：右下角浮动尺寸手柄，用于拖拽调整窗口大小
        self._grip.move(self.width() - 18, self.height() - 18)
        super().resizeEvent(event)

    def closeEvent(self, event):
        if self.bus:
            try:
                self.bus.close()
            except Exception:
                pass
            self.bus = None
        event.accept()


def _ensure_driver_ui():
    """首次启动时自动装好 FTDI D2XX 驱动；返回一条可写进日志的说明。

    已经装过（ftdibus.sys 存在）时完全静默，不弹窗、不提权。
    """
    try:
        if driver_setup.is_driver_installed():
            return None
    except Exception:
        return None

    if not driver_setup.driver_files_present():
        return ("Driver: bundled FTDI files are missing "
                "(_internal/driver/...). Install FTDI CDM 2.12.36.4 manually.")

    box = QMessageBox()
    box.setWindowTitle("FTDI Driver Setup")
    box.setIcon(QMessageBox.Information)
    box.setText("The FTDI D2XX driver is not installed on this PC.")
    box.setInformativeText(
        "SiT Register RW can install the bundled WHQL-certified "
        "FTDI CDM 2.12.36.4 bus driver now.\n\n"
        "Windows will show ONE administrator (UAC) prompt. "
        "No internet connection or reboot is needed.\n\n"
        "Install it now?")
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.setDefaultButton(QMessageBox.Yes)
    if box.exec_() != QMessageBox.Yes:
        return ("Driver: installation skipped. The adapter will not work until "
                "the FTDI CDM driver is installed - run install_driver.bat "
                "as administrator.")

    try:
        ok, msg = driver_setup.install_driver()
    except Exception as e:
        ok, msg = False, str(e)

    if ok:
        QMessageBox.information(
            None, "FTDI Driver Setup",
            "FTDI D2XX driver installed successfully.\n\n"
            "UNPLUG the adapter, wait 10 seconds, plug it into a DIFFERENT "
            "USB port, then click Scan Addr.")
        return "Driver: FTDI CDM 2.12.36.4 installed automatically (%s)." % msg

    QMessageBox.warning(
        None, "FTDI Driver Setup",
        "Automatic installation did not complete:\n%s\n\n"
        "Right-click install_driver.bat > Run as administrator, then "
        "unplug / replug the adapter." % msg)
    return "Driver: auto-install failed - %s" % msg


def main():
    app = QApplication(sys.argv)
    # 蓝色基调：Fusion 风格 + 全局 QSS 主题
    app.setStyle("Fusion")
    app.setStyleSheet(APP_QSS)

    # 第一次双击 exe：装好驱动（只弹一次 UAC），之后每次启动都直接跳过
    driver_note = _ensure_driver_ui()

    win = MainWindow()
    win.show()
    if driver_note:
        for box in (win.pages_norm["log_write"], win.pages_norm["log_read"]):
            win._log(box, driver_note)
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
