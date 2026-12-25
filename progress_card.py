"""
右下角悬浮进度卡片
显示当前进度与状态，配色跟随系统明/暗主题。
不抢焦点、不显示在任务栏，点击可回调打开主窗口。
"""

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import (
    QApplication, QWidget, QFrame, QLabel, QProgressBar, QPushButton,
    QVBoxLayout, QHBoxLayout,
)


class ProgressCard(QWidget):
    """右下角常驻卡片：任务期间显示进度与状态，完成后显示结果摘要。"""

    def __init__(self, click_cb=None):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setFixedSize(340, 140)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.click_cb = click_cb

        self._frame = QFrame(self)
        self._frame.setGeometry(0, 0, self.width(), self.height())
        self._frame.setObjectName("card")

        root = QVBoxLayout(self._frame)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(7)

        top = QHBoxLayout()
        self.title = QLabel("EC20 自动拨号")
        self.title.setObjectName("title")
        self.counter = QLabel("")
        self.counter.setObjectName("counter")
        top.addWidget(self.title)
        top.addStretch(1)
        top.addWidget(self.counter)
        # 随时可点 X 关掉卡片 (运行中不挡视野 / 完成提醒可提前关闭)
        self.btn_close = QPushButton("×")
        self.btn_close.setObjectName("close_btn")
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        self.btn_close.clicked.connect(self.hide_card)
        top.addWidget(self.btn_close)
        root.addLayout(top)

        self.status = QLabel("就绪")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.number = QLabel("")
        self.number.setObjectName("number")
        root.addWidget(self.number)

        self.bar = QProgressBar()
        self.bar.setFixedHeight(9)
        self.bar.setTextVisible(False)
        root.addWidget(self.bar)

        self.result = QLabel("")
        self.result.setObjectName("result")
        self.result.setWordWrap(True)
        root.addWidget(self.result)

        # 完成后若干秒自动隐藏
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

        hints = QApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda *_: self._apply_theme())
        self._apply_theme()
        self.hide()

    def _apply_theme(self) -> None:
        """根据系统明/暗主题设置卡片配色。"""
        try:
            dark = QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except Exception:
            dark = False
        if dark:
            self._frame.setStyleSheet("""
                QFrame#card {
                    background: #252a2f;
                    border: 1px solid #49515a;
                    border-radius: 12px;
                }
                QLabel#title { color: #8f9aa5; font-size: 11px; }
                QLabel#counter { color: #8f9aa5; font-size: 11px; }
                QLabel#status { color: #f2f4f6; font-size: 15px; font-weight: bold; }
                QLabel#number { color: #b8c2cc; font-size: 12px; }
                QLabel#result { color: #7fd7a3; font-size: 12px; }
                QPushButton#close_btn {
                    color: #9aa5b0; background: transparent;
                    border: none; border-radius: 5px; font-size: 16px;
                }
                QPushButton#close_btn:hover { background: #3a424b; color: #ffffff; }
                QProgressBar {
                    background: #39414a; border: none; border-radius: 4px;
                }
                QProgressBar::chunk { background: #4caf7a; border-radius: 4px; }
            """)
        else:
            self._frame.setStyleSheet("""
                QFrame#card {
                    background: #ffffff;
                    border: 1px solid #d4dce4;
                    border-radius: 12px;
                }
                QLabel#title { color: #7a8794; font-size: 11px; }
                QLabel#counter { color: #7a8794; font-size: 11px; }
                QLabel#status { color: #1d2b38; font-size: 15px; font-weight: bold; }
                QLabel#number { color: #52606d; font-size: 12px; }
                QLabel#result { color: #25834c; font-size: 12px; }
                QPushButton#close_btn {
                    color: #8a96a3; background: transparent;
                    border: none; border-radius: 5px; font-size: 16px;
                }
                QPushButton#close_btn:hover { background: #eef2f6; color: #1d2b38; }
                QProgressBar {
                    background: #e8edf2; border: none; border-radius: 4px;
                }
                QProgressBar::chunk { background: #2d7d46; border-radius: 4px; }
            """)

    def _place(self) -> None:
        """定位到主屏幕右下角（任务栏之上）。"""
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        self.move(geo.right() - self.width() - 14,
                  geo.bottom() - self.height() - 14)

    # ------------------------------------------------------------ 外部接口
    def show_card(self, total: int = 0) -> None:
        self._timer.stop()
        self.bar.setMaximum(max(1, total))
        self.bar.setValue(0)
        self.counter.setText(f"0 / {total}" if total else "")
        self.status.setText("准备拨打...")
        self.number.setText("")
        self.result.setText("")
        self.btn_close.show()
        self._place()
        self.show()
        self.raise_()

    def set_status(self, text: str) -> None:
        """更新状态行；尝试从中提取号码显示到单独一行。"""
        self.status.setText(text or "")
        if "拨打" in text or "通话中" in text or "播放语音" in text:
            number = text.split()[-1] if text.split() else ""
            self.number.setText(number if number and len(number) >= 5 else "")

    def set_progress(self, current: int, total: int) -> None:
        self.bar.setMaximum(max(1, total))
        self.bar.setValue(current)
        self.counter.setText(f"{current} / {total}")

    def show_result(self, text: str, auto_hide_ms: int = 10000) -> None:
        self.bar.setValue(self.bar.maximum())
        self.status.setText("任务完成")
        self.number.setText("")
        self.result.setText(text)
        # 即使运行中曾被 X 关掉, 完成时也重新弹出提醒;
        # 默认 auto_hide_ms 后自动隐藏, 也可随时点 X 提前关掉
        self.btn_close.show()
        self._place()
        self.show()
        self.raise_()
        self._timer.start(auto_hide_ms)

    def hide_card(self) -> None:
        self._timer.stop()
        self.hide()

    # ------------------------------------------------------------ 交互
    def mousePressEvent(self, event) -> None:
        # 点 X 时只关卡片, 不要顺带弹出主窗口
        if self.btn_close.geometry().contains(event.position().toPoint()):
            self.hide_card()
            return
        if self.click_cb:
            self.click_cb()
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:
        if not self.btn_close.underMouse():
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        super().enterEvent(event)
