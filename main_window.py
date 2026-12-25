"""
EC20 自动拨号语音播报工具 —— PyQt6 主界面
功能: 导入号码 / 设置通话时长与拨号间隔 / 选择语音文件 / 一键批量拨打 / 实时日志
"""

import csv
import os
import re
import sys
from datetime import datetime
from typing import List

from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import QFont, QTextCursor, QIcon, QPixmap, QPainter, QColor, QBrush
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QComboBox, QPushButton,
    QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QCheckBox, QFileDialog,
    QMessageBox, QGroupBox, QVBoxLayout, QHBoxLayout, QGridLayout,
    QProgressBar, QSplitter, QFrame, QSystemTrayIcon, QMenu,
    QTableWidget, QTableWidgetItem, QHeaderView,
)

from modem import Modem, list_serial_ports
from audio_player import AudioPlayer
from dialer import DialerWorker
from check_worker import CheckWorker
from config import Config
from progress_card import ProgressCard

# 日志默认只显示这些关键状态；勾选“详细日志”后显示所有
LOG_KEYWORDS = (
    "开始批量拨打", "任务结束", "全部号码处理完毕", "第 ", "通话已接通",
    "未接通", "拨号失败", "拨号异常", "已挂断", "对方挂断", "用户停止",
    "任务异常", "错误:", "收到停止请求", "[检测]", "语音文件就绪",
)

APP_TITLE = "EC20 自动拨号语音播报工具 By春风予Lu"
ICON_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico")


def load_app_icon() -> QIcon:
    """加载应用图标; 找不到文件时用代码画一个占位图标。"""
    if os.path.exists(ICON_PATH):
        return QIcon(ICON_PATH)
    pix = QPixmap(64, 64)
    pix.fill(QColor(32, 90, 150))
    painter = QPainter(pix)
    painter.setBrush(QBrush(QColor("white")))
    painter.drawEllipse(16, 16, 32, 32)
    painter.end()
    return QIcon(pix)


class MainWindow(QMainWindow):
    # 线程安全日志信号: 后台线程 emit, 主线程槽函数写 UI, 避免跨线程操作控件崩溃
    log_sig = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(load_app_icon())
        self.resize(980, 720)

        self.modem: Modem | None = None
        self.player = AudioPlayer(log_cb=self._append_log)
        self.worker: DialerWorker | None = None
        self.audio_path: str = ""
        self.results: List[tuple] = []     # (号码, 结果, 时间)
        self._really_quit = False          # 是否真正退出 (区分于关闭到托盘)
        self.config = Config()

        # 所有后台线程的日志都走信号, 由主线程写控件 (Qt 不允许跨线程操作 UI)
        self.log_sig.connect(self._append_log)

        self._build_ui()
        self._build_tray()
        self.card = ProgressCard(click_cb=self._toggle_window)
        self._refresh_ports()
        self._refresh_devices()
        self._load_config()                 # 载入上次保存的设置

    # ---------------------------------------------------------------- UI 构建
    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(12, 10, 12, 10)
        main_layout.setSpacing(8)

        # 顶部标题
        title = QLabel("EC20 4G 模块 · 自动拨号语音播报  By春风予Lu")
        title.setFont(QFont("Microsoft YaHei", 15, QFont.Weight.Bold))
        title.setStyleSheet("color:#1a4d7a; padding:2px 0px 6px 0px;")
        main_layout.addWidget(title)

        # 上半部分: 左侧配置 / 右侧日志
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_config_panel())
        splitter.addWidget(self._build_log_panel())
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 3)
        main_layout.addWidget(splitter, stretch=1)

        # 底部: 进度 + 操作按钮
        bottom = QFrame()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 4, 0, 0)

        prog_row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.progress.setFormat("就绪")
        self.status_label = QLabel("状态: 空闲")
        self.status_label.setMinimumWidth(220)
        prog_row.addWidget(self.progress, stretch=1)
        prog_row.addWidget(self.status_label)
        bl.addLayout(prog_row)

        btn_row = QHBoxLayout()
        self.btn_start = QPushButton("▶ 开始拨打")
        self.btn_start.setMinimumHeight(34)
        self.btn_start.setStyleSheet(
            "QPushButton{background:#2d7d46;color:white;font-weight:bold;border-radius:4px;}"
            "QPushButton:hover{background:#359654;}"
            "QPushButton:disabled{background:#9aa8a0;}"
        )
        self.btn_start.clicked.connect(self.start_calling)

        self.btn_stop = QPushButton("■ 停止")
        self.btn_stop.setMinimumHeight(34)
        self.btn_stop.setEnabled(False)
        self.btn_stop.setStyleSheet(
            "QPushButton{background:#b23b3b;color:white;font-weight:bold;border-radius:4px;}"
            "QPushButton:hover{background:#cf4545;}"
            "QPushButton:disabled{background:#a89a9a;}"
        )
        self.btn_stop.clicked.connect(self.stop_calling)

        self.btn_clear_log = QPushButton("清空日志")
        self.btn_clear_log.clicked.connect(lambda: self.log.clear())

        btn_row.addWidget(self.btn_start)
        btn_row.addWidget(self.btn_stop)
        btn_row.addWidget(self.btn_clear_log)
        btn_row.addStretch(1)
        bl.addLayout(btn_row)

        main_layout.addWidget(bottom)

    # ---------------------------------------------------------------- 托盘图标
    def _build_tray(self) -> None:
        """创建右下角系统托盘图标及其右键菜单。"""
        icon = load_app_icon()
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(APP_TITLE)

        menu = QMenu()
        self.act_show = menu.addAction("显示窗口")
        self.act_show.triggered.connect(self.show_window)
        menu.addSeparator()
        self.act_start = menu.addAction("开始拨打")
        self.act_start.triggered.connect(self.start_calling)
        self.act_stop = menu.addAction("停止")
        self.act_stop.triggered.connect(self.stop_calling)
        self.act_stop.setEnabled(False)
        menu.addSeparator()
        self.act_quit = menu.addAction("退出程序")
        self.act_quit.triggered.connect(self.quit_app)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        # 启动提示气泡
        self.tray.showMessage(
            APP_TITLE,
            "程序已最小化到托盘，双击图标可显示窗口",
            QSystemTrayIcon.MessageIcon.Information,
            3000,
        )

    def _on_tray_activated(self, reason) -> None:
        """托盘图标交互：单击/双击都把后台窗口弹到前台。"""
        if reason in (QSystemTrayIcon.ActivationReason.DoubleClick,
                      QSystemTrayIcon.ActivationReason.Trigger):
            self.show_window()

    def show_window(self) -> None:
        """显示并置前主窗口 (托盘点击 / 再次启动程序唤醒)。"""
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def _toggle_window(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show_window()

    def quit_app(self) -> None:
        """真正退出：保存设置、停止任务、关闭串口、退出应用。"""
        self._really_quit = True
        self._save_config()
        if getattr(self, "_check_worker", None) and self._check_worker.isRunning():
            self._check_worker.wait(3000)
        if self.worker and self.worker.isRunning():
            self.worker.request_stop()
            self.worker.wait(3000)
        if self.modem and self.modem.is_open():
            self.modem.close()
        if hasattr(self, "card"):
            self.card.hide_card()
        self.tray.hide()
        QApplication.quit()

    def notify(self, title: str, message: str) -> None:
        """显示托盘气泡通知。"""
        if hasattr(self, "tray") and self.tray.isVisible():
            self.tray.showMessage(title, message,
                                  QSystemTrayIcon.MessageIcon.Information, 4000)

    def _build_config_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(6)

        # --- 设备设置 ---
        dev_group = QGroupBox("① 设备设置")
        dg = QGridLayout(dev_group)

        dg.addWidget(QLabel("AT 串口:"), 0, 0)
        self.cmb_port = QComboBox()
        self.cmb_port.setMinimumWidth(180)
        dg.addWidget(self.cmb_port, 0, 1)
        self.btn_refresh_port = QPushButton("刷新")
        self.btn_refresh_port.setMaximumWidth(60)
        self.btn_refresh_port.clicked.connect(self._refresh_ports)
        dg.addWidget(self.btn_refresh_port, 0, 2)

        dg.addWidget(QLabel("音频设备:"), 1, 0)
        self.cmb_audio = QComboBox()
        dg.addWidget(self.cmb_audio, 1, 1)
        self.btn_refresh_audio = QPushButton("刷新")
        self.btn_refresh_audio.setMaximumWidth(60)
        self.btn_refresh_audio.clicked.connect(self._refresh_devices)
        dg.addWidget(self.btn_refresh_audio, 1, 2)

        dg.addWidget(QLabel("模组检测:"), 2, 0)
        self.btn_check = QPushButton("检测模组 / 开启 UAC")
        self.btn_check.clicked.connect(self.check_modem)
        dg.addWidget(self.btn_check, 2, 1, 1, 2)

        layout.addWidget(dev_group)

        # --- 号码列表 ---
        num_group = QGroupBox("② 电话号码列表 (每行一个)")
        ng = QVBoxLayout(num_group)
        self.txt_numbers = QTextEdit()
        self.txt_numbers.setPlaceholderText(
            "在此粘贴电话号码, 每行一个, 例如:\n13800138000\n13900139000")
        self.txt_numbers.setMaximumHeight(130)
        ng.addWidget(self.txt_numbers)

        num_btn_row = QHBoxLayout()
        self.btn_import = QPushButton("导入 txt/csv")
        self.btn_import.clicked.connect(self.import_numbers)
        self.btn_clear_num = QPushButton("清空号码")
        self.btn_clear_num.clicked.connect(lambda: self.txt_numbers.clear())
        self.lbl_count = QLabel("共 0 个号码")
        num_btn_row.addWidget(self.btn_import)
        num_btn_row.addWidget(self.btn_clear_num)
        num_btn_row.addWidget(self.lbl_count)
        num_btn_row.addStretch(1)
        ng.addLayout(num_btn_row)
        self.txt_numbers.textChanged.connect(self._update_count)
        layout.addWidget(num_group)

        # --- 语音文件 ---
        aud_group = QGroupBox("③ 语音文件")
        ag = QGridLayout(aud_group)
        ag.addWidget(QLabel("语音文件:"), 0, 0)
        self.txt_audio = QLineEdit()
        self.txt_audio.setReadOnly(True)
        self.txt_audio.setPlaceholderText("选择一个 wav / mp3 语音文件")
        ag.addWidget(self.txt_audio, 0, 1)
        self.btn_choose_audio = QPushButton("选择")
        self.btn_choose_audio.clicked.connect(self.choose_audio)
        ag.addWidget(self.btn_choose_audio, 0, 2)

        self.chk_loop = QCheckBox("循环播放语音直到挂断 (推荐)")
        self.chk_loop.setChecked(True)
        ag.addWidget(self.chk_loop, 1, 1, 1, 2)
        layout.addWidget(aud_group)

        # --- 参数 ---
        param_group = QGroupBox("④ 时间参数")
        pg = QGridLayout(param_group)

        pg.addWidget(QLabel("通话时长(秒):"), 0, 0)
        self.sp_call = QSpinBox()
        self.sp_call.setRange(1, 600)
        self.sp_call.setValue(30)
        pg.addWidget(self.sp_call, 0, 1)

        pg.addWidget(QLabel("拨号间隔(秒):"), 1, 0)
        self.sp_delay = QDoubleSpinBox()
        self.sp_delay.setRange(0, 120)
        self.sp_delay.setValue(3.0)
        self.sp_delay.setSingleStep(0.5)
        pg.addWidget(self.sp_delay, 1, 1)

        pg.addWidget(QLabel("接通超时(秒):"), 2, 0)
        self.sp_ring = QSpinBox()
        self.sp_ring.setRange(5, 180)
        self.sp_ring.setValue(40)
        pg.addWidget(self.sp_ring, 2, 1)

        note = QLabel("注: 对方中途挂断会自动进行下一个号码")
        note.setStyleSheet("color:#888; font-size:11px;")
        pg.addWidget(note, 3, 0, 1, 2)
        layout.addWidget(param_group)

        layout.addStretch(1)
        return panel

    def _build_log_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # --- 接听结果表格 ---
        res_group = QGroupBox("接听结果")
        rl = QVBoxLayout(res_group)
        self.tbl_results = QTableWidget(0, 3)
        self.tbl_results.setHorizontalHeaderLabels(["号码", "结果", "时间"])
        self.tbl_results.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_results.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_results.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_results.verticalHeader().setVisible(False)
        self.tbl_results.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_results.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_results.setMaximumHeight(210)
        rl.addWidget(self.tbl_results)

        res_btn = QHBoxLayout()
        self.btn_export = QPushButton("导出接通记录 (CSV)")
        self.btn_export.clicked.connect(self.export_results)
        res_btn.addWidget(self.btn_export)
        res_btn.addStretch(1)
        rl.addLayout(res_btn)
        layout.addWidget(res_group)

        # --- 精简日志（默认只显示状态，可勾选看全部） ---
        log_group = QGroupBox("状态日志")
        lg = QVBoxLayout(log_group)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(QFont("Consolas", 10))
        self.log.setMaximumHeight(120)
        # 限制保留行数, 避免长时间批量拨打时日志无限增长占用内存
        self.log.setMaximumBlockCount(2000)
        lg.addWidget(self.log)
        self.chk_detail = QCheckBox("显示详细日志 (含 URC / AT 命令)")
        self.chk_detail.setChecked(False)
        self.chk_detail.stateChanged.connect(
            lambda: self._append_log("=== 已切换日志详细程度 ==="))
        lg.addWidget(self.chk_detail)
        layout.addWidget(log_group)
        return panel

    # -------------------------------------------------------------- 辅助方法
    def _append_log(self, msg: str) -> None:
        """线程安全: 后台线程调用时转发到主线程, 避免跨线程操作控件导致崩溃。"""
        if QThread.currentThread() == self.thread():
            detail_on = bool(getattr(self, "chk_detail", None)
                             and self.chk_detail.isChecked())
            if detail_on or any(k in msg for k in LOG_KEYWORDS):
                self.log.appendPlainText(msg)
                self.log.moveCursor(QTextCursor.MoveOperation.End)
        else:
            self.log_sig.emit(msg)

    def _update_count(self) -> None:
        nums = self._parse_numbers()
        self.lbl_count.setText(f"共 {len(nums)} 个号码")

    def _parse_numbers(self) -> List[str]:
        text = self.txt_numbers.toPlainText()
        nums = []
        for line in text.splitlines():
            n = re.sub(r"[^\d+]", "", line.strip())
            if len(n) >= 5:
                nums.append(n)
        return nums

    def _refresh_ports(self) -> None:
        current = self.cmb_port.currentText()
        self.cmb_port.clear()
        ports = list_serial_ports()
        self.cmb_port.addItems(ports)
        if current in ports:
            self.cmb_port.setCurrentText(current)
        if ports:
            self._append_log(f"检测到串口: {', '.join(ports)}")
        else:
            self._append_log("未检测到串口 (请插上 EC20 模块并安装驱动)")

    def _refresh_devices(self) -> None:
        current = self.cmb_audio.currentData()
        self.cmb_audio.clear()
        # 逐个校验: 多个 "AC Interface" 里只有支持 8kHz/单声道/16bit 的才标可用
        devices = AudioPlayer.validate_all_devices()
        for dev in devices:
            if dev["ok"] and dev["uac_name"]:
                mark = " ★EC20可用"
            elif dev["ok"]:
                mark = ""
            elif dev["uac_name"]:
                mark = " ✗不支持(可能非EC20声卡)"
            else:
                mark = ""
            self.cmb_audio.addItem(f"{dev['index']}: {dev['name']}{mark}", dev["index"])
        # 优先自动选中: 名称像 UAC 且校验通过的设备
        usable = [d for d in devices if d["ok"] and d["uac_name"]]
        if current is not None:
            idx = self.cmb_audio.findData(current)
            if idx >= 0:
                self.cmb_audio.setCurrentIndex(idx)
        elif usable:
            idx = self.cmb_audio.findData(usable[0]["index"])
            if idx >= 0:
                self.cmb_audio.setCurrentIndex(idx)

    def _find_at_port(self, ports: List[str]) -> str:
        """在串口列表里找出会回 OK 的 EC20 AT 口(跳过 COM1)。"""
        import serial
        import time
        for p in ports:
            if re.search(r"COM1$", p, re.I):
                continue
            s = None
            try:
                s = serial.Serial(port=None, baudrate=115200, timeout=0.2,
                                  write_timeout=0.5)
                s.dtr = False
                s.rts = False
                s.port = p
                s.open()
                s.reset_input_buffer()
                s.write(b"AT\r\n")
                end = time.time() + 0.8
                buf = b""
                while time.time() < end:
                    chunk = s.read(64)
                    if chunk:
                        buf += chunk
                        if b"OK" in buf:
                            break
                if b"OK" in buf:
                    self._append_log(f"  自动找到 AT 口: {p}")
                    return p
            except Exception:
                pass
            finally:
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass
        return ""

    # ---------------------------------------------------------------- 配置文件
    def _load_config(self) -> None:
        """启动时载入上次的设置。"""
        cfg = self.config.load()

        # 串口
        if cfg.get("port") and self.cmb_port.findText(cfg["port"]) >= 0:
            self.cmb_port.setCurrentText(cfg["port"])

        # 音频设备: 优先按名称匹配 (设备索引可能因插拔变化), 再退回索引
        audio_name = cfg.get("audio_device_name", "")
        audio_idx = cfg.get("audio_device_index")
        matched = False
        if audio_name:
            for i in range(self.cmb_audio.count()):
                if audio_name in self.cmb_audio.itemText(i):
                    self.cmb_audio.setCurrentIndex(i)
                    matched = True
                    break
        if not matched and audio_idx is not None:
            idx = self.cmb_audio.findData(audio_idx)
            if idx >= 0:
                self.cmb_audio.setCurrentIndex(idx)

        # 号码列表不保存到配置文件, 每次启动留空

        # 时间参数
        self.sp_call.setValue(int(cfg.get("call_duration", 30)))
        self.sp_delay.setValue(float(cfg.get("dial_delay", 3.0)))
        self.sp_ring.setValue(int(cfg.get("ring_timeout", 40)))
        self.chk_loop.setChecked(bool(cfg.get("loop_audio", True)))

        # 语音文件: 文件还在才载入, 避免路径失效报错
        audio_path = cfg.get("audio_path", "")
        if audio_path and os.path.exists(audio_path):
            ok, info = self.player.load_file(audio_path)
            if ok:
                self.audio_path = audio_path
                self.txt_audio.setText(os.path.basename(audio_path))
        elif audio_path:
            self._append_log(f"上次的语音文件已不存在: {audio_path}")

        if any(cfg.get(k) for k in ("port", "audio_path")):
            self._append_log(f"已载入上次设置 (配置文件: {self.config.path})")

    def _save_config(self) -> None:
        """保存当前设置到配置文件。"""
        audio_name = self.cmb_audio.currentText()
        data = {
            "port": self.cmb_port.currentText(),
            "audio_device_name": audio_name,
            "audio_device_index": self.cmb_audio.currentData(),
            "audio_path": self.audio_path,
            "call_duration": self.sp_call.value(),
            "dial_delay": self.sp_delay.value(),
            "ring_timeout": self.sp_ring.value(),
            "loop_audio": self.chk_loop.isChecked(),
        }
        if self.config.save(data):
            self._append_log("设置已保存, 下次启动自动载入")

    # ---------------------------------------------------------------- 交互槽
    def import_numbers(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "导入号码文件", "", "文本文件 (*.txt *.csv);;所有文件 (*.*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            # 去掉表头式文字行, 只保留数字行
            lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
            self.txt_numbers.setText("\n".join(lines))
            self._append_log(f"已从 {os.path.basename(path)} 导入 {len(self._parse_numbers())} 个号码")
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))

    def choose_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择语音文件", "",
            "音频文件 (*.wav *.mp3 *.flac *.ogg *.m4a);;所有文件 (*.*)")
        if not path:
            return
        ok, info = self.player.load_file(path)
        if ok:
            self.audio_path = path
            self.txt_audio.setText(os.path.basename(path))
            self._append_log(f"语音文件就绪: {os.path.basename(path)} ({info})")
        else:
            QMessageBox.warning(self, "音频加载失败", info)

    def check_modem(self) -> None:
        """点击检测: 在后台线程执行串口操作, 不阻塞界面。"""
        port = self.cmb_port.currentText()
        if not port:
            QMessageBox.warning(self, "提示", "请先选择 AT 串口")
            return

        # 检测中禁止重复点击
        if getattr(self, "_check_worker", None) and self._check_worker.isRunning():
            QMessageBox.information(self, "提示", "正在检测中, 请稍候...")
            return

        reply = QMessageBox.question(
            self, "检测模组",
            "是否同时配置并开启 USB 声卡 (UAC)?\n\n"
            "• 选“是”：检测模组 + 配置 UAC（可能重启模块）\n"
            "• 选“否”：仅检测模组型号 / SIM / 信号",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        if reply == QMessageBox.StandardButton.Cancel:
            return
        do_uac = (reply == QMessageBox.StandardButton.Yes)

        try:
            # 每次检测都重建串口对象: 模块重启后 COM 口会重新枚举,
            # 旧句柄可能看起来还开着但已经失效, 必须先关掉再重新打开。
            if self.modem is not None:
                try:
                    self.modem.close()
                except Exception:
                    pass
            self.modem = Modem(port, log_cb=self._append_log)
        except Exception as exc:
            QMessageBox.warning(self, "串口打开失败", str(exc))
            return

        self.btn_check.setEnabled(False)
        self.btn_check.setText("检测中...")
        self.status_label.setText("状态: 正在检测模组...")

        worker = CheckWorker(self.modem, do_uac=do_uac)
        worker.log_sig.connect(self._append_log)
        worker.info_sig.connect(self._on_check_info)
        worker.uac_sig.connect(self._on_check_uac)
        worker.error_sig.connect(lambda e: QMessageBox.warning(self, "检测失败", e))
        worker.finished_sig.connect(self._on_check_finished)
        self._check_worker = worker
        worker.start()

    def _on_check_info(self, model: str, sim: str, signal: str) -> None:
        """检测结果回来: 弹窗显示模组信息。"""
        sim_warning = ""
        if "未检测到" in sim or "PIN" in sim:
            sim_warning = ("\n\n⚠ SIM 异常! 请检查:\n"
                           "• SIM 卡是否插反 / 没插到底\n"
                           "• 是否用了流量卡/物联卡 (多数不支持语音)\n"
                           "• 换一张开通语音的普通手机卡试试")
        QMessageBox.information(
            self, "模组信息",
            f"型号: {model}\nSIM: {sim}\n信号: {signal}{sim_warning}")

    def _on_check_uac(self, done: bool, need_replug: bool) -> None:
        """UAC 配置结果回来。"""
        if need_replug:
            QMessageBox.information(
                self, "第一步完成 · 需要重启模组",
                "USB 配置已写入 (UAC 位已打开), 模组已重启。\n\n"
                "请按以下步骤操作:\n"
                "1. 等待约 10 秒\n"
                "2. 拔掉 USB 线再重新插上\n"
                "3. 再次点击'检测模组 / 开启 UAC'按钮\n\n"
                "第二步会自动发送 AT+QPCMV=1,2 完成配置。")
        elif done:
            QMessageBox.information(
                self, "UAC 已开启",
                "UAC 语音路由已开启 ✓\n\n"
                "请重新插拔 USB, 设备管理器 '声音、视频和游戏控制器' 下\n"
                "应出现 'AC Interface' 声卡。\n\n"
                "然后在程序里选中该音频设备即可放音。")
        else:
            QMessageBox.warning(
                self, "UAC 开启失败",
                "请查看日志了解具体原因。\n\n"
                "常见原因:\n"
                "• 固件 USBCFG 参数不足 10 个 (不支持 AT 开 UAC)\n"
                "• 模组不是语音版\n"
                "• 串口响应超时, 可重试一次")

    def _on_check_finished(self) -> None:
        """检测线程结束: 恢复按钮状态。"""
        self.btn_check.setEnabled(True)
        self.btn_check.setText("检测模组 / 开启 UAC")
        self.status_label.setText("状态: 空闲")

    def start_calling(self) -> None:
        numbers = self._parse_numbers()
        if not numbers:
            QMessageBox.warning(self, "提示", "请先导入或输入电话号码")
            return
        if not self.player.is_loaded():
            QMessageBox.warning(self, "提示", "请先选择语音文件")
            return
        port = self.cmb_port.currentText()
        if not port:
            QMessageBox.warning(self, "提示", "请先选择 AT 串口")
            return
        audio_idx = self.cmb_audio.currentData()
        if audio_idx is None:
            QMessageBox.warning(self, "提示", "请先选择音频设备 (EC20 的 USB 声卡)")
            return

        # 合规模提示
        reply = QMessageBox.question(
            self, "使用确认",
            f"即将依次拨打 {len(numbers)} 个号码。\n\n"
            "请确认:\n"
            "• 仅拨打自己的号码或已获对方同意的号码\n"
            "• 不得用于批量骚扰或营销外呼\n"
            "• 已插入开通语音功能的 SIM 卡\n\n"
            "是否继续?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if reply != QMessageBox.StandardButton.Yes:
            return

        # 准备 modem —— UAC 开启/重插 USB 后端口会重枚举, 必须重建, 不能复用旧句柄
        try:
            if self.modem is not None:
                self.modem.close()
                self.modem = None
            ports = list_serial_ports()
            port = self.cmb_port.currentText()
            if port not in ports:
                found = self._find_at_port(ports)
                if found:
                    port = found
                    self.cmb_port.setCurrentText(port)
                    self._append_log(f"  原串口失效, 已自动切换到 {port}")
            if port not in ports:
                raise RuntimeError(f"串口 {port} 已不存在, 请刷新串口列表")
            self.modem = Modem(port, log_cb=self._append_log)
            self.modem.open()
            model = self.modem.query_model()
            if not self.modem.reader_alive() or "EC20" not in model.upper():
                self._append_log(f"  串口 {port} 无响应(型号={model}), 自动查找 AT 口...")
                self.modem.close()
                found = self._find_at_port(ports)
                if found:
                    port = found
                    self.cmb_port.setCurrentText(port)
                    self.modem = Modem(port, log_cb=self._append_log)
                    self.modem.open()
                    model = self.modem.query_model()
            if not self.modem.reader_alive() or "EC20" not in model.upper():
                raise RuntimeError(f"AT 口无效(型号={model}), 请重插 USB 后点击刷新串口")
            self._append_log(f"  串口 {port} 就绪(型号 {model}, 读线程正常)")

            # 重插 USB 后 QPCMV 会丢失, 每次拨号前重新确认语音路由
            if not self.modem.ensure_audio_route():
                raise RuntimeError("UAC 语音路由未开启, 请先在检测里完成 UAC 两步配置并重插 USB")

            # 刷新音频设备: 重插 USB 后索引会变, 按名称重新匹配
            self._refresh_devices()
            audio_idx = self.cmb_audio.currentData()
            if audio_idx is None:
                raise RuntimeError("未找到可用音频设备, 请确认 AC Interface 声卡已出现")
            # 检测 2: 校验选中的设备真能按 8kHz/单声道/16bit 输出
            dev_ok, dev_info = AudioPlayer.validate_device(int(audio_idx))
            if not dev_ok:
                raise RuntimeError(f"选中的音频设备不可用: {dev_info}\n"
                                   "请在下拉框中改选带 ★EC20可用 标记的设备")
            self._append_log(f"  [检测] 音频设备校验通过 ✓ {dev_info}")
            self._append_log(f"  [音频] 输出设备: {self.cmb_audio.currentText()}")
        except Exception as exc:
            QMessageBox.warning(self, "串口/音频准备失败", str(exc))
            return

        self.results.clear()
        self.tbl_results.setRowCount(0)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        if hasattr(self, "act_start"):
            self.act_start.setEnabled(False)
            self.act_stop.setEnabled(True)
        self.progress.setValue(0)
        self.progress.setMaximum(len(numbers))
        self.progress.setFormat(f"0 / {len(numbers)}")
        self.card.show_card(total=len(numbers))

        self.worker = DialerWorker(
            modem=self.modem,
            player=self.player,
            numbers=numbers,
            audio_device=int(audio_idx),
            ring_timeout=float(self.sp_ring.value()),
            call_duration=float(self.sp_call.value()),
            dial_delay=float(self.sp_delay.value()),
            loop_audio=self.chk_loop.isChecked(),
        )
        self.worker.log_sig.connect(self._append_log)
        self.worker.status_sig.connect(self._on_status)
        self.worker.progress_sig.connect(self._on_progress)
        self.worker.result_sig.connect(self._on_result)
        self.worker.error_sig.connect(lambda e: self._append_log(f"错误: {e}"))
        self.worker.finished_sig.connect(self._on_finished)
        self.worker.start()
        self._save_config()
        self._append_log(f"=== 开始批量拨打, 共 {len(numbers)} 个号码 ===")

    def stop_calling(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.request_stop()
            self.btn_stop.setEnabled(False)
            self.card.set_status("正在停止...")
            if hasattr(self, "act_stop"):
                self.act_stop.setEnabled(False)

    # ---------------------------------------------------------------- 信号槽
    def _on_status(self, text: str) -> None:
        self.status_label.setText(f"状态: {text}")
        self.card.set_status(text)

    def _on_progress(self, current: int, total: int) -> None:
        self.progress.setMaximum(total)
        self.progress.setValue(current)
        self.progress.setFormat(f"{current} / {total}")
        self.card.set_progress(current, total)

    def _on_result(self, number: str, result: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.results.append((number, result, ts))
        row = self.tbl_results.rowCount()
        self.tbl_results.insertRow(row)
        for col, text in enumerate((number, result, ts)):
            item = QTableWidgetItem(text)
            if col == 1:
                if any(k in result for k in ("已接通", "已挂断", "通话", "对方挂断")):
                    item.setForeground(QColor("#1d7a3f"))
                elif any(k in result for k in ("失败", "未接通", "异常", "超时")):
                    item.setForeground(QColor("#b23b3b"))
            self.tbl_results.setItem(row, col, item)
        self.tbl_results.scrollToBottom()

    def _on_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        if hasattr(self, "act_start"):
            self.act_start.setEnabled(True)
            self.act_stop.setEnabled(False)
        self.progress.setFormat("已完成")
        self.status_label.setText("状态: 空闲")

        connected = sum(1 for _, r, _ in self.results
                        if any(k in r for k in ("已挂断", "对方挂断", "通话")))
        summary = f"共 {len(self.results)} 个，接通 {connected} 个"
        self._append_log(f"=== 任务结束: {summary} ===")
        self.card.show_result(summary)
        self.notify("任务完成", summary)

    def export_results(self) -> None:
        """导出接听记录为 CSV (Excel 可直接打开中文)。"""
        if not self.results:
            QMessageBox.information(self, "提示", "当前没有接听记录可导出")
            return
        default = f"接听记录_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "导出接通记录", default, "CSV 文件 (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["号码", "结果", "时间"])
                writer.writerows(self.results)
            self._append_log(f"接听记录已导出: {path} ({len(self.results)} 条)")
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def closeEvent(self, event) -> None:
        """关闭窗口时最小化到托盘, 除非是真正退出。"""
        self._save_config()
        if self._really_quit:
            event.accept()
            return
        event.ignore()
        self.hide()
        if hasattr(self, "tray"):
            self.tray.showMessage(
                APP_TITLE,
                "程序已最小化到托盘，双击图标可显示窗口；右键菜单可退出",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )


def main() -> None:
    from single_instance import SingleInstance
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = None

    def _wake_existing():
        if window is not None:
            window.show_window()

    lock = SingleInstance(on_activate=_wake_existing)
    if not lock.acquire():
        return
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
