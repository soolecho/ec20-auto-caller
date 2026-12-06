"""
EC20 自动拨号语音播报工具 —— 程序入口
运行: python main.py
"""

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from main_window import MainWindow


def main():
    # 高 DPI 支持
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        from PyQt6.QtWidgets import QApplication
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)

    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei", 10))

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
