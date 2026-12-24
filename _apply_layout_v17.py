# -*- coding: utf-8 -*-
"""v17 布局补丁：
1) Normal 页 Write/Read 由上下堆叠改为左右并排（1:1）；
2) 标题栏 logo 换为官方高清红色 Si 图标（sitime_icon_2x.png -> sitime_logo.png）。
只改布局与资源，不碰任何业务逻辑。已备份 main.py.bak_layout / sitime_logo.png.bak。
"""
import os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = os.path.join(HERE, "main.py")

with open(MAIN, "r", encoding="utf-8") as f:
    src = f.read()

orig = src

# ---- 1) Normal 页：Write/Read 并排 ----
# 原：countx 后 root.addWidget(gb_wt) ... root.addWidget(gb_rd)
# 新：创建 op_row = QHBoxLayout，gb_wt / gb_rd 加入其中，root.addLayout(op_row)
old1 = """        root.addWidget(gb_wt)
        p.update(wt_reg=ed_wt_reg, wt_val=ed_wt_val, write=btn_write,
                 log_write=log_write, wt_clear=btn_wt_clear)"""
new1 = """        # v17: 暂存写入区，稍后与读取区左右并排
        p.update(wt_reg=ed_wt_reg, wt_val=ed_wt_val, write=btn_write,
                 log_write=log_write, wt_clear=btn_wt_clear)"""
if old1 not in src:
    print("ERROR: write anchor not found", file=sys.stderr); sys.exit(1)
src = src.replace(old1, new1, 1)

old2 = """        root.addWidget(gb_rd)
        p.update(rd_reg=ed_rd_reg, read=btn_read, read_all=btn_read_all,
                 log_read=log_read, rd_clear=btn_rd_clear)"""
new2 = """        # v17: Write / Read 左右并排（等宽）
        op_row = QHBoxLayout()
        op_row.addWidget(gb_wt, 1)
        op_row.addWidget(gb_rd, 1)
        root.addLayout(op_row, 1)
        p.update(rd_reg=ed_rd_reg, read=btn_read, read_all=btn_read_all,
                 log_read=log_read, rd_clear=btn_rd_clear)"""
if old2 not in src:
    print("ERROR: read anchor not found", file=sys.stderr); sys.exit(1)
src = src.replace(old2, new2, 1)

# ---- 2) logo 资源：标题栏用更高分辨率（make_title_logo 默认高度 26 -> 用 2x 图） ----
# 直接把高清 PNG 覆盖 sitime_logo.png（见下方文件操作），代码无需改动。

# ---- 3) Debug 页：左右分栏比例微调，使命令区更舒展 ----
src = src.replace("root.addLayout(vb_left, 5)", "root.addLayout(vb_left, 6)", 1)
src = src.replace("root.addLayout(vb_right, 4)", "root.addLayout(vb_right, 5)", 1)

if src == orig:
    print("no change"); sys.exit(0)

with open(MAIN, "w", encoding="utf-8") as f:
    f.write(src)
print("main.py layout patched OK")

# ---- logo 替换：官方高清 2x PNG -> sitime_logo.png ----
src_logo = os.path.join(HERE, "sitime_icon_2x.png")
dst_logo = os.path.join(HERE, "sitime_logo.png")
if not os.path.exists(src_logo):
    print("ERROR:高清 logo 不存在:", src_logo, file=sys.stderr); sys.exit(1)
shutil.copy2(src_logo, dst_logo)
print("logo replaced OK:", dst_logo)
