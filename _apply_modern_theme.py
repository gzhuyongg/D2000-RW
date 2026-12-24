# -*- coding: utf-8 -*-
"""一次性脚本：把 main.py 的 APP_QSS 替换为现代化主题（自动备份原文件）。"""
import os, re, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = os.path.join(HERE, "main.py")
BAK = MAIN + ".bak_theme"

NEW_QSS = r'''/* ============ 全局 ============ */
QWidget { background-color: #F1F5F9; color: #0F172A;
          font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif; }
QLabel { background: transparent; }

/* ============ 分组卡片 ============ */
QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    margin-top: 14px;
    font-weight: bold;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: #1D4ED8;
}

/* ============ 主按钮 ============ */
QPushButton {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
    border-radius: 7px;
    padding: 5px 14px;
    font-weight: bold;
}
QPushButton:hover { background-color: #1D4ED8; }
QPushButton:pressed { background-color: #1E40AF; }
QPushButton:disabled {
    background-color: #CBD5E1;
    color: #F8FAFC;
    border-color: #CBD5E1;
}

/* ============ 次按钮 ============ */
QPushButton#btnSecondary {
    background-color: #FFFFFF;
    color: #1D4ED8;
    border: 1px solid #93C5FD;
}
QPushButton#btnSecondary:hover { background-color: #EFF6FF; }
QPushButton#btnSecondary:pressed { background-color: #DBEAFE; }
QPushButton#btnSecondary:disabled {
    background-color: #F8FAFC;
    color: #CBD5E1;
    border-color: #E2E8F0;
}

/* ============ 输入区 ============ */
QLineEdit, QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 4px 8px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QPlainTextEdit:focus { border: 1px solid #2563EB; }
QPlainTextEdit { font-family: "Cascadia Mono", Consolas, "Courier New", monospace; font-size: 11px; }

/* ============ 命令列表 ============ */
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 3px;
}
QListWidget::item { padding: 4px 8px; border-radius: 5px; }
QListWidget::item:selected { background-color: #DBEAFE; color: #1E3A8A; }
QListWidget::item:hover { background-color: #EFF6FF; }

/* ============ 下拉框 ============ */
QComboBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 4px 8px;
    color: #0F172A;
}
QComboBox:focus { border: 1px solid #2563EB; }
QComboBox:disabled { background-color: #F8FAFC; color: #94A3B8; }
QComboBox QAbstractItemView {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    selection-background-color: #DBEAFE;
    selection-color: #1E3A8A;
}

/* ============ 标签页 ============ */
QTabWidget::pane {
    border: 1px solid #E2E8F0;
    border-radius: 9px;
    background-color: #FFFFFF;
    top: -1px;
}
QTabBar::tab {
    background: #E2E8F0;
    color: #475569;
    padding: 7px 20px;
    border: 1px solid #CBD5E1;
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    margin-right: 2px;
    font-weight: bold;
}
QTabBar::tab:selected { background: #2563EB; color: #FFFFFF; border-color: #1D4ED8; }
QTabBar::tab:!selected:hover { background: #CBD5E1; }

/* ============ 标题栏 ============ */
#titleBar { background: #FFFFFF; border-bottom: 2px solid #2563EB; }
#titleBar QLabel { background: transparent; }
QPushButton#tbBtn {
    background: transparent; border: none; color: #475569;
    font-size: 14px; font-weight: bold; padding: 4px 12px; border-radius: 6px;
}
QPushButton#tbBtn:hover { background: #EFF6FF; color: #1D4ED8; }
QPushButton#tbClose:hover { background: #DC2626; color: #FFFFFF; }

/* ============ 滚动条 ============ */
QMenuBar { background-color: #F1F5F9; }
QScrollBar:vertical { background: #F1F5F9; width: 10px; border-radius: 5px; }
QScrollBar::handle:vertical { background: #94A3B8; border-radius: 5px; min-height: 24px; }
QScrollBar::horizontal { background: #F1F5F9; height: 10px; border-radius: 5px; }
QScrollBar::handle:horizontal { background: #94A3B8; border-radius: 5px; min-width: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
'''

def main():
    with open(MAIN, "r", encoding="utf-8") as f:
        src = f.read()
    if not os.path.exists(BAK):
        shutil.copy2(MAIN, BAK)
        print("backup ->", BAK)
    else:
        print("backup already exists, keep it:", BAK)

    pattern = re.compile(r'(APP_QSS\s*=\s*""").*?(""")', re.S)
    m = pattern.search(src)
    if not m:
        print("ERROR: APP_QSS block not found", file=sys.stderr)
        sys.exit(1)
    new_src = src[:m.start()] + m.group(1) + "\n" + NEW_QSS + m.group(2) + src[m.end():]
    if new_src == src:
        print("no change")
        return
    with open(MAIN, "w", encoding="utf-8") as f:
        f.write(new_src)
    print("APP_QSS replaced OK, new len:", len(new_src))

if __name__ == "__main__":
    main()
