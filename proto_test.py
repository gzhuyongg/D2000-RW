# -*- coding: utf-8 -*-
"""协议级测试：不需要硬件，用假的总线钩子校验 I2C / SPI 发出的 MPSSE 指令序列。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ftdi_smbus import (FtdiI2C, FtdiSpi, FtdiSmbus, FtdiError,
                        ft4222_bus_error, FT4222_I2C_ERROR, FT4222_I2C_ADDR_NACK,
                        FT4222_I2C_DATA_NACK, FT4222_I2C_IDLE,
                        ft_status_text, is_ft4222_device, D2XX_OPEN_HINT,
                        FT4222_PIDS)

failures = []


def check(label, got, want):
    ok = got == want
    print("%-42s %s" % (label, "OK" if ok else "FAIL"))
    if not ok:
        print("    got : %s" % got)
        print("    want: %s" % want)
        failures.append(label)


class Recorder:
    """接管底层读写，记录发出的指令字节。"""

    def __init__(self, read_reply=b"\x00"):
        self.sent = bytearray()
        self.read_reply = read_reply

    def _write_raw(self, data):
        self.sent += bytes(data)

    def _read_raw(self, n, timeout=2.0):
        return bytes(self.read_reply)[:n] if len(self.read_reply) >= n else bytes(range(n))

    def _wait_response(self, timeout=1.0):
        return self.read_reply

    def drain(self):
        out = bytes(self.sent)
        self.sent = bytearray()
        return out


def make(cls):
    bus = object.__new__(cls)
    bus.handle = None
    bus.wires = 4
    bus.block_len_set = None
    bus.count_mismatch = None
    bus.dummy = True
    return bus


# ---------------------------------------------------------------------------
# I2C 标准协议
# ---------------------------------------------------------------------------
i2c = make(FtdiI2C)
rec = Recorder(b"\x00")          # ACK
i2c._write_raw = rec._write_raw
i2c._read_raw = rec._read_raw
i2c._wait_response = rec._wait_response

i2c.write_regs(0x68, 0x10, b"\xAA\xBB")
sent = rec.drain().hex(" ")
# START(6×pin) + 0x11 out addr_w + ack位 + 0x11 out reg + ack + 0x11 out AA + ack + 0x11 out BB + ack + STOP
print("I2C 写 指令流（%d 字节）: %s..." % (len(sent.split()), sent[:80]))
check("I2C 写：起始含 IDLE+START 序列", sent.startswith("80 03 03 80 01 03 80 01 03 80 01 03"), True)
check("I2C 写：地址字节 = 0xD0 (0x68<<1)", " 11 00 00 d0 " in sent, True)
check("I2C 写：寄存器字节 0x10", " 11 00 00 10 " in sent, True)
check("I2C 写：数据 AA BB 顺序正确", " 11 00 00 aa 80 00 01 22 00 87 " in sent, True)
check("I2C 写：结尾含 STOP(空闲→总线释放)",
      "80 00 03 80 00 03 80 00 03 80 01 03 80 01 03 80 01 03 80 03 03 80 03 03 80 03 03"
      in sent, True)
check("I2C 写：无 SMBus 字节计数（只发 addr/reg/data）", sent.count(" 11 00 00 "), 4)

i2c.read_regs(0x68, 0x10, 3)
sent_r = rec.drain().hex(" ")
check("I2C 读：读地址 = 0xD1", " 11 00 00 d1 " in sent_r, True)
check("I2C 读：读 3 次时钟输入 0x20", sent_r.count(" 20 00 00 "), 3)
check("I2C 读：末字节 NAK 用 0xFF", " 13 00 ff " in sent_r, True)

# ---------------------------------------------------------------------------
# I2C 双字节寄存器地址（reg_addr_bytes=2：offset 0-65535，reg 拆成高低两字节发送）
# ---------------------------------------------------------------------------
i2c2 = make(FtdiI2C)
rec = Recorder(b"\x00")
i2c2._write_raw = rec._write_raw
i2c2._read_raw = rec._read_raw
i2c2._wait_response = rec._wait_response
i2c2.reg_addr_bytes = 2

i2c2.write_regs(0x68, 0x1234, b"\xAA")
s = rec.drain().hex(" ")
check("I2C 2B 写：寄存器高字节 0x12 先发", " 11 00 00 12 " in s, True)
check("I2C 2B 写：寄存器低字节 0x34 后发", " 11 00 00 34 " in s, True)
check("I2C 2B 写：字节顺序高在前", s.index(" 11 00 00 12 ") < s.index(" 11 00 00 34 "), True)

n, data = i2c2.read_regs(0x68, 0x1234, 2)
s = rec.drain().hex(" ")
check("I2C 2B 读：写段含 0x12 0x34 两字节", " 11 00 00 12 " in s and " 11 00 00 34 " in s, True)
check("I2C 2B 读：返回 2 字节", (n, len(data)), (2, 2))

# 单/双字节地址范围校验在文末 expect_err 区统一验证

# ---------------------------------------------------------------------------
# SMBus：调试写必须带字节计数（SiT 芯片裸写会被丢弃，显示成功但寄存器不变）
# ---------------------------------------------------------------------------
smb = make(FtdiSmbus)
rec = Recorder()
smb._write_raw = rec._write_raw
smb._read_raw = rec._read_raw
smb._wait_response = rec._wait_response
smb.debug_write_regs(0x68, 0x10, b"\xAA\xBB")
s = rec.drain().hex(" ")
check("SMBus 调试写：寄存器 0x10", " 11 00 00 10 " in s, True)
check("SMBus 调试写：带字节计数 0x02", " 11 00 00 02 " in s, True)
check("SMBus 调试写：数据 AA BB 顺序", " 11 00 00 aa " in s and " 11 00 00 bb " in s, True)
check("SMBus 调试写：共 5 个字节(addr/reg/count/2 数据)", s.count(" 11 00 00 "), 5)

# ---------------------------------------------------------------------------
# SMBus：调试读必须走块读（先读 1 字节计数再读数据，否则首值=计数、后面错位）
# ---------------------------------------------------------------------------
smb2 = make(FtdiSmbus)
rec = Recorder(b"\x02")          # 每次 1 字节读都回 0x02 → 块长度=2
smb2._write_raw = rec._write_raw
smb2._read_raw = rec._read_raw
smb2._wait_response = rec._wait_response

cnt, data = smb2.debug_read_regs(0x68, 0x10, 2)
s = rec.drain().hex(" ")
check("SMBus 调试读：写地址 0xD0 + 读地址 0xD1",
      " 11 00 00 d0 " in s and " 11 00 00 d1 " in s, True)
check("SMBus 调试读：块读 = 1 计数 + 2 数据 = 3 次读时钟", s.count(" 20 00 00 "), 3)
check("SMBus 调试读：末字节 NAK", " 13 00 ff " in s, True)
check("SMBus 调试读：返回值已剥离计数字节", (cnt, len(data)), (2, 2))

# 2KB/EEPROM 长读保持原始顺序读：无计数字节，读 n 字节就是 n 次读时钟
cnt, data = smb2.debug_read_long(0x68, 0x00, 4)
s = rec.drain().hex(" ")
check("SMBus 长读：原始读 4 字节 = 4 次读时钟(无计数)", s.count(" 20 00 00 "), 4)
check("SMBus 长读：仍是写地址+读地址两段事务",
      " 11 00 00 d0 " in s and " 11 00 00 d1 " in s, True)

# ---------------------------------------------------------------------------
# SPI 四线制
# ---------------------------------------------------------------------------
spi = make(FtdiSpi)
spi.wires = 4
spi.dummy = True     # F3CW(RC38XXX)：丢弃首哑字节
rec = Recorder()
spi._write_raw = rec._write_raw
spi._read_raw = rec._read_raw

spi.write_regs(None, 0x10, b"\xAA\xBB")
s = rec.drain().hex(" ")
check("SPI4 写：CS 拉低 (0x80 00 0B)", s.startswith("80 00 0b"), True)
check("SPI4 写：0x11 输出 3 字节(长度=2) + addr0x10 + 数据", " 11 02 00 10 aa bb " in s, True)
check("SPI4 写：CS 拉高 (0x80 08 0B) 收尾", s.endswith("80 08 0b"), True)

n, data = spi.read_regs(None, 0x10, 2)
s = rec.drain().hex(" ")
check("SPI4 读：地址带读标志 0x90（长度=0）", " 11 00 00 90 " in s, True)
check("SPI4 读(F3CW)：0x20 输入 3 字节(长度=2，含哑字节)", " 20 02 00 87 " in s, True)
check("SPI4 读(F3CW)：丢弃哑字节后返回 2 字节", (n, len(data)), (2, 2))
check("SPI4 读：结束 CS 拉高", s.endswith("80 08 0b"), True)

# Others：无哑字节，直读 n 字节（长度=n-1）
spi_o = make(FtdiSpi)
spi_o.wires = 4
spi_o.dummy = False
rec = Recorder()
spi_o._write_raw = rec._write_raw
spi_o._read_raw = rec._read_raw
n, data = spi_o.read_regs(None, 0x10, 2)
s = rec.drain().hex(" ")
check("SPI4 读(Others)：0x20 输入 2 字节(长度=1，不含哑字节)", " 20 01 00 87 " in s, True)
check("SPI4 读(Others)：返回 2 字节不丢弃", (n, len(data)), (2, 2))
n, data = spi_o.read_regs(None, 0x10, 1)
s = rec.drain().hex(" ")
check("SPI4 读(Others, n=1)：0x20 输入 1 字节(长度=0)", " 20 00 00 87 " in s, True)

# ---------------------------------------------------------------------------
# SPI 三线制
# ---------------------------------------------------------------------------
spi3 = make(FtdiSpi)
spi3.wires = 3
rec = Recorder()
spi3._write_raw = rec._write_raw
spi3._read_raw = rec._read_raw

spi3.read_regs(None, 0x00, 1)
s = rec.drain().hex(" ")
check("SPI3 读：读取前把 DO 切成输入 (0x80 00 09)", " 80 00 09 " in s, True)
check("SPI3 读：读取后恢复输出 (0x80 00 0B)", " 80 00 09 20 01 00 87 80 00 0b " in s, True)

spi3.write_regs(None, 0x00, b"\x5A")
s = rec.drain().hex(" ")
check("SPI3 写：写阶段 DO 保持输出", s.startswith("80 00 0b 11 01 00 00 5a"), True)

# ---------------------------------------------------------------------------
# 参数校验
# ---------------------------------------------------------------------------
def expect_err(fn, label):
    try:
        fn()
        print("%-42s FAIL (未抛异常)" % label)
        failures.append(label)
    except FtdiError:
        print("%-42s OK" % label)


expect_err(lambda: spi.write_regs(None, 0x80, b"\x01"), "SPI 寄存器 >0x7F 拒绝")
expect_err(lambda: spi.read_regs(None, 0x00, 0), "SPI countx=0 拒绝")
expect_err(lambda: i2c.read_regs(0x80, 0x00, 1), "I2C 7 位地址越界拒绝")
expect_err(lambda: make(FtdiI2C).read_regs(0x68, 0x100, 1), "I2C 1B reg>0xFF 拒绝")
expect_err(lambda: i2c2.read_regs(0x68, 0x10000, 1), "I2C 2B reg>0xFFFF 拒绝")

# ---------------------------------------------------------------------------
# FT4222 I2C controller status 位判定（地址扫描误判回归）
#
# 实测（FT4222 + 4.7k 上拉，0x68 有器件）：
#   复位后空闲     -> 0x20 (IDLE)
#   普通无应答地址 -> 0x26 (IDLE + ERROR + ADDR_NACK)   读回 0xFF
#   有器件应答     -> 0x20 (IDLE)                        读到真实数据
# 修复前把 ERROR(0x02) 当成物理层卡死，扫描在 0x03 就抛异常中断 -> 一个地址都扫不到。
# ---------------------------------------------------------------------------
check("FT4222 0x20 空闲/应答 => 非物理故障", ft4222_bus_error(FT4222_I2C_IDLE), False)
check("FT4222 0x26 ERROR+ADDR_NACK => 普通NACK非故障",
      ft4222_bus_error(FT4222_I2C_IDLE | FT4222_I2C_ERROR | FT4222_I2C_ADDR_NACK), False)
check("FT4222 0x2E ERROR+ADDR_NACK+DATA_NACK => 非故障",
      ft4222_bus_error(FT4222_I2C_IDLE | FT4222_I2C_ERROR |
                       FT4222_I2C_ADDR_NACK | FT4222_I2C_DATA_NACK), False)
check("FT4222 ERROR+DATA_NACK => 非物理故障",
      ft4222_bus_error(FT4222_I2C_ERROR | FT4222_I2C_DATA_NACK), False)
check("FT4222 纯 ERROR(0x02) => 物理故障", ft4222_bus_error(FT4222_I2C_ERROR), True)
check("FT4222 IDLE+ERROR(0x22) 无NACK => 物理故障",
      ft4222_bus_error(FT4222_I2C_IDLE | FT4222_I2C_ERROR), True)
check("FT4222 status=0x00 => 非故障", ft4222_bus_error(0x00), False)

# ---------------------------------------------------------------------------
# PC 侧驱动诊断（换电脑后 FT_Open status=3 被误报成「查上拉」的回归）
# ---------------------------------------------------------------------------
check("D2XX status=0 => FT_OK", ft_status_text(0), "FT_OK")
check("D2XX status=2 => FT_DEVICE_NOT_FOUND", ft_status_text(2), "FT_DEVICE_NOT_FOUND")
check("D2XX status=3 => FT_DEVICE_NOT_OPENED", ft_status_text(3), "FT_DEVICE_NOT_OPENED")
check("D2XX 未知状态码可读", ft_status_text(99), "FT_UNKNOWN_STATUS_99")
check("FT4222H 描述含 FT4222 => 识别", is_ft4222_device("FT4222H Interface A"), True)
check("描述被VCP改写但PID=601C => 仍识别",
      is_ft4222_device("USB Serial Converter A", 0x0403601C), True)
check("老 FT4222 PID=601B => 识别",
      is_ft4222_device("USB Serial Converter A", 0x0403601B), True)
check("FT2232H PID=6010 => 不误判",
      is_ft4222_device("USB Serial Converter A", 0x04036010), False)
check("FT232H PID=6014 => 不误判",
      is_ft4222_device("USB Serial Converter", 0x04036014), False)
check("PID 集合为 601B/601C", FT4222_PIDS, (0x601B, 0x601C))
check("驱动提示含 VCP 处理", "Load VCP" in D2XX_OPEN_HINT, True)
check("驱动提示含 CDM 版本", "2.12.36.4" in D2XX_OPEN_HINT, True)
check("驱动提示明确非接线问题",
      "NOT a chip, wiring or pull-up issue" in D2XX_OPEN_HINT, True)
check("驱动已装时优先提示查占用/重插拔，而非再装驱动",
      D2XX_OPEN_HINT.index("Task Manager") < D2XX_OPEN_HINT.index("install the FTDI"), True)
check("驱动提示含重新枚举说明", "re-enumerates" in D2XX_OPEN_HINT, True)

# 模拟新电脑上 VCP 驱动把描述写成 "USB Serial Converter A"，但 PID 仍是 601C。
# 修复前只靠描述字符串判断，会误走 MPSSE 后端并最终 FT_Open 失败。
import ctypes
import struct
from unittest import mock
import ftdi_smbus as _fs


class _FakeD2xx:
    def FT_CreateDeviceInfoList(self, pnum):
        pnum._obj.value = 1
        return 0

    def FT_GetDeviceInfoList(self, buf, pnum):
        node = struct.pack('<IIII', 0x1, 11, 0x0403601C, 0x1234)
        node += b'FT9XYZ\x00'.ljust(16, b'\x00')
        node += b'USB Serial Converter A\x00'.ljust(64, b'\x00')
        node += b'\x00' * 8
        ctypes.memmove(buf, node, len(node))
        return 0


with mock.patch.object(_fs, 'load_d2xx_dll',
                       return_value=(_FakeD2xx(), 'FAKE ftd2xx.dll')):
    _devs, _lines = _fs.d2xx_preflight()
check("preflight 枚举到 1 个接口", len(_devs), 1)
check("preflight 描述被改写仍按PID认出FT4222H",
      _fs.is_ft4222_device(_devs[0][2], _devs[0][5]), True)
check("preflight 打印 VID:PID", any('0403:601C' in l for l in _lines), True)
check("preflight 标记 ALREADY OPEN", any('ALREADY OPEN' in l for l in _lines), True)
check("preflight 不再提示走 MPSSE 后端",
      not any('MPSSE backend' in l for l in _lines), True)


# 现场回归：装了 CDM 但设备没重新枚举 —— D2XX 列出 1 个接口，然而
# VID:PID 全 0、描述/S/N 全空、Flags=1 (ALREADY OPEN)、FT_Open status=3。
# 修复前会武断地认定「不是 FT4222」并走 MPSSE 后端，还让用户再去装驱动。
class _FakeD2xxBlank:
    def FT_CreateDeviceInfoList(self, pnum):
        pnum._obj.value = 1
        return 0

    def FT_GetDeviceInfoList(self, buf, pnum):
        node = struct.pack('<IIII', 0x1, 3, 0x00000000, 0x00000000)
        node += b'\x00' * 16
        node += b'\x00' * 64
        node += b'\x00' * 8
        ctypes.memmove(buf, node, len(node))
        return 0


with mock.patch.object(_fs, 'load_d2xx_dll',
                       return_value=(_FakeD2xxBlank(), 'FAKE ftd2xx.dll')):
    _bdevs, _blines = _fs.d2xx_preflight()
check("blank 场景仍枚举到 1 个接口", len(_bdevs), 1)
check("blank 场景打印 VID:PID 0000:0000",
      any('0000:0000' in l for l in _blines), True)
check("blank 场景点名 ALREADY OPEN",
      any('ALREADY OPEN' in l and 'holding the adapter' in l for l in _blines), True)
check("blank 场景提示重新插拔重新枚举",
      any('replug into a DIFFERENT USB port' in l for l in _blines), True)
check("blank 场景承认设备类型未知",
      any('device type UNKNOWN' in l for l in _blines), True)
check("blank 场景不再武断走 MPSSE 后端",
      not any('MPSSE backend' in l for l in _blines), True)

# ---------------------------------------------------------------------------
# 首次运行自动安装 FTDI D2XX 驱动（离线逻辑回归，不真的改系统）
# ---------------------------------------------------------------------------
import tempfile
import driver_setup as _ds

check("驱动包 INF/CAT 随源码齐全", _ds.driver_files_present(), True)
check("INF 文件名正确", os.path.basename(_ds.inf_path()), "ftdibus.inf")
check("pnputil 参数含 /add-driver", "/add-driver" in _ds.pnputil_args(), True)
check("pnputil 参数含 /install", "/install" in _ds.pnputil_args(), True)
check("pnputil 参数指向 INF", _ds.inf_path() in _ds.pnputil_args(), True)
check("驱动包不含 VCP 的 ftdiport.inf",
      os.path.isfile(os.path.join(_ds.driver_dir(), "ftdiport.inf")), False)
_inf_txt = open(_ds.inf_path(), encoding="utf-8-sig", errors="replace").read()
check("INF 覆盖 FT4222H (PID 601C)", "601C" in _inf_txt.upper(), True)
check("INF 为 WHQL 签名包", "CatalogFile=ftdibus.cat" in _inf_txt, True)

# 已装驱动时必须完全跳过，绝不重复弹 UAC / 重复调用 pnputil
with mock.patch.object(_ds, "is_driver_installed", return_value=True), \
     mock.patch.object(_ds, "_run_direct") as _direct, \
     mock.patch.object(_ds, "_run_elevated") as _elev:
    _ok, _msg = _ds.install_driver()
check("已装驱动 -> 直接返回成功", (_ok, _msg), (True, "already-installed"))
check("已装驱动 -> 不调用 pnputil", (_direct.called, _elev.called), (False, False))

# 驱动文件缺失时明确报错，且不提权
with mock.patch.object(_ds, "is_driver_installed", return_value=False), \
     mock.patch.object(_ds, "driver_files_present", return_value=False), \
     mock.patch.object(_ds, "_run_elevated") as _elev2:
    _ok2, _msg2 = _ds.install_driver()
check("驱动文件缺失 -> 返回失败", _ok2, False)
check("驱动文件缺失 -> 不提权", _elev2.called, False)

# is_driver_installed 只取决于 ftdibus.sys 是否存在
_fd, _tmpf = tempfile.mkstemp()
os.close(_fd)
try:
    with mock.patch.object(_ds, "bus_driver_path", return_value=_tmpf):
        check("ftdibus.sys 存在 -> 判定已装", _ds.is_driver_installed(), True)
    os.remove(_tmpf)
    with mock.patch.object(_ds, "bus_driver_path", return_value=_tmpf):
        check("ftdibus.sys 不存在 -> 判定未装", _ds.is_driver_installed(), False)
finally:
    if os.path.exists(_tmpf):
        os.remove(_tmpf)

# ---------------------------------------------------------------------------
# I2C 顺序长读：按 256 字节页分段重发绝对偏移，避免 0x100 处回卷重复
# ---------------------------------------------------------------------------
from ftdi_smbus import (plan_i2c_read, REG_ADDR_1BYTE, REG_ADDR_2BYTE,
                        Ft4222I2C)

check("plan: 1 字节地址保持单段（旧行为）",
      plan_i2c_read(0, 2048, REG_ADDR_1BYTE), [(0, 2048)])
check("plan: 2 字节短读不跨页仍是单段",
      plan_i2c_read(0x10, 16, REG_ADDR_2BYTE), [(0x10, 16)])
check("plan: 2 字节 2K 读切成 8 段",
      plan_i2c_read(0, 2048, REG_ADDR_2BYTE),
      [(i * 256, 256) for i in range(8)])
check("plan: 非页对齐起始按边界切段",
      plan_i2c_read(0x10, 300, REG_ADDR_2BYTE), [(0x10, 240), (0x100, 60)])
check("plan: 跨 0xFF/0x100 边界切成两段",
      plan_i2c_read(0xFF, 2, REG_ADDR_2BYTE), [(0xFF, 1), (0x100, 1)])
expect_err(lambda: plan_i2c_read(0xFFF0, 2048, REG_ADDR_2BYTE),
           "plan: 超出 0xFFFF 拒绝")

# MPSSE：真实指令流验证每段都重新下发寄存器地址
_i3 = make(FtdiI2C)
_i3.reg_addr_bytes = REG_ADDR_2BYTE
_r3 = Recorder(b"\x00")
_i3._write_raw = _r3._write_raw
_i3._read_raw = _r3._read_raw
_i3._wait_response = _r3._wait_response
_i3.read_regs(0x68, 0x00FE, 4)
_s3 = _r3.drain().hex(" ")
check("MPSSE 跨页长读：写地址事务出现 2 次", _s3.count(" 11 00 00 d0 "), 2)
check("MPSSE 跨页长读：第一段地址 0x00 0xFE", " 11 00 00 fe " in _s3, True)
check("MPSSE 跨页长读：第二段重发 0x01 0x00", " 11 00 00 01 " in _s3, True)

# MPSSE：分段调度 + 数据拼接（0x100 之后是新数据，不是开头副本）
_b = make(FtdiI2C)
_b.reg_addr_bytes = REG_ADDR_2BYTE
_calls = []


def _fake_once(addr, reg, n):
    _calls.append((reg, n))
    return n, bytes([((reg >> 8) ^ reg) & 0xFF]) * n


_b._read_once = _fake_once
_n, _d = _b.read_regs(0x68, 0, 2048)
check("MPSSE 2K 读：分 8 段", len(_calls), 8)
check("MPSSE 2K 读：首段 0x0000 起 256 字节", _calls[0], (0, 256))
check("MPSSE 2K 读：末段 0x0700 起 256 字节", _calls[-1], (1792, 256))
check("MPSSE 2K 读：返回完整 2048 字节", (_n, len(_d)), (2048, 2048))
check("MPSSE 2K 读：0x100 之后是新数据而非回卷副本",
      [_d[0], _d[256], _d[512], _d[2047]], [0x00, 0x01, 0x02, 0x07])
check("MPSSE 2K 读：read_segments 供 UI 显示", len(_b.read_segments), 8)

_b1 = make(FtdiI2C)          # 默认 1 字节地址
_calls1 = []
_b1._read_once = lambda a, r, n: (_calls1.append((r, n)) or (n, b"\x00" * n))
_b1.read_regs(0x68, 0, 2048)
check("MPSSE 1 字节模式：仍单段（地址空间只有 256）", len(_calls1), 1)

# FT4222：每段重新写寄存器地址，数据按页拼接
_b2 = make(Ft4222I2C)
_b2.reg_addr_bytes = REG_ADDR_2BYTE
_w = []
_b2._write = lambda a, d: (_w.append(bytes(d)) or True)
_b2._read = lambda a, n: (True, bytes([len(_w) - 1]) * n)
_n2, _d2 = _b2.read_regs(0x68, 0, 2048)
check("FT4222 2K 读：重发 8 次地址", len(_w), 8)
check("FT4222 2K 读：首段地址 00 00", _w[0], b"\x00\x00")
check("FT4222 2K 读：第二页地址 01 00", _w[1], b"\x01\x00")
check("FT4222 2K 读：末页地址 07 00", _w[-1], b"\x07\x00")
check("FT4222 2K 读：拼接后 0x100 起是新数据",
      [_d2[0], _d2[256], _d2[2047]], [0x00, 0x01, 0x07])
check("FT4222 2K 读：返回完整 2048 字节", (_n2, len(_d2)), (2048, 2048))

print("\n%s" % ("ALL PASS" if not failures else "FAILURES: %s" % failures))
sys.exit(1 if failures else 0)
