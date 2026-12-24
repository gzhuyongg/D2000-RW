# -*- coding: utf-8 -*-
"""真实桌面模式：切到 Debug 页，填充示例命令后截图。"""
import os, sys
base = os.path.dirname(os.path.abspath(__file__))
os.environ["PATH"] = base + os.pathsep + os.path.join(base, ".venv", "Lib", "site-packages", "ft4222") + os.pathsep + os.environ.get("PATH", "")
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtCore import Qt
import main as m
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(m.APP_QSS)
w = m.MainWindow(); w.resize(960, 760)
w.tabs.setCurrentIndex(1)   # Debug mode
# 填充示例命令，模拟真实使用场景
p = w.pages_debug
for txt, data in [
    ("Write  offset=0  count=2  values=0x08 0xFF", ("write", 0, bytes([0x08, 0xFF]))),
    ("Read   offset=8  count=4", ("read", 8, 4)),
    ("Delay  100 ms", ("delay", 100)),
    ("Read   offset=16  count=1", ("read", 16, 1)),
]:
    w._dbg_add_cmd(p, data)
w.show(); app.processEvents()
out = os.path.join(base, "ui_debug_v17.png")
w.grab().save(out)
print("saved:", out)
QTimer.singleShot(300, app.quit)
sys.exit(app.exec_())
