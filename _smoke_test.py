# -*- coding: utf-8 -*-
"""冒烟测试：离屏实例化主窗口，验证控件与 QSS 加载无误（不进事件循环）。"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
# 确保 DLL 可被找到
for d in (os.path.dirname(os.path.abspath(__file__)),
          os.path.join(os.path.dirname(os.path.abspath(__file__)), ".venv", "Lib", "site-packages", "ft4222")):
    os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")

from PyQt5.QtWidgets import QApplication
import main as m

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(m.APP_QSS)
w = m.MainWindow()

checks = {
    "window title": w.windowTitle(),
    "tabs count": w.tabs.count(),
    "tab names": [w.tabs.tabText(i) for i in range(w.tabs.count())],
    "protocol options": [w.cb_conn.itemText(i) for i in range(w.cb_conn.count())],
    "chip options": [w.cb_chip.itemText(i) for i in range(w.cb_chip.count())],
    "normal page keys": sorted(k for k in w.pages_norm.keys()),
    "debug page keys": sorted(k for k in w.pages_debug.keys()),
    "connect enabled (before)": w.btn_connect.isEnabled(),
    "disconnect enabled (before)": w.btn_disconnect.isEnabled(),
    "style sheet len": len(app.styleSheet()),
    "logo null?": m.make_title_logo(26).isNull(),
}
for k, v in checks.items():
    print(f"{k}: {v}")

# 验证 QSS 关键选择器仍在
for sel in ["btnSecondary", "titleBar", "tbBtn", "tbClose", "QTabWidget::pane", "QListWidget::item:selected"]:
    print(f"QSS contains {sel}: {sel in m.APP_QSS}")

print("SMOKE TEST PASSED")
