# -*- coding: utf-8 -*-
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
base = os.path.dirname(os.path.abspath(__file__))
os.environ["PATH"] = base + os.pathsep + os.path.join(base, ".venv", "Lib", "site-packages", "ft4222") + os.pathsep + os.environ.get("PATH", "")
from PyQt5.QtWidgets import QApplication
import main as m
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(m.APP_QSS)
w = m.MainWindow(); w.resize(960, 844); w.show(); app.processEvents()
out = os.path.join(base, "ui_new_theme_preview.png")
w.grab().save(out)
print("saved:", out)
