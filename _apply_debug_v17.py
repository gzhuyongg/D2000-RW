# -*- coding: utf-8 -*-
"""v17 Debug 页右侧命令构建器美化：包进 QGroupBox 卡片 + 对齐输入 + 底部说明。
只改视觉布局，不碰任何信号/数据逻辑（p 字典键保持不变）。已备份 main.py.bak_layout。
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = os.path.join(HERE, "main.py")
with open(MAIN, "r", encoding="utf-8") as f:
    src = f.read()
orig = src

old = '''        # ---- 右列：Write / Read / Delay 命令构建 ----
        vb_right = QVBoxLayout()

        def field(ph, w):
            e = QLineEdit(); e.setFont(f12); e.setPlaceholderText(ph)
            e.setFixedWidth(w)
            return e

        def add_row(label, fields, on_add):
            hb = QHBoxLayout()
            lb = QLabel(label); lb.setFont(flb)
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

        e_wo = field("Offset Add", 90)
        e_wc = field("CountX", 70)
        e_wv = field("Value Hex", 150)
        add_row("Write", [e_wo, e_wc, e_wv],
                lambda: self.on_dbg_add_write(p))

        e_ro = field("Offset Add", 90)
        e_rc = field("CountX", 70)
        add_row("Read", [e_ro, e_rc],
                lambda: self.on_dbg_add_read(p))

        e_dm = field("...ms", 110)
        add_row("Delay", [e_dm],
                lambda: self.on_dbg_add_delay(p))

        vb_right.addStretch(1)
        root.addLayout(vb_right, 5)'''

new = '''        # ---- 右列：Write / Read / Delay 命令构建（卡片化） ----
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

        e_dm = field("100", 96)
        add_row("Delay", "#D97706", [e_dm],
                lambda: self.on_dbg_add_delay(p))

        tip = QLabel("提示：命令按列表顺序执行；拖动或使用 Up/Down 调整顺序，\\n"
                     "选中后按 Delete 键删除。执行前请先连接设备。")
        tip.setFont(self.f10)
        tip.setStyleSheet("color:#64748B; padding-top:10px;")
        tip.setWordWrap(True)
        vb_right.addStretch(1)
        vb_right.addWidget(tip)
        root.addWidget(gb_build, 5)'''

if old not in src:
    print("ERROR: debug right-column block not found", file=sys.stderr)
    sys.exit(1)
src = src.replace(old, new, 1)
if src == orig:
    print("no change"); sys.exit(0)
with open(MAIN, "w", encoding="utf-8") as f:
    f.write(src)
print("debug page patched OK")
