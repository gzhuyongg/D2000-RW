# -*- coding: utf-8 -*-
"""v18 微调：
1) 按钮字体 11/12pt -> 10pt，并加宽 Debug 页 Up/Down/Delete 防截断；
2) Chip_SEL: Others -> Normal PLL 并设为默认；F3CW 保持"去除 dummy byte"逻辑不变；
3) Debug Delay 输入框默认提示改为 "100 ms"。
只改 UI 呈现，dummy 判定逻辑（== CHIP_F3CW）保持不变。已备份 main.py.bak_v18。
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = os.path.join(HERE, "main.py")
with open(MAIN, "r", encoding="utf-8") as f:
    src = f.read()
orig = src

def rep(old, new, label, count=None):
    global src
    n = src.count(old)
    if n == 0:
        print("ERROR: not found ->", label, file=sys.stderr); sys.exit(1)
    if count is not None and n != count:
        print("ERROR: %s expected %d found %d" % (label, count, n), file=sys.stderr); sys.exit(1)
    src = src.replace(old, new)
    print("OK:", label, "(x%d)" % n)

# ---- 1) 按钮字体放小 ----
rep("fbtn = QFont(); fbtn.setPointSize(11); fbtn.setBold(True)",
    "fbtn = QFont(); fbtn.setPointSize(10); fbtn.setBold(True)",
    "顶部按钮字体 11->10", count=1)
rep("fbtn = QFont(); fbtn.setPointSize(12); fbtn.setBold(True)",
    "fbtn = QFont(); fbtn.setPointSize(10); fbtn.setBold(True)",
    "操作区按钮字体 12->10", count=2)
# 加宽易截断的按钮
rep('btn_down.setObjectName("btnSecondary"); btn_down.setFixedWidth(64)',
    'btn_down.setObjectName("btnSecondary"); btn_down.setFixedWidth(70)',
    "Down 按钮加宽", count=1)
rep('btn_del.setObjectName("btnSecondary"); btn_del.setFixedWidth(78)',
    'btn_del.setObjectName("btnSecondary"); btn_del.setFixedWidth(84)',
    "Delete 按钮加宽", count=1)

# ---- 2) Chip_SEL: Others -> Normal PLL（默认），F3CW 保持 discard dummy ----
rep('CHIP_OTHERS = "Others"',
    'CHIP_NORMAL_PLL = "Normal PLL"',
    "Others 常量改名 Normal PLL", count=1)
rep('self.cb_chip.addItems([CHIP_F3CW, CHIP_OTHERS])',
    'self.cb_chip.addItems([CHIP_NORMAL_PLL, CHIP_F3CW])',
    "下拉顺序：Normal PLL 默认在前", count=1)
rep('"Others: ordinary SPI chips without dummy byte, reads are taken as-is")',
    '"Normal PLL: ordinary PLL chips without dummy byte, reads are taken as-is")',
    "tooltip 文案", count=1)
rep("self.spi_dummy = True          # SPI 读取是否丢弃首哑字节（由芯片选择决定）",
    "self.spi_dummy = False         # SPI 读取是否丢弃首哑字节（Normal PLL=不丢弃；F3CW=丢弃）",
    "spi_dummy 初始值随默认芯片", count=1)
# dummy 判定保持 == CHIP_F3CW，不动 F3CW 常量。

# ---- 3) Debug Delay 默认提示 ----
rep('e_dm = field("100", 96)',
    'e_dm = field("100 ms", 96)',
    "Delay 默认提示 100 ms", count=1)

if src == orig:
    print("no change"); sys.exit(0)
with open(MAIN, "w", encoding="utf-8") as f:
    f.write(src)
print("v18 patch applied OK")
