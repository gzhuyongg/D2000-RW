# -*- coding: utf-8 -*-
"""把 ftdi_smbus.py 中用户可见的中文报错/日志字符串批量替换为英文。"""
import io
import sys

PATH = r"C:\Users\nw3idt\WorkBuddy\2026-11-05-15-11-46\D2000-RW\ftdi_smbus.py"

REPL = [
    # 通用
    ('"芯片地址越界：0x%02X（应为 7 位地址）" % addr7',
     '"Chip address out of range: 0x%02X (7-bit expected)" % addr7'),
    ('"寄存器地址越界：0x%02X" % reg',
     '"Register address out of range: 0x%02X" % reg'),
    ('"写入数据为空"', '"Write data is empty"'),
    ('"设备 NACK（%s 无应答）。芯片地址 0x%02X 可能不对，或芯片未上电。"',
     '"Device NACK (%s not acked). Chip address 0x%02X may be wrong, or chip not powered."'),
    ('"设备 NACK（数据字节 %d 无应答）" % i',
     '"Device NACK (data byte %d not acked)" % i'),
    ('"设备 NACK（芯片地址 0x%02X 无应答）。地址可能不对，或芯片未上电。" % addr7',
     '"Device NACK (chip address 0x%02X not acked). Address may be wrong, or chip not powered." % addr7'),
    ('"设备 NACK（芯片地址 0x%02X 无应答）。地址可能不对，或芯片未上电。" % addr7,',
     '"Device NACK (chip address 0x%02X not acked). Address may be wrong, or chip not powered." % addr7,'),
    ('"设备 NACK（寄存器地址 0x%02X 无应答）" % reg',
     '"Device NACK (register address 0x%02X not acked)" % reg'),
    ('"设备 NACK（读地址无应答），地址 0x%02X" % addr7',
     '"Device NACK (read address not acked), address 0x%02X" % addr7'),
    ('"读取数量应在 1~4096 之间，当前 %d" % n',
     '"Read count must be 1-4096, got %d" % n'),
    ('"地址越界：0x%02X" % addr7',
     '"Address out of range: 0x%02X" % addr7'),
    ('"寄存器值越界：0x%X" % b',
     '"Register value out of range: 0x%X" % b'),
    ('"一次写入不能超过 255 字节（字节计数为单字节）"',
     '"Cannot write more than 255 bytes at once (single-byte count)"'),
    ('"芯片回送的字节计数异常：0x%02X（%d）" % (count, count)',
     '"Invalid byte count from chip: 0x%02X (%d)" % (count, count)'),
    ('names = ["芯片地址", "寄存器地址", "字节计数"]',
     'names = ["chip address", "register address", "byte count"]'),
    ('("芯片地址" if i == 0 else "寄存器地址", addr7)',
     '("chip address" if i == 0 else "register address", addr7)'),
    # 连接/初始化
    ('"未检测到 FTDI USB 设备，请检查适配器连接。"',
     '"No FTDI USB device detected. Check the adapter connection."'),
    ('"设备序号 %d 超出范围（共 %d 台）" % (device_index, len(devices))',
     '"Device index %d out of range (%d devices)" % (device_index, len(devices))'),
    ('"--- 第二轮重试 ---"', '"--- retry round 2 ---"'),
    ('"[接口%d] %s：地址 0x%02X 应答正常，使用此通道"',
     '"[Ifc %d] %s: address 0x%02X acked, using this channel"'),
    ('"[接口%d] %s：MPSSE 正常，但地址 0x%02X 无应答"',
     '"[Ifc %d] %s: MPSSE ok, but address 0x%02X not acked"'),
    ('"[接口%d] %s：%s" % (di, desc, e)',
     '"[Ifc %d] %s: %s" % (di, desc, e)'),
    ('"所有 FTDI 接口初始化失败：\\n"', '"All FTDI interfaces failed to initialize:\\n"'),
    ('"FT_Open 失败，status=%d" % st', '"FT_Open failed, status=%d" % st'),
    ('"FT_CreateDeviceInfoList 失败，status=%d" % st',
     '"FT_CreateDeviceInfoList failed, status=%d" % st'),
    ('"FT_GetDeviceInfoList 失败，status=%d" % st',
     '"FT_GetDeviceInfoList failed, status=%d" % st'),
    ('"FT_Write 失败，status=%d" % st', '"FT_Write failed, status=%d" % st'),
    ('"FT_Write 写入不完整（%d/%d）" % (written.value, len(data))',
     '"FT_Write incomplete (%d/%d)" % (written.value, len(data))'),
    ('"读取 MPSSE 响应超时（期望 %d 字节，实得 %d）" % (want, len(buf))',
     '"MPSSE response timeout (expected %d bytes, got %d)" % (want, len(buf))'),
    ('"读取数据超时（从机未响应时钟）"', '"Data read timeout (slave not clocking)"'),
    ('last_err = "无响应"', 'last_err = "no response"'),
    ('last_err = "应答异常: %s" % resp.hex(" ")',
     'last_err = "bad response: %s" % resp.hex(" ")'),
    ('"MPSSE 同步失败（%s），重试 5 次未成功。"\n                        "设备可能不支持 MPSSE，或为兼容性较差的克隆芯片。"',
     '"MPSSE sync failed (%s) after 5 retries. "\n                        "Device may not support MPSSE, or is a low-compatibility clone."'),
    ('"找不到可用的 ftd2xx.dll（%s）。\\n"\n        "请将 FTDI 的 ftd2xx.dll 放到本程序同目录，或安装 FTDI D2XX 驱动。" % last_err',
     '"No usable ftd2xx.dll found (%s).\\n"\n        "Place FTDI\'s ftd2xx.dll next to this program, or install the FTDI D2XX driver." % last_err'),
    # SPI
    ('"SPI 寄存器地址应在 0x00~0x7F（最高位用于读写标志），当前 0x%02X" % reg',
     '"SPI register address must be 0x00-0x7F (MSB is the R/W flag), got 0x%02X" % reg'),
    ('"一次写入不能超过 1024 字节"', '"Cannot write more than 1024 bytes at once"'),
    ('"读取数量应在 1~1024 之间，当前 %d" % n',
     '"Read count must be 1-1024, got %d" % n'),
    ('"[接口%d] %s：SPI 读取到有效数据，使用此通道" % (di, desc)',
     '"[Ifc %d] %s: valid SPI data, using this channel" % (di, desc)'),
    ('"[接口%d] %s：MPSSE 正常，但 MISO 无有效数据（全 FF/00）" % (di, desc)',
     '"[Ifc %d] %s: MPSSE ok, but MISO has no valid data (all FF/00)" % (di, desc)'),
    ('"未知的总线类型：%s" % mode', '"Unknown bus type: %s" % mode'),
    # __main__ 输出
    ('"D2XX 加载自:", src', '"D2XX loaded from:", src'),
    ('"未检测到 FTDI 设备"', '"No FTDI device detected"'),
    ('"错误:", e', '"Error:", e'),
]

with io.open(PATH, "r", encoding="utf-8") as f:
    src = f.read()

missing = []
for old, new in REPL:
    if old == new:
        continue
    n = src.count(old)
    if n == 0:
        missing.append(old)
    else:
        src = src.replace(old, new)

with io.open(PATH, "w", encoding="utf-8") as f:
    f.write(src)

print("replacements applied: %d" % (len(REPL) - len(missing)))
if missing:
    print("NOT FOUND (%d):" % len(missing))
    for m in missing:
        print("  " + m)
sys.exit(1 if missing else 0)
