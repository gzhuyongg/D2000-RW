# -*- coding: utf-8 -*-
"""界面级测试：模拟用户操作（连接 → 读 → 写），不弹模态框。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, r"C:\Users\nw3idt\WorkBuddy\2026-11-05-15-11-46\D2000-RW")

from PyQt5.QtWidgets import QApplication, QMessageBox

msgs = []


def fake_critical(parent, title, text, *a, **k):
    msgs.append(("CRITICAL", title, text))
    return QMessageBox.Ok


def fake_warning(parent, title, text, *a, **k):
    msgs.append(("WARN", title, text))
    return QMessageBox.Ok


QMessageBox.critical = staticmethod(fake_critical)
QMessageBox.warning = staticmethod(fake_warning)

import main as app_main

app = QApplication([])
win = app_main.MainWindow()

win.ed_chip.setText("D0")
win.ed_speed.setText("100")
win.on_connect()
print("连接后按钮状态: write=%s read=%s" % (win.btn_write.isEnabled(), win.btn_read.isEnabled()))
print("连接日志:\n" + win.log_write.toPlainText())

win.ed_countx.setText("8")
win.ed_rd_reg.setText("0")
for i in range(5):
    win.on_read()
print("读取日志:\n" + win.log_read.toPlainText())

# 单读寄存器 0
win.ed_countx.setText("1")
win.ed_rd_reg.setText("0")
win.on_read()
print("单读日志:\n" + win.log_read.toPlainText())

# 写回原值到 reg0..7（count=8）
win.ed_wt_reg.setText("0")
win.ed_wt_val.setText("FF 06 FF 5F 40 31 08 08")
win.on_write()
print("写入日志:\n" + win.log_write.toPlainText())

# 再读确认
win.ed_countx.setText("8")
win.ed_rd_reg.setText("0")
win.on_read()
print("最终读取日志:\n" + win.log_read.toPlainText())

print("弹窗消息:", msgs)
win.close()
print("DONE")
