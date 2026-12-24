# -*- coding: utf-8 -*-
"""离屏渲染主窗口并保存截图，用于界面比对。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication
from main import MainWindow

app = QApplication([])
win = MainWindow()
win.show()
app.processEvents()

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui_shot.png")
win.grab().save(out)
print("saved:", out, os.path.getsize(out))
win.close()
