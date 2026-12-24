# -*- coding: utf-8 -*-
"""真实桌面模式渲染窗口并截图（截图后自动关闭窗口）。"""
import os, sys, time
base = os.path.dirname(os.path.abspath(__file__))
os.environ["PATH"] = base + os.pathsep + os.path.join(base, ".venv", "Lib", "site-packages", "ft4222") + os.pathsep + os.environ.get("PATH", "")
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QTimer
import main as m
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(m.APP_QSS)
w = m.MainWindow(); w.resize(960, 844); w.show()
app.processEvents()
out = os.path.join(base, "ui_new_theme_real.png")
w.grab().save(out)
print("saved:", out)
QTimer.singleShot(300, app.quit)
sys.exit(app.exec_())
