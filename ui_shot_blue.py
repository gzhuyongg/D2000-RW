# -*- coding: utf-8 -*-
"""截图（Windows 原生渲染，窗口不显示）：验证蓝色主题效果。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication
from main import MainWindow, APP_QSS

base = os.path.dirname(os.path.abspath(__file__))
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(APP_QSS)

win = MainWindow()
win.resize(920, 844)
app.processEvents()
win.grab().save(os.path.join(base, "ui_blue_normal.png"))

win.tabs.setCurrentIndex(1)
app.processEvents()
win.grab().save(os.path.join(base, "ui_blue_debug.png"))

win.tabs.setCurrentIndex(0)
win.cb_conn.setCurrentText("SPI")
app.processEvents()
win.grab().save(os.path.join(base, "ui_blue_spi.png"))

print("saved 3 pngs")
win.close()
