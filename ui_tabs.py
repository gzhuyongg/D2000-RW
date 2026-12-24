# -*- coding: utf-8 -*-
"""渲染双标签页界面的截图（Normal operation / Debug mode）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication
from main import MainWindow

app = QApplication([])
win = MainWindow()
win.show()
app.processEvents()

base = os.path.dirname(os.path.abspath(__file__))
# Normal operation 标签页
win.tabs.setCurrentIndex(0)
app.processEvents()
win.grab().save(os.path.join(base, "ui_tabs_normal.png"))
# Debug mode 标签页
win.tabs.setCurrentIndex(1)
app.processEvents()
win.grab().save(os.path.join(base, "ui_tabs_debug.png"))
win.close()
print("done")
