# -*- coding: utf-8 -*-
"""渲染三种连接方式下的界面截图，便于比对。"""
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
for mode in ("SMBus", "I2C", "SPI"):
    win.cb_conn.setCurrentText(mode)
    app.processEvents()
    out = os.path.join(base, "ui_%s.png" % mode)
    win.grab().save(out)
    print(mode, "->", out, os.path.getsize(out))
win.close()
