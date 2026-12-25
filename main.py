"""
EC20 自动拨号语音播报工具 —— 程序入口
运行: python main.py
"""

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from main_window import MainWindow
from single_instance import SingleInstance


def main():
    # 高 DPI 支持
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        from PyQt6.QtWidgets import QApplication
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)

    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei", 10))

    window = None

    def _wake_existing():
        if window is not None:
            window.show_window()

    lock = SingleInstance(on_activate=_wake_existing)
    if not lock.acquire():
        # 已有实例在运行, 已通知它弹出窗口, 本实例直接退出
        return 0

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
