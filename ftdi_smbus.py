# -*- coding: utf-8 -*-
"""
FTDI MPSSE 总线驱动（纯 ctypes 实现，不依赖 PyUSB/libusb）

支持三种总线，底层时序对齐原版 D2000.exe 反编译还原的实现：

  SMBus —— SiT register RW 的 Index Block Write/Read 协议
  I2C   —— 标准 I2C 寄存器读写（写：reg+data；读：写 reg 后重发起读）
  SPI   —— 模式 0（CPOL=0/CPHA=0），8 位寄存器地址，bit7=1 表示读

I2C/SMBus 引脚（ADBUS）：bit0 = SCL，bit1 = SDA
SPI 引脚（ADBUS）：bit0 = SCK，bit1 = DO(MOSI)，bit2 = DI(MISO)，bit3 = CS

  初始化：0x8A(禁用/5) 0x97(禁自适应) 0x8C(启用 3-phase) 0x85(禁 loopback)
          SPI 额外发 0x8D 关闭 3-phase（SPI 必须用单相位时钟）
  每个字节：0x11 时钟输出 → 0x80 00 01 (SCL 低/SDA 释放) → 0x22 读 ACK 位
            → 0x87 立即回传 → 读回 1 字节，bit0 == 0 即 ACK
  每个读字节：0x20 时钟输入 → 0x80 00 03 → 0x13 输出 ACK/NAK 位
            （ACK 数据 0x00，NAK 数据 0xFF —— 1 位输出只有 bit7 有效！）
  收尾：0x80 02 03 (SCL 低/SDA 高)

SMBus 寄存器协议（SiT register RW Index Block）：
  写：START, addr+W, 寄存器N, 字节计数X, 数据..., STOP
      （X 会被芯片存进 8 号寄存器 = 索引 7，作为后续块读的长度）
  读：START, addr+W, 寄存器N, [空闲] START, addr+R,
      芯片回送计数 X, [主机 ACK], X 个数据字节 [主机 ACK×N-1, 末字节 NAK], STOP
"""

import ctypes
import os
import sys
import time
from ctypes import (byref, c_char_p, c_int, c_ubyte, c_uint16, c_uint32, c_ulong,
                    c_void_p, create_string_buffer)

# ---------------------------------------------------------------------------
# D2XX / MPSSE 常量
# ---------------------------------------------------------------------------
FT_OK = 0
FT_PURGE_RX = 1
FT_PURGE_TX = 2

BITMODE_RESET = 0x00
BITMODE_MPSSE = 0x02

MSE_SET_BITS_LOW = 0x80         # 设置 ADBUS 低 8 位: <value> <direction>
MSE_SET_CLK_DIVISOR = 0x86
MSE_DISABLE_DIV5 = 0x8A         # 关闭 /5 分频（基准 60MHz）
MSE_ENABLE_3PHASE = 0x8C        # 3-phase 数据时钟（I2C 标准时序）
MSE_DISABLE_3PHASE = 0x8D
MSE_DISABLE_ADAPTIVE = 0x97
MSE_DISABLE_LOOPBACK = 0x85
MSE_CLOCK_BYTES_OUT_NEG = 0x11  # 负沿输出字节 MSB first
MSE_CLOCK_BYTES_IN_POS = 0x20   # 正沿输入字节 MSB first
MSE_CLOCK_BITS_OUT_NEG = 0x13   # 负沿输出位（1 位时仅 bit7 有效）
MSE_CLOCK_BITS_IN_POS = 0x22    # 正沿输入位
MSE_SEND_IMMEDIATE = 0x87

# 引脚电平/方向组合 (value, direction)，direction 中 1 = 输出
P_IDLE = (0x03, 0x03)          # SCL 高, SDA 高（总线空闲）
P_START_SDA_LOW = (0x01, 0x03)  # SCL 高, SDA 低 → START
P_CLK_LOW = (0x00, 0x03)       # SCL 低, SDA 低
P_ACK_RELEASE = (0x00, 0x01)   # SCL 低输出, SDA 输入（释放给从机）
P_SDA_HIGH = (0x02, 0x03)      # SCL 低, SDA 高输出
P_BUS_RELEASE = (0x03, 0x00)   # 两根线都变输入（总线释放）

# ---- SPI 引脚定义（对齐原版 ftd_spi）----
SPI_DIR_IO = 0x0B          # SCK/DO/CS 输出，DI 输入（四线制）
SPI_DIR_3WIRE_RD = 0x09    # SCK/CS 输出，DO 变输入（三线制共用 SDIO 读取）
SPI_IDLE = (0x08, SPI_DIR_IO)     # CS 高、SCK 低 = 空闲
SPI_SELECT = (0x00, SPI_DIR_IO)   # CS 低、SCK 低 = 选中
SPI_SELECT_3W = (0x00, SPI_DIR_3WIRE_RD)

# 总线类型
MODE_SMBUS = "SMBus"
MODE_I2C = "I2C"
MODE_SPI = "SPI"
DEFAULT_SPEED_KHZ = {MODE_SMBUS: 100, MODE_I2C: 100, MODE_SPI: 1000}

_ACK_OK_TIMEOUT = 1.0          # 单字节应答等待（秒）

# D2XX FT_STATUS（FT_Open / FT_CreateDeviceInfoList 等的返回值）
FT_STATUS_TEXT = {
    0: "FT_OK", 1: "FT_INVALID_HANDLE", 2: "FT_DEVICE_NOT_FOUND",
    3: "FT_DEVICE_NOT_OPENED", 4: "FT_IO_ERROR",
    5: "FT_INSUFFICIENT_RESOURCES", 6: "FT_INVALID_PARAMETER",
    7: "FT_INVALID_BAUD_RATE", 8: "FT_DEVICE_NOT_OPENED_FOR_ERASE",
    9: "FT_DEVICE_NOT_OPENED_FOR_WRITE", 10: "FT_FAILED_TO_WRITE_DEVICE",
    11: "FT_EEPROM_READ_FAILED", 12: "FT_EEPROM_WRITE_FAILED",
    13: "FT_EEPROM_ERASE_FAILED", 14: "FT_EEPROM_NOT_PRESENT",
    15: "FT_EEPROM_NOT_PROGRAMMED", 16: "FT_INVALID_ARGS",
    17: "FT_NOT_SUPPORTED", 18: "FT_OTHER_ERROR",
    19: "FT_DEVICE_LIST_NOT_READY",
}


def ft_status_text(st):
    """把 FT_Open 返回的数字状态码翻译成可读名称，便于现场排障。"""
    try:
        n = int(st)
    except (TypeError, ValueError):
        return "FT_UNKNOWN_STATUS"
    return FT_STATUS_TEXT.get(n, "FT_UNKNOWN_STATUS_%d" % n)


# status=3 (FT_DEVICE_NOT_OPENED / FT_DEVICE_NOT_FOUND) 的典型成因是
# VCP(COM 口)驱动独占了该 USB 接口，或另一个程序已打开适配器 —— 与芯片接线无关。
D2XX_OPEN_HINT = (
    "PC-side FTDI driver / port-ownership problem, NOT a chip, wiring or "
    "pull-up issue. If the CDM driver is already installed, work through "
    "these in order: "
    "1) fully close this app (check Task Manager for a leftover "
    "SiT_register_RW.exe) and any serial terminal / vendor tool holding the "
    "adapter or its COM port; "
    "2) Device Manager > USB Serial Converter > Properties > Advanced > "
    "uncheck 'Load VCP' (the VCP/COM driver claims the port and blocks D2XX); "
    "3) UNPLUG the adapter, wait 10 s, plug it back into a different USB port "
    "(a driver installed while the device was still plugged in does not take "
    "effect until Windows re-enumerates it); "
    "4) remove a stale device node with pnputil /remove-device \"<old instance>\" "
    "then pnputil /scan-devices; "
    "5) only if ftdibus.sys is missing, install the FTDI CDM D2XX driver "
    "(2.12.36.4 or later) BEFORE plugging the adapter in."
)

# FT4222 / FT4222H 的 USB PID（D2XX only，本身没有 COM 口）。
# 描述字符串可能被通用/VCP 驱动改写成 "USB Serial Converter A"，用 PID 兜底识别。
FT4222_PIDS = (0x601B, 0x601C)


class FtdiError(Exception):
    pass


# 寄存器地址字节宽度：1 = 单字节(0-255)，2 = 双字节(0-65535，高字节在前)
REG_ADDR_1BYTE = 1
REG_ADDR_2BYTE = 2


def reg_addr_max(width):
    """返回该字节宽度下允许的最大寄存器地址。"""
    return 0xFFFF if int(width) == REG_ADDR_2BYTE else 0xFF


def _reg_to_bytes(reg, width=REG_ADDR_1BYTE):
    """把寄存器地址拆成要发送的字节序列，并做范围校验。

    单字节：[reg]；双字节（大端）：[reg>>8, reg]。
    所有 I2C/SMBus 事务统一走这里，保证 1 字节模式下字节流与旧版完全一致。
    """
    mx = reg_addr_max(width)
    if not (0 <= reg <= mx):
        raise FtdiError("Register address out of range: 0x%X (max 0x%X)" % (reg, mx))
    if int(width) == REG_ADDR_2BYTE:
        return bytes([(reg >> 8) & 0xFF, reg & 0xFF])
    return bytes([reg & 0xFF])


def plan_i2c_read(start, n, width=REG_ADDR_1BYTE, page=0x100):
    """把一次 I2C 顺序长读规划成若干段，避开芯片地址指针在 0x100 处的回卷。

    SiT 的 EEPROM/寄存器顺序读只在偏移的低 8 位上自增：一次读超过 256 字节，
    内部指针就回到 0x00，后面读到的全是开头 256 字节的重复内容，而不是
    0x100 之后的数据。做法是每跨过一个 256 字节页就结束当前事务、重新下发
    一次绝对偏移地址（START + 寄存器地址 + 重复 START + 读），再把各段拼接。

    返回 [(seg_start, seg_len), ...]：
      - 1 字节地址模式：地址空间只有 0x00-0xFF，无法寻址 0x100 之后，
        返回单段（保持旧行为；上层提示勾选 2-byte register address）。
      - 2 字节地址模式：按 0x100 边界切段，段起始用绝对偏移（大端两字节）。
    """
    start, n, page = int(start), int(n), int(page)
    if start < 0 or n < 1 or page < 1:
        raise FtdiError("Invalid I2C read plan: start=%d, count=%d, page=%d"
                        % (start, n, page))
    if int(width) != REG_ADDR_2BYTE:
        return [(start, n)]
    segs = []
    done = 0
    while done < n:
        cur = start + done
        if cur > 0xFFFF:
            raise FtdiError(
                "I2C sequential read exceeds the 2-byte address space: "
                "offset 0x%X > 0xFFFF (start=0x%X, count=%d). "
                "Lower the start offset or the read count." % (cur, start, n))
        seg_len = min(page - (cur & (page - 1)), n - done)
        segs.append((cur, seg_len))
        done += seg_len
    return segs


# ---------------------------------------------------------------------------
# DLL 搜索与绑定
# ---------------------------------------------------------------------------
_BUNDLED_DLL_DIRS = [
    r"C:\Users\nw3idt\Desktop\SMbus operation\_internal",
]


def _dll_search_candidates():
    paths = []
    if getattr(sys, "frozen", False):
        paths.append(os.path.join(os.path.dirname(sys.executable), "ftd2xx.dll"))
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            paths.append(os.path.join(meipass, "ftd2xx.dll"))
    else:
        paths.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ftd2xx.dll"))
    for d in _BUNDLED_DLL_DIRS:
        paths.append(os.path.join(d, "ftd2xx.dll"))
    paths.append("ftd2xx.dll")
    return [p for p in paths if p == "ftd2xx.dll" or os.path.isfile(p)]


def load_d2xx_dll():
    """加载 ftd2xx.dll，返回 (dll 对象, 来源路径)。失败抛 FtdiError。"""
    last_err = None
    for cand in _dll_search_candidates():
        try:
            dll = ctypes.WinDLL(cand)
            _bind_functions(dll)
            return dll, cand
        except OSError as e:
            last_err = e
            continue
    raise FtdiError(
        "No usable ftd2xx.dll found (%s).\n"
        "Place FTDI's ftd2xx.dll next to this program, or install the FTDI D2XX driver." % last_err
    )


def _bind_functions(dll):
    """显式绑定 D2XX 函数签名，避免 64 位下指针被截断。"""
    dll.FT_CreateDeviceInfoList.argtypes = [ctypes.POINTER(c_ulong)]
    dll.FT_CreateDeviceInfoList.restype = c_ulong

    dll.FT_GetDeviceInfoList.argtypes = [c_char_p, ctypes.POINTER(c_ulong)]
    dll.FT_GetDeviceInfoList.restype = c_ulong

    dll.FT_Open.argtypes = [c_int, ctypes.POINTER(c_void_p)]
    dll.FT_Open.restype = c_ulong

    dll.FT_Close.argtypes = [c_void_p]
    dll.FT_Close.restype = c_ulong

    dll.FT_Read.argtypes = [c_void_p, c_char_p, c_ulong, ctypes.POINTER(c_ulong)]
    dll.FT_Read.restype = c_ulong

    dll.FT_Write.argtypes = [c_void_p, c_char_p, c_ulong, ctypes.POINTER(c_ulong)]
    dll.FT_Write.restype = c_ulong

    dll.FT_GetQueueStatus.argtypes = [c_void_p, ctypes.POINTER(c_ulong)]
    dll.FT_GetQueueStatus.restype = c_ulong

    dll.FT_SetBitMode.argtypes = [c_void_p, c_ubyte, c_ubyte]
    dll.FT_SetBitMode.restype = c_ulong

    dll.FT_SetLatencyTimer.argtypes = [c_void_p, c_ubyte]
    dll.FT_SetLatencyTimer.restype = c_ulong

    dll.FT_SetUSBParameters.argtypes = [c_void_p, c_ulong, c_ulong]
    dll.FT_SetUSBParameters.restype = c_ulong

    dll.FT_Purge.argtypes = [c_void_p, c_ulong]
    dll.FT_Purge.restype = c_ulong

    dll.FT_ResetDevice.argtypes = [c_void_p]
    dll.FT_ResetDevice.restype = c_ulong


# FT_DEVICE_LIST_INFO_NODE（64 位）: Flags/Type/ID/LocId(16B) | Serial[16] | Desc[64] | HANDLE
_NODE_SIZE = 104
_OFF_SERIAL = 16
_OFF_DESC = 32


def list_ftdi_devices(dll):
    """枚举 FTDI 设备，返回 [(index, serial, description), ...]"""
    num = c_ulong(0)
    st = dll.FT_CreateDeviceInfoList(byref(num))
    if st != FT_OK:
        raise FtdiError("FT_CreateDeviceInfoList failed, status=%d" % st)
    devices = []
    if num.value == 0:
        return devices
    buf = create_string_buffer(num.value * _NODE_SIZE)
    st = dll.FT_GetDeviceInfoList(buf, byref(num))
    if st != FT_OK:
        raise FtdiError("FT_GetDeviceInfoList failed, status=%d" % st)
    for i in range(num.value):
        base = i * _NODE_SIZE
        serial = buf.raw[base + _OFF_SERIAL: base + _OFF_SERIAL + 16].split(b"\x00")[0]
        desc = buf.raw[base + _OFF_DESC: base + _OFF_DESC + 64].split(b"\x00")[0]
        devices.append((i, serial.decode("ascii", "replace"), desc.decode("ascii", "replace")))
    return devices


def list_ftdi_devices_detail(dll):
    """枚举 FTDI 设备，返回 (index, serial, desc, flags, type, dev_id, loc_id)。

    FT_DEVICE_LIST_INFO_NODE（64 位）:
        DWORD Flags, Type, ID, LocId; char Serial[16]; char Description[64]; FT_HANDLE
    dev_id = VID<<16 | PID。Flags bit0 = 已被打开。
    即使描述字符串被通用/VCP 驱动改写，仍可凭 PID 认出 FT4222H。
    """
    import struct
    num = c_ulong(0)
    st = dll.FT_CreateDeviceInfoList(byref(num))
    if st != FT_OK:
        raise FtdiError("FT_CreateDeviceInfoList failed, status=%d (%s)"
                        % (st, ft_status_text(st)))
    out = []
    if num.value == 0:
        return out
    buf = create_string_buffer(num.value * _NODE_SIZE)
    st = dll.FT_GetDeviceInfoList(buf, byref(num))
    if st != FT_OK:
        raise FtdiError("FT_GetDeviceInfoList failed, status=%d (%s)"
                        % (st, ft_status_text(st)))
    for i in range(num.value):
        b = buf.raw[i * _NODE_SIZE:(i + 1) * _NODE_SIZE]
        flags, typ, dev_id, loc_id = struct.unpack("<IIII", b[:16])
        serial = b[_OFF_SERIAL:_OFF_SERIAL + 16].split(b"\x00")[0].decode("ascii", "replace")
        desc = b[_OFF_DESC:_OFF_DESC + 64].split(b"\x00")[0].decode("ascii", "replace")
        out.append((i, serial, desc, flags, typ, dev_id, loc_id))
    return out


def is_ft4222_device(desc, dev_id=None):
    """FT4222/FT4222H 识别：描述字符串或 USB PID 任一命中即可。"""
    if "FT4222" in (desc or "").upper():
        return True
    if dev_id and (dev_id & 0xFFFF) in FT4222_PIDS:
        return True
    return False


def d2xx_preflight():
    """PC 侧自检：加载 D2XX 并列出可见设备，返回 (devices, diagnostic_lines)。

    diagnostic_lines 可直接写进日志，用来把「PC 驱动/占用问题」和
    「总线上芯片无应答」区分开，避免误导用户去查上拉电阻。
    """
    lines = []
    try:
        dll, src = load_d2xx_dll()
    except FtdiError as e:
        return [], ["D2XX: %s" % e, "D2XX: %s" % D2XX_OPEN_HINT]
    lines.append("D2XX: ftd2xx.dll loaded from %s" % src)
    try:
        devs = list_ftdi_devices_detail(dll)
    except FtdiError as e:
        return [], lines + ["D2XX: %s" % e, "D2XX: %s" % D2XX_OPEN_HINT]
    lines.append("D2XX: %d FTDI interface(s) visible" % len(devs))
    for i, ser, desc, flags, typ, dev_id, loc_id in devs:
        lines.append(
            "D2XX: [%d] %s | S/N %s | VID:PID %04X:%04X | Flags 0x%X%s | Type %d"
            % (i, desc or "-", ser or "-", (dev_id >> 16) & 0xFFFF,
               dev_id & 0xFFFF, flags,
               " (ALREADY OPEN)" if flags & 0x1 else "", typ))

    # 现场最常见两种「驱动已装但仍打不开」的状态，直接点名，别让用户
    # 又回到「装驱动 / 查上拉」的死循环里。
    n_open = sum(1 for d in devs if d[3] & 0x1)
    blank_id = bool(devs) and all((d[5] & 0xFFFF) == 0 for d in devs)
    if n_open:
        lines.append(
            "D2XX: %d interface(s) flagged ALREADY OPEN -> something is holding "
            "the adapter (a second instance of this app, a serial terminal, a "
            "vendor tool, or the VCP/COM driver). Close it, then unplug / replug."
            % n_open)
    if blank_id:
        lines.append(
            "D2XX: VID:PID reads 0000:0000 (device info not populated) -> the "
            "driver was installed while the adapter was still plugged in, or "
            "this is a stale node. Unplug, wait 10 s, replug into a DIFFERENT "
            "USB port, then re-run Scan Addr.")

    if not devs:
        lines.append("D2XX: no device visible -> install the FTDI CDM D2XX driver "
                     "(2.12.36.4), check the USB cable / port and Device Manager.")
    elif blank_id:
        lines.append("D2XX: device type UNKNOWN (no VID/PID) -> backend "
                     "auto-detection is unreliable; unplug / replug first.")
    elif not any(is_ft4222_device(d, did) for _i, _s, d, _f, _t, did, _l in devs):
        lines.append("D2XX: no FT4222/FT4222H interface seen -> MPSSE backend "
                     "(FT2232H / FT232H) will be used.")
    return devs, lines


# ---------------------------------------------------------------------------
# 主驱动类
# ---------------------------------------------------------------------------
class FtdiSmbus:
    """基于 FTDI MPSSE 的 I2C 主机（FT232H / FT2232H 等），时序对齐原版程序。"""

    def __init__(self, device_index=None, probe_addr=None):
        """probe_addr: 若给定，连接时会在每个通道上探测该 7 位地址，
        自动选择有设备应答的通道；全部无应答时退回首个 MPSSE 正常的通道。"""
        self.dll, self.dll_src = load_d2xx_dll()
        self.handle = None
        self.device_desc = ""
        self.probe_ok = None
        self.count_mismatch = None
        self.block_len_set = None
        self.last_errors = []
        # 寄存器地址字节宽度（open_bus 会按 UI 选项覆盖）
        self.reg_addr_bytes = REG_ADDR_1BYTE

        devices = list_ftdi_devices(self.dll)
        if not devices:
            raise FtdiError("No FTDI USB device visible to D2XX. " + D2XX_OPEN_HINT)

        if device_index is not None:
            if not (0 <= device_index < len(devices)):
                raise FtdiError("Device index %d out of range (%d devices)" % (device_index, len(devices)))
            order = [device_index]
        else:
            order = list(range(len(devices)))

        errors = []
        fallback = None
        rounds = (1, 2) if probe_addr is not None else (1,)
        for rnd in rounds:
            if rnd == 2:
                errors.append("--- retry round 2 ---")
                time.sleep(0.2)
            for di in order:
                idx, serial, desc = devices[di]
                try:
                    self._open_index(di)
                    self.device_desc = "%s (S/N %s)" % (desc, serial)
                    self._init_mpsse()
                    self._set_clock(100)
                    if probe_addr is None:
                        return
                    ok = False
                    for _ in range(2):
                        try:
                            if self.probe(probe_addr):
                                ok = True
                                break
                        except FtdiError:
                            pass
                        time.sleep(0.05)
                    if ok:
                        self.probe_ok = True
                        errors.append("[Ifc %d] %s: address 0x%02X acked, using this channel"
                                      % (di, desc, probe_addr))
                        self.last_errors = errors
                        return
                    self.probe_ok = False
                    if fallback is None:
                        fallback = (di, serial, desc)
                    errors.append("[Ifc %d] %s: MPSSE ok, but address 0x%02X not acked"
                                  % (di, desc, probe_addr))
                    self._close_handle()
                    time.sleep(0.05)
                except FtdiError as e:
                    errors.append("[Ifc %d] %s: %s" % (di, desc, e))
                    self._close_handle()
                    time.sleep(0.05)
            if probe_addr is None:
                break

        self.last_errors = errors
        if fallback is not None:
            di, serial, desc = fallback
            self._open_index(di)
            self.device_desc = "%s (S/N %s)" % (desc, serial)
            self._init_mpsse()
            self._set_clock(100)
            return
        raise FtdiError("All FTDI interfaces failed to initialize:\n" + "\n".join(errors))

    # ---- 设备开关 ----
    def _open_index(self, index):
        h = c_void_p()
        st = self.dll.FT_Open(c_int(index), byref(h))
        if st != FT_OK or not h:
            raise FtdiError("FT_Open failed, status=%d (%s). %s"
                            % (st, ft_status_text(st), D2XX_OPEN_HINT))
        self.handle = h

    def _close_handle(self):
        if self.handle:
            try:
                self.dll.FT_Close(self.handle)
            except Exception:
                pass
            self.handle = None

    # ---- 初始化（对齐原版 mpsse_port_setup）----
    def _init_mpsse(self):
        h = self.handle
        self.dll.FT_ResetDevice(h)
        time.sleep(0.02)
        self.dll.FT_SetUSBParameters(h, 65536, 65535)
        self.dll.FT_SetLatencyTimer(h, 16)
        for _ in range(2):
            self.dll.FT_Purge(h, FT_PURGE_RX | FT_PURGE_TX)
            self.dll.FT_SetBitMode(h, 0x00, BITMODE_RESET)
        time.sleep(0.02)
        self.dll.FT_SetBitMode(h, 0x00, BITMODE_MPSSE)
        time.sleep(0.05)
        self.dll.FT_Purge(h, FT_PURGE_RX | FT_PURGE_TX)

        # 与原版完全一致：禁用 /5、禁用自适应、启用 3-phase、禁用 loopback、总线空闲
        self._write_raw(bytes([MSE_DISABLE_DIV5, MSE_DISABLE_ADAPTIVE,
                               MSE_ENABLE_3PHASE, MSE_DISABLE_LOOPBACK,
                               MSE_SET_BITS_LOW, P_IDLE[0], P_IDLE[1]]))
        time.sleep(0.01)
        self.dll.FT_Purge(h, FT_PURGE_RX | FT_PURGE_TX)

        # MPSSE 同步检查：发 0xAA 应答 0xFA 0xAA（带重试，克隆芯片常见问题）
        last_err = "no response"
        for _attempt in range(5):
            self.dll.FT_Purge(h, FT_PURGE_RX | FT_PURGE_TX)
            try:
                self._write_raw(bytes([0xAA, MSE_SEND_IMMEDIATE]))
                resp = self._read_raw(2, 1.0)
            except FtdiError as e:
                last_err = str(e)
                continue
            if resp == b"\xFA\xAA":
                self._write_raw(bytes([MSE_SET_BITS_LOW, P_IDLE[0], P_IDLE[1]]))
                return
            last_err = "bad response: %s" % resp.hex(" ")
        self._close_handle()
        raise FtdiError("MPSSE sync failed (%s) after 5 retries. "
                        "Device may not support MPSSE, or is a low-compatibility clone." % last_err)

    def _set_clock(self, khz):
        khz = max(10, min(int(khz), 6000))
        divisor = max(0, int(round(60000000.0 / (2.0 * khz * 1000.0)) - 1))
        self._write_raw(bytes([MSE_SET_CLK_DIVISOR, divisor & 0xFF,
                               (divisor >> 8) & 0xFF, MSE_DISABLE_LOOPBACK]))

    # ---- 原始读写 ----
    def _write_raw(self, data):
        written = c_ulong(0)
        st = self.dll.FT_Write(self.handle, bytes(data), c_ulong(len(data)), byref(written))
        if st != FT_OK:
            raise FtdiError("FT_Write failed, status=%d" % st)
        if written.value != len(data):
            raise FtdiError("FT_Write incomplete (%d/%d)" % (written.value, len(data)))

    def _read_raw(self, want, timeout=2.0):
        buf = bytearray()
        chunk = create_string_buffer(65536)
        got = c_ulong(0)
        t0 = time.time()
        while len(buf) < want:
            queue = c_ulong(0)
            self.dll.FT_GetQueueStatus(self.handle, byref(queue))
            if queue.value > 0:
                self.dll.FT_Read(self.handle, chunk, c_ulong(min(queue.value, 65536)), byref(got))
                if got.value:
                    buf.extend(chunk.raw[: got.value])
            elif (time.time() - t0) > timeout:
                raise FtdiError("MPSSE response timeout (expected %d bytes, got %d)" % (want, len(buf)))
            else:
                time.sleep(0.001)
        return bytes(buf)

    def _wait_response(self, timeout=_ACK_OK_TIMEOUT):
        """等待 MPSSE 回传数据（至少 1 字节），返回收到的全部字节。"""
        chunk = create_string_buffer(65536)
        got = c_ulong(0)
        t0 = time.time()
        while True:
            queue = c_ulong(0)
            self.dll.FT_GetQueueStatus(self.handle, byref(queue))
            if queue.value > 0:
                self.dll.FT_Read(self.handle, chunk, c_ulong(min(queue.value, 65536)), byref(got))
                if got.value:
                    return chunk.raw[: got.value]
            if (time.time() - t0) > timeout:
                return b""
            time.sleep(0.001)

    # ---- I2C 原语（与原版 ftd_i2c 完全一致）----
    @staticmethod
    def _pin(state):
        return bytes([MSE_SET_BITS_LOW, state[0], state[1]])

    def _i2c_idle(self):
        self._write_raw(self._pin(P_IDLE))

    def _i2c_start(self):
        buf = bytearray()
        for _ in range(3):
            buf += self._pin(P_START_SDA_LOW)   # SCL 高, SDA 低
        for _ in range(3):
            buf += self._pin(P_CLK_LOW)         # SCL 低, SDA 低
        self._write_raw(bytes(buf))

    def _i2c_stop(self):
        buf = bytearray()
        for _ in range(3):
            buf += self._pin(P_CLK_LOW)
        for _ in range(3):
            buf += self._pin(P_START_SDA_LOW)   # SCL 高, SDA 低
        for _ in range(3):
            buf += self._pin(P_IDLE)            # SDA 上升沿 → STOP
        for _ in range(3):
            buf += self._pin(P_BUS_RELEASE)
        self._write_raw(bytes(buf))

    def _send_byte(self, value):
        """时钟输出 1 字节并读取从机 ACK 位。返回 True = ACK。"""
        buf = bytearray()
        buf += bytes([MSE_CLOCK_BYTES_OUT_NEG, 0x00, 0x00, value & 0xFF])
        buf += self._pin(P_ACK_RELEASE)                 # SCL 低, SDA 释放
        buf += bytes([MSE_CLOCK_BITS_IN_POS, 0x00])     # 第 9 个时钟：采样 ACK
        buf += bytes([MSE_SEND_IMMEDIATE])
        self._write_raw(bytes(buf))
        resp = self._wait_response()
        ack = bool(resp) and (resp[0] & 0x01) == 0
        self._write_raw(self._pin(P_SDA_HIGH))          # 恢复 SCL 低 / SDA 高
        return ack

    def _read_byte(self, nak):
        """时钟输入 1 字节，并回送 ACK（nak=False）或 NAK（nak=True）。"""
        self._write_raw(self._pin(P_ACK_RELEASE))
        buf = bytearray()
        buf += bytes([MSE_CLOCK_BYTES_IN_POS, 0x00, 0x00])       # 读 8 位
        buf += self._pin(P_CLK_LOW)
        # 1 位输出只有 bit7 有效：NAK 必须用 0xFF，ACK 用 0x00
        buf += bytes([MSE_CLOCK_BITS_OUT_NEG, 0x00, 0xFF if nak else 0x00])
        buf += self._pin(P_ACK_RELEASE)
        buf += bytes([MSE_SEND_IMMEDIATE])
        self._write_raw(bytes(buf))
        resp = self._wait_response()
        if not resp:
            raise FtdiError("Data read timeout (slave not clocking)")
        return resp[0]

    # ---- 事务级 API ----
    def _reg_bytes(self, reg):
        """按当前字节宽度把寄存器地址拆成发送字节（兼容无属性的假对象）。"""
        return _reg_to_bytes(reg, getattr(self, "reg_addr_bytes", REG_ADDR_1BYTE))

    def connect(self, speed_khz=100):
        """设置 SMBus 速率（kHz）。"""
        self._set_clock(speed_khz)

    def probe(self, addr7):
        """探测地址是否有设备应答：START, addr+W, ACK?, STOP。"""
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Address out of range: 0x%02X" % addr7)
        self._i2c_idle()
        self._i2c_start()
        ok = self._send_byte((addr7 << 1) & 0xFE)
        self._i2c_stop()
        self._i2c_idle()
        return ok

    def write_regs(self, addr7, reg, data):
        """SiT register RW Index Block Write。

        START, addr+W, 寄存器N, 字节计数X(=len(data)), 数据..., STOP
        注意：X 会被芯片存进索引 7（8 号寄存器），决定后续块读长度。
        """
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        rb = self._reg_bytes(reg)          # 寄存器地址（1 或 2 字节，同时做范围校验）
        data = bytes(data)
        if not data:
            raise FtdiError("Write data is empty")
        if len(data) > 255:
            raise FtdiError("Cannot write more than 255 bytes at once (single-byte count)")
        for b in data:
            if not (0 <= b <= 0xFF):
                raise FtdiError("Register value out of range: 0x%X" % b)

        self._i2c_idle()
        self._i2c_start()
        seq = [(addr7 << 1) & 0xFE] + list(rb) + [len(data) & 0xFF]
        names = ["chip address"] + ["register address"] * len(rb) + ["byte count"]
        for i, val in enumerate(seq):
            if not self._send_byte(val):
                self._i2c_idle()
                raise FtdiError("Device NACK (%s not acked). Chip address 0x%02X may be wrong, or chip not powered."
                                % (names[i], addr7))
        for i, b in enumerate(data):
            if not self._send_byte(b):
                self._i2c_idle()
                raise FtdiError("Device NACK (data byte %d not acked)" % i)
        self._i2c_stop()
        self._i2c_idle()

    def set_block_len(self, addr7, n):
        """把块读长度 n 写入索引 7（8 号寄存器）——与原版界面读之前的做法一致。"""
        self.write_regs(addr7, 7, bytes([n & 0xFF]))

    def read_regs(self, addr7, reg, n=None):
        """SiT register RW Index Block Read，返回 (count, data)。

        n: 期望读取的寄存器数量。芯片的块长度由索引 7 决定：
           先按当前长度直读；若与 n 不符，才把块长度写成 n 再读一次
           （避免每次读都改动芯片寄存器，减少副作用）。
        """
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        self._reg_bytes(reg)               # 提前校验寄存器地址范围

        count, data = self._block_read(addr7, reg, retries=2)
        self.block_len_set = None
        if n is not None and n != count:
            self.set_block_len(addr7, n)
            self.block_len_set = n
            count, data = self._block_read(addr7, reg, retries=2)
        self.count_mismatch = (n, count) if (n is not None and n != count) else None
        return count, data

    def _block_read(self, addr7, reg, retries=0):
        """执行一次完整的块读事务，失败可重试。返回 (count, data)。"""
        last = None
        for attempt in range(retries + 1):
            try:
                return self._block_read_once(addr7, reg)
            except FtdiError as e:
                last = e
                time.sleep(0.02)
        raise last

    def _block_read_once(self, addr7, reg):
        addr_w = (addr7 << 1) & 0xFE
        addr_r = (addr7 << 1) | 1
        rb = self._reg_bytes(reg)          # 1 或 2 字节寄存器地址

        self._i2c_idle()
        self._i2c_start()
        if not self._send_byte(addr_w):
            self._i2c_idle()
            raise FtdiError("Device NACK (chip address 0x%02X not acked). Address may be wrong, or chip not powered." % addr7)
        reg_ok = True
        for b in rb:
            if not self._send_byte(b):
                reg_ok = False
                break
        # 原版做法：写完寄存器地址后回到空闲，再重新发起 START
        self._i2c_idle()
        self._i2c_start()
        if not reg_ok:
            self._i2c_idle()
            raise FtdiError("Device NACK (register address 0x%X not acked)" % reg)
        if not self._send_byte(addr_r):
            self._i2c_idle()
            raise FtdiError("Device NACK (read address not acked), address 0x%02X" % addr7)

        count = self._read_byte(nak=False)     # 芯片回送块长度，主机 ACK
        if not (1 <= count <= 255):
            self._i2c_stop()
            self._i2c_idle()
            raise FtdiError("Invalid byte count from chip: 0x%02X (%d)" % (count, count))

        data = bytearray()
        for i in range(count):
            data.append(self._read_byte(nak=(i == count - 1)))
        self._i2c_stop()
        self._i2c_idle()
        return count, bytes(data)

    # ---- Debug 模式：原始读写（不经 SiT register RW 块协议，无字节计数/块长度） ----
    def debug_write_regs(self, addr7, reg, data):
        """SiT 芯片的写必须带字节计数（第二字节 = 后续数据字节数）。

        如果按"裸写"（addr, reg, data...）发送，芯片会把第一个数据字节当成字节计数，
        等不满 N 个字节就收到 STOP，于是整笔事务被丢弃——总线全部 ACK、程序显示成功，
        但寄存器并没有真正写入。因此 Debug 写在本芯片上同样走带计数的块写。
        """
        return self.write_regs(addr7, reg, data)

    def debug_read_regs(self, addr7, reg, n=None):
        """Debug 读走与 Normal 相同的块读协议（addr, reg, restart, addr+R, count, data...）。

        SiT 芯片在 SMBus 上的读事务总是先回送 1 字节块长度计数，再回送数据。
        如果按"裸读"直接读 n 个字节，第 1 个"数据"其实是计数字节，
        导致显示的第一个值错、后面全部错位。与 debug_write_regs 的修复同理。
        """
        return self.read_regs(addr7, reg, n)

    def debug_read_raw(self, addr7, reg, n=None):
        """原始顺序读：START, addr+W, 寄存器N, [空闲] START, addr+R, 读 n 字节, STOP。

        不经过 SiT 块协议（无计数字节、不设置块长度），用于 EEPROM 顺序长读。
        返回 (n, data)，接口与其他模式保持一致。
        """
        n = 1 if n is None else int(n)
        if not (1 <= n <= 4096):
            raise FtdiError("Read count must be 1-4096, got %d" % n)
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        rb = self._reg_bytes(reg)

        self._i2c_idle()
        self._i2c_start()
        if not self._send_byte((addr7 << 1) & 0xFE):
            self._i2c_idle()
            raise FtdiError("Device NACK (chip address 0x%02X not acked). Address may be wrong, or chip not powered."
                            % addr7)
        reg_ok = True
        for b in rb:
            if not self._send_byte(b):
                reg_ok = False
                break
        self._i2c_idle()
        self._i2c_start()
        if not reg_ok:
            self._i2c_idle()
            raise FtdiError("Device NACK (register address 0x%X not acked)" % reg)
        if not self._send_byte(((addr7 << 1) | 1) & 0xFF):
            self._i2c_idle()
            raise FtdiError("Device NACK (read address not acked), address 0x%02X" % addr7)

        data = bytearray()
        for i in range(n):
            data.append(self._read_byte(nak=(i == n - 1)))
        self._i2c_stop()
        self._i2c_idle()
        self.block_len_set = None
        self.count_mismatch = None
        return n, bytes(data)

    def debug_read_long(self, addr7, reg, n):
        """长读：一次事务内连续读 n 字节（n 可到 4096，用于读取整片 2K/4K EEPROM）。

        相比逐段读，长读不插入额外 START/STOP，适合 EEPROM 顺序读（sequential read）：
        EEPROM 内部地址会自增并自动回卷，一次读完 2K 内容。
        注意这里必须用原始读（debug_read_raw），不能用块读——EEPROM 没有计数字节。
        """
        return self.debug_read_raw(addr7, reg, n)

    def close(self):
        if self.handle:
            try:
                try:
                    self._i2c_idle()
                except Exception:
                    pass
                self.dll.FT_SetBitMode(self.handle, 0x00, BITMODE_RESET)
                self.dll.FT_Close(self.handle)
            except Exception:
                pass
            self.handle = None


# ---------------------------------------------------------------------------
# 标准 I2C（普通寄存器读写，无 SMBus 的字节计数）
# ---------------------------------------------------------------------------
class FtdiI2C(FtdiSmbus):
    """标准 I2C 寄存器读写。

    写：START, addr+W, 寄存器N, 数据..., STOP
    读：START, addr+W, 寄存器N, [空闲] START, addr+R, 读 n 字节, STOP
    """

    def write_regs(self, addr7, reg, data):
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        rb = self._reg_bytes(reg)
        data = bytes(data)
        if not data:
            raise FtdiError("Write data is empty")

        self._i2c_idle()
        self._i2c_start()
        if not self._send_byte((addr7 << 1) & 0xFE):
            self._i2c_idle()
            raise FtdiError("Device NACK (chip address 0x%02X not acked). Address may be wrong, or chip not powered."
                            % addr7)
        for b in rb:
            if not self._send_byte(b):
                self._i2c_idle()
                raise FtdiError("Device NACK (register address 0x%X not acked)" % reg)
        for i, b in enumerate(data):
            if not self._send_byte(b & 0xFF):
                self._i2c_idle()
                raise FtdiError("Device NACK (data byte %d not acked)" % i)
        self._i2c_stop()
        self._i2c_idle()

    def read_regs(self, addr7, reg, n=None):
        """顺序读 n 字节；跨 256 字节页时分段重发绝对偏移（见 plan_i2c_read）。

        返回 (count, data)，count 恒等于 n，接口与 SMBus 版保持一致。
        单次短读（不跨页）仍是一次事务，字节流与旧版完全相同。
        """
        n = 1 if n is None else int(n)
        if not (1 <= n <= 4096):
            raise FtdiError("Read count must be 1-4096, got %d" % n)
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        segs = plan_i2c_read(reg, n, getattr(self, "reg_addr_bytes", REG_ADDR_1BYTE))
        self.read_segments = segs
        if len(segs) == 1:
            return self._read_once(addr7, reg, n)
        data = bytearray()
        for off, cnt in segs:
            _, chunk = self._read_once(addr7, off, cnt)
            data += chunk
        return len(data), bytes(data)

    def _read_once(self, addr7, reg, n):
        """一次事务内的顺序读（不跨 256 字节页）。"""
        rb = self._reg_bytes(reg)

        self._i2c_idle()
        self._i2c_start()
        if not self._send_byte((addr7 << 1) & 0xFE):
            self._i2c_idle()
            raise FtdiError("Device NACK (chip address 0x%02X not acked). Address may be wrong, or chip not powered."
                            % addr7)
        reg_ok = True
        for b in rb:
            if not self._send_byte(b):
                reg_ok = False
                break
        # 写完寄存器地址后回到空闲，再重新 START（与原版程序一致，兼容性更好）
        self._i2c_idle()
        self._i2c_start()
        if not reg_ok:
            self._i2c_idle()
            raise FtdiError("Device NACK (register address 0x%X not acked)" % reg)
        if not self._send_byte(((addr7 << 1) | 1)):
            self._i2c_idle()
            raise FtdiError("Device NACK (read address not acked), address 0x%02X" % addr7)

        data = bytearray()
        for i in range(n):
            data.append(self._read_byte(nak=(i == n - 1)))
        self._i2c_stop()
        self._i2c_idle()
        self.block_len_set = None
        self.count_mismatch = None
        return n, bytes(data)

    # 标准 I2C 本身就是原始读写，Debug 模式与 Normal 相同；
    # 长读同样走分段版 read_regs，避免 0x100 处地址回卷。
    debug_write_regs = write_regs
    debug_read_regs = read_regs
    debug_read_raw = read_regs


# ---------------------------------------------------------------------------
# SPI（模式 0，3 线 / 4 线）
# ---------------------------------------------------------------------------
class FtdiSpi(FtdiSmbus):
    """FTDI MPSSE SPI 主机。

    帧格式（8 位寄存器地址）：
      写：CS↓, 发送 (reg & 0x7F), 数据..., CS↑
      读：CS↓, 发送 ((reg & 0x7F) | 0x80), 读 n 字节, CS↑
    四线制：SCK/DO/DI/CS 独立；三线制：DO 与 DI 共用 SDIO，读取时把 DO 切换为输入。
    """

    dummy = True    # 类级默认（地址后丢弃首哑字节）；实例化时可用参数覆盖

    def __init__(self, device_index=None, wires=4, probe_addr=None, dummy=True):
        self.dll, self.dll_src = load_d2xx_dll()
        self.handle = None
        self.device_desc = ""
        self.probe_ok = None
        self.last_errors = []
        self.block_len_set = None
        self.count_mismatch = None
        self.reg_addr_bytes = REG_ADDR_1BYTE   # SPI 帧地址固定 1 字节（7 位 + R/W 位）
        self.wires = 3 if int(wires) == 3 else 4
        # dummy=True：地址后芯片先输出 1 个哑字节（F3CW/SiTime 固有），读取时
        # 多收 1 字节并丢弃首字节；dummy=False：无哑字节的普通 SPI 芯片，直读
        self.dummy = bool(dummy)

        devices = list_ftdi_devices(self.dll)
        if not devices:
            raise FtdiError("No FTDI USB device visible to D2XX. " + D2XX_OPEN_HINT)

        if device_index is not None:
            if not (0 <= device_index < len(devices)):
                raise FtdiError("Device index %d out of range (%d devices)" % (device_index, len(devices)))
            order = [device_index]
        else:
            order = list(range(len(devices)))

        errors = []
        fallback = None
        for di in order:
            idx, serial, desc = devices[di]
            try:
                self._open_index(di)
                self.device_desc = "%s (S/N %s)" % (desc, serial)
                self._init_mpsse()
                self._set_clock(1000)
                if self._spi_alive():
                    self.probe_ok = True
                    errors.append("[Ifc %d] %s: valid SPI data, using this channel" % (di, desc))
                    self.last_errors = errors
                    return
                self.probe_ok = False
                if fallback is None:
                    fallback = (di, serial, desc)
                errors.append("[Ifc %d] %s: MPSSE ok, but MISO has no valid data (all FF/00)" % (di, desc))
                self._close_handle()
                time.sleep(0.05)
            except FtdiError as e:
                errors.append("[Ifc %d] %s: %s" % (di, desc, e))
                self._close_handle()
                time.sleep(0.05)

        self.last_errors = errors
        if fallback is not None:
            di, serial, desc = fallback
            self._open_index(di)
            self.device_desc = "%s (S/N %s)" % (desc, serial)
            self._init_mpsse()
            self._set_clock(1000)
            return
        raise FtdiError("All FTDI interfaces failed to initialize:\n" + "\n".join(errors))

    # ---- 初始化：关闭 3-phase（SPI 必须单相位时钟），CS 拉高空闲 ----
    def _init_mpsse(self):
        super(FtdiSpi, self)._init_mpsse()
        self._write_raw(bytes([MSE_DISABLE_3PHASE]))
        self._write_raw(self._pin(SPI_IDLE))
        time.sleep(0.005)

    def _spi_alive(self):
        """读寄存器 0/1，判断 MISO 上是否有真实数据（全 FF / 全 00 视为未接芯片）。"""
        try:
            _, d0 = self.read_regs(None, 0x00, 2)
            _, d1 = self.read_regs(None, 0x01, 2)
        except FtdiError:
            return False
        payload = d0 + d1
        return not (all(b == 0xFF for b in payload) or all(b == 0x00 for b in payload))

    # ---- 原语 ----
    def _spi_select(self, select):
        self._write_raw(self._pin(SPI_SELECT if select else SPI_IDLE))

    def _spi_out(self, data):
        # MPSSE 字节指令的 16 位长度字段 = 字节数 - 1（FTDI 官方约定）
        n = len(data)
        self._write_raw(bytes([MSE_CLOCK_BYTES_OUT_NEG, (n - 1) & 0xFF, ((n - 1) >> 8) & 0xFF])
                        + bytes(data))

    def _spi_in(self, n):
        self._write_raw(bytes([MSE_CLOCK_BYTES_IN_POS, (n - 1) & 0xFF, ((n - 1) >> 8) & 0xFF,
                               MSE_SEND_IMMEDIATE]))
        return self._read_raw(n, 2.0)

    # ---- 事务 API（addr7 对 SPI 无意义，仅为接口统一而保留）----
    def write_regs(self, addr7, reg, data):
        data = bytes(data)
        if not data:
            raise FtdiError("Write data is empty")
        if not (0 <= reg <= 0x7F):
            raise FtdiError("SPI register address must be 0x00-0x7F (MSB is the R/W flag), got 0x%02X" % reg)
        if len(data) > 1024:
            raise FtdiError("Cannot write more than 1024 bytes at once")

        self._spi_select(True)
        try:
            self._spi_out(bytes([reg & 0x7F]) + data)
        finally:
            self._spi_select(False)
        self.block_len_set = None
        self.count_mismatch = None

    def read_regs(self, addr7, reg, n=None):
        n = 1 if n is None else int(n)
        if not (1 <= n <= 1024):
            raise FtdiError("Read count must be 1-1024, got %d" % n)
        if not (0 <= reg <= 0x7F):
            raise FtdiError("SPI register address must be 0x00-0x7F (MSB is the R/W flag), got 0x%02X" % reg)

        self._spi_select(True)
        try:
            self._spi_out(bytes([(reg & 0x7F) | 0x80]))
            if self.wires == 3:
                # 三线制：DO 切换为输入，让出 SDIO 给芯片驱动
                self._write_raw(self._pin(SPI_SELECT_3W))
            # F3CW/SiTime 芯片在地址后先输出 1 个哑字节（真机实测恒为 0xFF，
            # CS 延时无法消除）：多读 1 字节并丢弃首字节；
            # 其他无哑字节芯片（dummy=False）直读 n 字节
            extra = 1 if self.dummy else 0
            data = self._spi_in(n + extra)[extra:]
            if self.wires == 3:
                self._write_raw(self._pin(SPI_SELECT))
        finally:
            self._spi_select(False)
        self.block_len_set = None
        self.count_mismatch = None
        return n, data

    # SPI 的 Normal/Debug 读写相同
    debug_write_regs = write_regs
    debug_read_regs = read_regs

    def probe(self, addr7):
        """SPI 没有地址应答机制，用 MISO 是否有数据代替。"""
        return self._spi_alive()


# ---------------------------------------------------------------------------
# FT4222（libFT4222.dll）——FT4222H 没有 MPSSE 引擎，必须走专用库
# ---------------------------------------------------------------------------
FT4222_I2C_BUSY = 0x01
FT4222_I2C_ERROR = 0x02
FT4222_I2C_ADDR_NACK = 0x04
FT4222_I2C_DATA_NACK = 0x08
FT4222_I2C_IDLE = 0x20

# 注意：FT4222 的 ERROR(0x02) 是「本次事务未完成」的综合标志，
# 地址/数据 NACK 时也会一并置位。实测：
#   复位后空闲                -> 0x20 (IDLE)
#   普通无应答地址            -> 0x26 (IDLE + ERROR + ADDR_NACK)
#   有器件应答地址            -> 0x20 (IDLE)
# 因此 ERROR 单独置位绝不代表 SDA/SCL 被拉死，只有「ERROR 置位且完全
# 没有任何 NACK 位」才可能是真正的物理层异常（线卡死 / 无上拉 / VIO 断电）。
def ft4222_bus_error(cs):
    """判断 FT4222 I2C controller status 是否为物理层总线故障。"""
    nack = cs & (FT4222_I2C_ADDR_NACK | FT4222_I2C_DATA_NACK)
    return bool((cs & FT4222_I2C_ERROR) and not nack)


# SPI 时钟分频枚举（60MHz / div）：FT4222 的枚举从 1 开始（1=DIV_2 ... 9=DIV_512）
_FT4222_SPI_DIV = [(2, 1), (4, 2), (8, 3), (16, 4), (32, 5),
                   (64, 6), (128, 7), (256, 8), (512, 9)]
FT4222_SPI_IO_SINGLE = 1       # FT4222_SPIMode: NONE=0, SINGLE=1, DUAL=2, QUAD=4

_FT4222_NAMES = ["LibFT4222-64.dll", "libFT4222.dll", "LibFT4222.dll"]


def _ft4222_search_candidates():
    dirs = []
    if getattr(sys, "frozen", False):
        dirs.append(os.path.dirname(sys.executable))
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs.append(meipass)
    else:
        dirs.append(os.path.dirname(os.path.abspath(__file__)))
    dirs.extend(_BUNDLED_DLL_DIRS)
    paths = []
    for d in dirs:
        for n in _FT4222_NAMES:
            paths.append(os.path.join(d, n))
    paths.extend(_FT4222_NAMES)
    return [p for p in paths if p in _FT4222_NAMES or os.path.isfile(p)]


def load_ft4222_dll():
    """加载 libFT4222，返回 (dll, 路径)。依赖 ftd2xx.dll（同进程先加载）。"""
    load_d2xx_dll()          # 保证依赖已在进程内
    last_err = None
    for cand in _ft4222_search_candidates():
        try:
            d = os.path.dirname(os.path.abspath(cand))
            if os.path.isdir(d) and hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(d)
                except OSError:
                    pass
            lib = ctypes.WinDLL(cand)
            _bind_ft4222(lib)
            return lib, cand
        except OSError as e:
            last_err = e
            continue
    raise FtdiError(
        "libFT4222 not found (%s).\n"
        "FT4222 needs FTDI's LibFT4222-64.dll next to this program." % last_err
    )


def _bind_ft4222(lib):
    lib.FT4222_I2CMaster_Init.argtypes = [c_void_p, c_uint32]
    lib.FT4222_I2CMaster_Init.restype = c_int
    lib.FT4222_I2CMaster_Write.argtypes = [c_void_p, c_uint16,
                                           ctypes.POINTER(c_ubyte), c_uint16,
                                           ctypes.POINTER(c_uint16)]
    lib.FT4222_I2CMaster_Write.restype = c_int
    lib.FT4222_I2CMaster_Read.argtypes = [c_void_p, c_uint16,
                                          ctypes.POINTER(c_ubyte), c_uint16,
                                          ctypes.POINTER(c_uint16)]
    lib.FT4222_I2CMaster_Read.restype = c_int
    lib.FT4222_I2CMaster_GetStatus.argtypes = [c_void_p, ctypes.POINTER(c_ubyte)]
    lib.FT4222_I2CMaster_GetStatus.restype = c_int
    lib.FT4222_I2CMaster_Reset.argtypes = [c_void_p]
    lib.FT4222_I2CMaster_Reset.restype = c_int

    lib.FT4222_SPIMaster_Init.argtypes = [c_void_p, c_int, c_int, c_int, c_int, c_ubyte]
    lib.FT4222_SPIMaster_Init.restype = c_int
    lib.FT4222_SPIMaster_SingleWrite.argtypes = [c_void_p, ctypes.POINTER(c_ubyte),
                                                 c_uint16, ctypes.POINTER(c_uint16), c_ubyte]
    lib.FT4222_SPIMaster_SingleWrite.restype = c_int
    lib.FT4222_SPIMaster_SingleRead.argtypes = [c_void_p, ctypes.POINTER(c_ubyte),
                                                c_uint16, ctypes.POINTER(c_uint16), c_ubyte]
    lib.FT4222_SPIMaster_SingleRead.restype = c_int
    lib.FT4222_SPIMaster_MultiReadWrite.argtypes = [c_void_p, ctypes.POINTER(c_ubyte),
                                                    ctypes.POINTER(c_ubyte), c_ubyte,
                                                    c_uint16, c_uint16, ctypes.POINTER(c_uint16)]
    lib.FT4222_SPIMaster_MultiReadWrite.restype = c_int
    lib.FT4222_SPI_Reset.argtypes = [c_void_p]
    lib.FT4222_SPI_Reset.restype = c_int


class Ft4222Base:
    """FT4222H 公共部分：设备打开/关闭。I2C 用 D0=SCL、D1=SDA，SPI 用 D0..D3。"""

    def __init__(self, device_index=None):
        self.dll, self.dll_src = load_d2xx_dll()
        self.lib, self.lib_src = load_ft4222_dll()
        self.handle = None
        self.device_desc = ""
        self.probe_ok = None
        self.block_len_set = None
        self.count_mismatch = None
        self.last_errors = []
        self.reg_addr_bytes = REG_ADDR_1BYTE

        devices = list_ftdi_devices_detail(self.dll)
        if not devices:
            raise FtdiError("No FTDI USB device visible to D2XX. " + D2XX_OPEN_HINT)
        cand = [i for i, s, d, f, t, did, l in devices
                if is_ft4222_device(d, did)]
        if not cand:
            seen = ", ".join("%s [VID:PID %04X:%04X]" % (d, (did >> 16) & 0xFFFF,
                                                        did & 0xFFFF)
                             for _i, _s, d, _f, _t, did, _l in devices)
            raise FtdiError("No FT4222 device found (connected: %s). %s"
                            % (seen, D2XX_OPEN_HINT))
        idx = device_index if device_index in cand else cand[0]
        serial, desc = "", ""
        for i, s, d, f, t, did, l in devices:
            if i == idx:
                serial, desc = s, d
        h = c_void_p()
        st = self.dll.FT_Open(c_int(idx), byref(h))
        if st != FT_OK or not h:
            raise FtdiError("FT_Open failed on FT4222, status=%d (%s). %s"
                            % (st, ft_status_text(st), D2XX_OPEN_HINT))
        self.handle = h
        self.device_desc = "%s (S/N %s)" % (desc, serial)

    # ---- 寄存器地址字节宽度 ----
    def _reg_bytes(self, reg):
        return _reg_to_bytes(reg, getattr(self, "reg_addr_bytes", REG_ADDR_1BYTE))

    # ---- 状态/关闭 ----
    def _i2c_status(self, timeout=0.3):
        s = c_ubyte(0)
        t0 = time.time()
        while True:
            self.lib.FT4222_I2CMaster_GetStatus(self.handle, byref(s))
            if not (s.value & FT4222_I2C_BUSY):
                return s.value
            if (time.time() - t0) > timeout:
                return s.value
            time.sleep(0.001)

    def close(self):
        if self.handle:
            try:
                try:
                    self.lib.FT4222_I2CMaster_Reset(self.handle)
                except Exception:
                    pass
                self.dll.FT_Close(self.handle)
            except Exception:
                pass
            self.handle = None


class Ft4222I2C(Ft4222Base):
    """FT4222H I2C 主机（标准 I2C 寄存器读写：写 reg+data，读先写 reg 再读）。"""

    _SPEEDS = (100, 400, 1000, 3400)

    def connect(self, speed_khz=100):
        kbps = min(self._SPEEDS, key=lambda s: abs(s - int(speed_khz)))
        st = self.lib.FT4222_I2CMaster_Init(self.handle, c_uint32(kbps))
        if st != 0:
            raise FtdiError("FT4222 I2C init failed (status=%d). "
                            "Is the device in mode 0 and not opened by another program?" % st)
        self.i2c_kbps = kbps

    # ---- 传输原语 ----
    def _check_bus_error(self, cs, addr7):
        """仅当 ERROR 置位且无任何 NACK 位时才判定为物理层总线故障。

        FT4222 在普通地址 NACK 时也会置 ERROR(status=0x26)，那是正常的
        「该地址无器件」，不能当成 SDA/SCL 卡死，否则地址扫描会在第一个
        地址就中断，后面的器件永远扫不到。
        """
        if ft4222_bus_error(cs):
            raise FtdiError(
                "I2C bus error (status=0x%02X): SDA/SCL lines stuck. "
                "Check: 1) 4.7k pull-ups on SDA & SCL to 3.3V "
                "(FT4222 has no on-board pull-ups), "
                "2) adapter VIO powered, 3) SCL->GPIO0, SDA->GPIO1 wiring, 4) common GND."
                % cs)

    def _write(self, addr7, data):
        """一次写事务（START..STOP），返回是否 ACK。"""
        data = bytes(data)
        buf = (c_ubyte * max(1, len(data)))(*data) if data else (c_ubyte * 1)(0)
        n = c_uint16(0)
        st = self.lib.FT4222_I2CMaster_Write(self.handle, c_uint16(addr7), buf,
                                             c_uint16(len(data)), byref(n))
        cs = self._i2c_status()
        self._check_bus_error(cs, addr7)
        if st != 0 or (cs & FT4222_I2C_ADDR_NACK):
            return False
        return n.value == len(data)

    def _read(self, addr7, n):
        """一次读事务，返回 (ack, data)。数据不足时返回已读到的部分。"""
        buf = (c_ubyte * max(1, n))()
        got = c_uint16(0)
        st = self.lib.FT4222_I2CMaster_Read(self.handle, c_uint16(addr7), buf,
                                            c_uint16(n), byref(got))
        cs = self._i2c_status()
        self._check_bus_error(cs, addr7)
        if bool(cs & FT4222_I2C_ADDR_NACK):
            return False, b""
        if st != 0 and got.value == 0:
            return False, b""
        return True, bytes(buf[:got.value])

    def probe(self, addr7):
        """地址探测：判断该地址是否有器件 ACK。

        NACK（status 含 ADDR_NACK）是扫描时的正常结果，只返回 False，
        绝不抛异常——否则整轮扫描会在第一个空地址就中断。
        """
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Address out of range: 0x%02X" % addr7)
        ok, _ = self._read(addr7, 1)
        return ok

    # ---- 事务级 API（标准 I2C）----
    def write_regs(self, addr7, reg, data):
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        rb = self._reg_bytes(reg)
        data = bytes(data)
        if not data:
            raise FtdiError("Write data is empty")
        if not self._write(addr7, rb + data):
            raise FtdiError("Device NACK. Chip address 0x%02X may be wrong, or chip not powered."
                            % addr7)
        self.block_len_set = None
        self.count_mismatch = None

    def read_regs(self, addr7, reg, n=None):
        """顺序读 n 字节；跨 256 字节页时分段重发绝对偏移（见 plan_i2c_read）。

        FT4222 的 I2C 事务是一次写地址 + 一次读，天然适合按页分段。
        SMBus 子类重写了本方法（Index Block 块读），不受分段影响。
        """
        n = 1 if n is None else int(n)
        if not (1 <= n <= 2048):
            raise FtdiError("Read count must be 1-2048, got %d" % n)
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        segs = plan_i2c_read(reg, n, getattr(self, "reg_addr_bytes", REG_ADDR_1BYTE))
        self.read_segments = segs
        if len(segs) == 1:
            return self._read_once(addr7, reg, n)
        data = bytearray()
        for off, cnt in segs:
            _, chunk = self._read_once(addr7, off, cnt)
            data += chunk
        return len(data), bytes(data)

    def _read_once(self, addr7, reg, n):
        """一次事务内的顺序读（不跨 256 字节页）。"""
        rb = self._reg_bytes(reg)
        if not self._write(addr7, rb):
            raise FtdiError("Device NACK (register address not acked), address 0x%02X" % addr7)
        ok, data = self._read(addr7, n)
        if not ok:
            raise FtdiError("Device NACK (read address not acked), address 0x%02X" % addr7)
        if len(data) < n:
            raise FtdiError("Read short: got %d of %d bytes" % (len(data), n))
        self.block_len_set = None
        self.count_mismatch = None
        return n, data

    # 标准 I2C 本身即原始读写
    debug_write_regs = write_regs
    debug_read_regs = read_regs
    debug_read_raw = read_regs


class Ft4222Smbus(Ft4222I2C):
    """FT4222H 上的 SiT register RW Index Block 协议（SMBus 模式）。"""

    def write_regs(self, addr7, reg, data):
        """START, addr+W, 寄存器N, 字节计数X, 数据..., STOP"""
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        rb = self._reg_bytes(reg)
        data = bytes(data)
        if not data:
            raise FtdiError("Write data is empty")
        if len(data) > 255:
            raise FtdiError("Cannot write more than 255 bytes at once (single-byte count)")
        if not self._write(addr7, rb + bytes([len(data) & 0xFF]) + data):
            raise FtdiError("Device NACK. Chip address 0x%02X may be wrong, or chip not powered."
                            % addr7)
        self.block_len_set = None
        self.count_mismatch = None

    def set_block_len(self, addr7, n):
        self.write_regs(addr7, 7, bytes([n & 0xFF]))

    def read_regs(self, addr7, reg, n=None):
        """芯片回送 1 字节计数 + X 字节数据；块长度由索引 7 决定。"""
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        self._reg_bytes(reg)               # 提前校验寄存器地址范围
        count, data = self._block_read(addr7, reg, n)
        self.block_len_set = None
        if n is not None and n != count:
            self.set_block_len(addr7, n)
            self.block_len_set = n
            count, data = self._block_read(addr7, reg, n)
        self.count_mismatch = (n, count) if (n is not None and n != count) else None
        return count, data

    def _block_read(self, addr7, reg, want, retries=2):
        want = 1 if want is None else int(want)
        rb = self._reg_bytes(reg)
        last = None
        for _ in range(retries + 1):
            try:
                if not self._write(addr7, rb):
                    raise FtdiError("Device NACK (register address not acked), address 0x%02X"
                                    % addr7)
                ok, buf = self._read(addr7, want + 1)
                if not ok or not buf:
                    raise FtdiError("Device NACK (read address not acked), address 0x%02X" % addr7)
                count = buf[0]
                if not (1 <= count <= 255):
                    raise FtdiError("Invalid byte count from chip: 0x%02X (%d)" % (count, count))
                return count, buf[1:1 + count]
            except FtdiError as e:
                last = e
                time.sleep(0.02)
        raise last

    def debug_write_regs(self, addr7, reg, data):
        """同 MPSSE 版：SiT 块协议要求第二字节是字节计数，裸写会被芯片丢弃，
        因此 Debug 写也走带计数的块写（否则显示成功但寄存器不变）。"""
        return self.write_regs(addr7, reg, data)

    def debug_read_regs(self, addr7, reg, n=None):
        """Debug 读走与 Normal 相同的块读（回送 1 字节计数 + 数据）。

        之前误用 Ft4222I2C.read_regs（标准 I2C 裸读），读到的第 1 个字节
        其实是芯片回送的块长度计数，导致数值错位。与 MPSSE 版修复保持一致。
        """
        return self.read_regs(addr7, reg, n)

    def debug_read_raw(self, addr7, reg, n):
        """原始顺序读（EEPROM 长读）：写寄存器地址后直接读 n 字节，无块协议。"""
        n = 1 if n is None else int(n)
        if not (1 <= n <= 4096):
            raise FtdiError("Read count must be 1-4096, got %d" % n)
        if not (0 <= addr7 <= 0x7F):
            raise FtdiError("Chip address out of range: 0x%02X (7-bit expected)" % addr7)
        rb = self._reg_bytes(reg)
        if not self._write(addr7, rb):
            raise FtdiError("Device NACK (register address not acked), address 0x%02X" % addr7)
        ok, data = self._read(addr7, n)
        if not ok or len(data) < n:
            raise FtdiError("Device NACK (read address not acked) or read short, address 0x%02X"
                            % addr7)
        self.block_len_set = None
        self.count_mismatch = None
        return len(data), data

    def debug_read_long(self, addr7, reg, n):
        """2K/4K EEPROM 顺序长读：必须走原始读（无计数字节），不能用块读。"""
        return self.debug_read_raw(addr7, reg, n)


class Ft4222Spi(Ft4222Base):
    """FT4222H SPI 主机（模式 0，四线制：D0=SCK, D1=MOSI, D2=MISO, D3=SSO）。

    帧格式：写 CS,reg,data...,CS；读 CS,(reg|0x80),读 n(+哑字节),CS
    """

    dummy = True

    def __init__(self, device_index=None, wires=4, dummy=True):
        super(Ft4222Spi, self).__init__(device_index=device_index)
        self.wires = 3 if int(wires) == 3 else 4
        self.dummy = bool(dummy)

    def connect(self, speed_khz=1000):
        khz = max(10, int(speed_khz))
        div = min(_FT4222_SPI_DIV, key=lambda d: abs(60000.0 / d[0] - khz))
        st = self.lib.FT4222_SPIMaster_Init(self.handle, c_int(FT4222_SPI_IO_SINGLE),
                                            c_int(div[1]), c_int(0), c_int(0), c_ubyte(0x01))
        if st != 0:
            raise FtdiError("FT4222 SPI init failed (status=%d). "
                            "Is the device in mode 0 and not opened by another program?" % st)
        self.spi_khz = 60000 // div[0]

    def _single_write(self, data, end=1):
        buf = (c_ubyte * len(data))(*data)
        n = c_uint16(0)
        st = self.lib.FT4222_SPIMaster_SingleWrite(self.handle, buf, c_uint16(len(data)),
                                                   byref(n), c_ubyte(1 if end else 0))
        if st != 0 or n.value != len(data):
            raise FtdiError("SPI write failed (status=%d, %d/%d bytes)"
                            % (st, n.value, len(data)))

    def _single_read(self, n, end=1):
        buf = (c_ubyte * max(1, n))()
        got = c_uint16(0)
        st = self.lib.FT4222_SPIMaster_SingleRead(self.handle, buf, c_uint16(n),
                                                  byref(got), c_ubyte(1 if end else 0))
        if st != 0 or got.value != n:
            raise FtdiError("SPI read failed (status=%d, %d/%d bytes)" % (st, got.value, n))
        return bytes(buf[:got.value])

    def write_regs(self, addr7, reg, data):
        data = bytes(data)
        if not data:
            raise FtdiError("Write data is empty")
        if not (0 <= reg <= 0x7F):
            raise FtdiError("SPI register address must be 0x00-0x7F (MSB is the R/W flag), got 0x%02X" % reg)
        self._single_write(bytes([reg & 0x7F]) + data)
        self.block_len_set = None
        self.count_mismatch = None

    def read_regs(self, addr7, reg, n=None):
        n = 1 if n is None else int(n)
        if not (1 <= n <= 1024):
            raise FtdiError("Read count must be 1-1024, got %d" % n)
        if not (0 <= reg <= 0x7F):
            raise FtdiError("SPI register address must be 0x00-0x7F (MSB is the R/W flag), got 0x%02X" % reg)
        extra = 1 if self.dummy else 0
        # MultiReadWrite 在该版库里返回 1006，改用「写地址不结束事务 + 连续读」保持 CS 有效
        self._single_write(bytes([(reg & 0x7F) | 0x80]), end=0)
        data = self._single_read(n + extra, end=1)[extra:]
        self.block_len_set = None
        self.count_mismatch = None
        return n, data

    debug_write_regs = write_regs
    debug_read_regs = read_regs

    def probe(self, addr7):
        try:
            _, d0 = self.read_regs(None, 0x00, 2)
        except FtdiError:
            return False
        return not (all(b == 0xFF for b in d0) or all(b == 0x00 for b in d0))


# ---------------------------------------------------------------------------
# 工厂
# ---------------------------------------------------------------------------
def open_bus(mode, speed_khz, addr7=None, wires=4, device_index=None, dummy=True,
             reg_addr_bytes=REG_ADDR_1BYTE):
    """按总线类型建立连接并设置速率。返回统一接口的总线对象。

    mode: MODE_SMBUS / MODE_I2C / MODE_SPI
    dummy: 仅 SPI 有效——True 丢弃地址后的首哑字节（F3CW/SiTime），False 直读
    reg_addr_bytes: 寄存器地址字节宽度，1=0-255，2=0-65535（仅 I2C/SMBus 有效）
    统一方法：write_regs(addr7, reg, data) / read_regs(addr7, reg, n) -> (count, data)
    """
    # 自动识别适配器：FT4222 没有 MPSSE，必须走 libFT4222。
    # 描述字符串可能被通用/VCP 驱动改写，因此同时用 USB PID 判断。
    use_ft4222 = False
    try:
        dll, _src = load_d2xx_dll()
        for _i, _s, desc, _f, _t, did, _l in list_ftdi_devices_detail(dll):
            if is_ft4222_device(desc, did):
                use_ft4222 = True
                break
    except FtdiError:
        use_ft4222 = False

    if use_ft4222:
        if mode == MODE_SPI:
            if int(wires) == 3:
                raise FtdiError("FT4222 SPI supports 4-wire only (3-wire SDIO is not available)")
            bus = Ft4222Spi(device_index=device_index, wires=4, dummy=dummy)
        elif mode == MODE_I2C:
            bus = Ft4222I2C(device_index=device_index)
        elif mode == MODE_SMBUS:
            bus = Ft4222Smbus(device_index=device_index)
        else:
            raise FtdiError("Unknown bus type: %s" % mode)
    elif mode == MODE_SPI:
        bus = FtdiSpi(device_index=device_index, wires=wires, dummy=dummy)
    elif mode == MODE_I2C:
        bus = FtdiI2C(device_index=device_index, probe_addr=addr7)
    elif mode == MODE_SMBUS:
        bus = FtdiSmbus(device_index=device_index, probe_addr=addr7)
    else:
        raise FtdiError("Unknown bus type: %s" % mode)

    bus.reg_addr_bytes = REG_ADDR_2BYTE if int(reg_addr_bytes) == REG_ADDR_2BYTE else REG_ADDR_1BYTE
    bus.connect(speed_khz)
    if use_ft4222:
        # FT4222 没有通道探测，连接后用一次读判断器件是否应答
        try:
            bus.probe_ok = True if addr7 is None else bus.probe(addr7)
        except FtdiError:
            bus.probe_ok = False
    return bus


def scan_addresses(mode, speed_khz, wires=4, dummy=True, start=0x03, end=0x77):
    """扫描 SMBus / I2C 总线上的 7 位地址（0x03-0x77），列出所有应答器件。

    FT2232H 有 A/B 两个独立通道，芯片可能接在任意一个，因此逐个通道都扫一遍，
    结果按地址去重（连接时 open_bus 会按地址自动挑选应答的通道）。
    临时打开适配器，扫描结束自动关闭句柄。

    返回 (hits, device_desc, errors)：
        hits   —— 应答的 7 位地址列表（升序、去重）
        device_desc —— 使用的适配器描述
        errors —— 探测过程中出现的异常（如 FT4222 无上拉导致的总线错误）
    SPI 模式无地址概念，直接返回空列表。
    """
    if mode not in (MODE_SMBUS, MODE_I2C):
        return [], "", ["Address scan is only available for SMBus / I2C"]

    # PC 侧自检：把 D2XX 可见的设备清单写进诊断信息。换电脑后若驱动未装好，
    # 这里会直接暴露「接口被 VCP 占用 / 0 个设备」，而不是伪装成芯片无应答。
    devs, diag = d2xx_preflight()
    if not devs:
        diag.append("Ifc 0: cannot open any FTDI interface -> %s" % D2XX_OPEN_HINT)
        return [], "", diag

    ft4222_present = any(is_ft4222_device(d, did)
                         for _i, _s, d, _f, _t, did, _l in devs)
    # FT4222 只有一个 I2C 引擎；其余按检测到的通道数逐个扫
    channel_count = 1 if ft4222_present else max(1, len(devs))

    hits_set = set()
    desc = ""
    errors = []
    for di in range(channel_count):
        bus = None
        consecutive_bus_err = 0
        try:
            bus = open_bus(mode, speed_khz, addr7=None, wires=wires, dummy=dummy,
                           device_index=di)
            desc = desc or bus.device_desc
            for a in range(start, end + 1):
                try:
                    if bus.probe(a):
                        hits_set.add(a)
                    consecutive_bus_err = 0
                except FtdiError as e:
                    msg = str(e)
                    # 普通 NACK 不抛异常，这里只可能是真正的物理层总线故障。
                    # 连续多次才提前收工，避免一次偶发错误就中断整轮扫描。
                    if "I2C bus error" in msg or "stuck" in msg:
                        consecutive_bus_err += 1
                        if len(errors) < 8:
                            errors.append("Ifc %d 0x%02X: %s" % (di, a, msg))
                        if consecutive_bus_err >= 4:
                            break
                    else:
                        if len(errors) < 8:
                            errors.append("Ifc %d 0x%02X: %s" % (di, a, msg))
                except Exception as e:
                    if len(errors) < 8:
                        errors.append("Ifc %d 0x%02X: %s" % (di, a, e))
        except FtdiError as e:
            errors.append("Ifc %d: %s" % (di, e))
        finally:
            if bus is not None:
                try:
                    bus.close()
                except Exception:
                    pass
    return sorted(hits_set), desc, diag + errors


if __name__ == "__main__":
    try:
        dll, src = load_d2xx_dll()
        print("D2XX loaded from:", src)
        devs = list_ftdi_devices(dll)
        if not devs:
            print("No FTDI device detected")
        for i, s, d in devs:
            print("[%d] %-32s S/N=%s" % (i, d, s))
    except FtdiError as e:
        print("Error:", e)
