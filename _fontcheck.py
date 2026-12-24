# -*- coding: utf-8 -*-
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QFontDatabase
app = QApplication([])
f = QFontDatabase()
fams = f.families()
print("font families count (offscreen):", len(fams))
print("sample:", fams[:8])
