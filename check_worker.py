"""
模组检测后台线程
把串口查询和 UAC 配置放到后台, 避免阻塞 GUI 主线程导致界面卡死。
"""

from PyQt6.QtCore import QThread, pyqtSignal

from modem import Modem


class CheckWorker(QThread):
    """在后台执行模组检测 / UAC 配置。"""

    log_sig = pyqtSignal(str)
    info_sig = pyqtSignal(str, str, str)   # model, sim, signal
    uac_sig = pyqtSignal(bool, bool)       # done, need_replug
    error_sig = pyqtSignal(str)
    finished_sig = pyqtSignal()

    def __init__(self, modem: Modem, do_uac: bool = False, parent=None):
        super().__init__(parent)
        self.modem = modem
        self.do_uac = do_uac

    def run(self) -> None:
        try:
            if not self.modem.is_open():
                self.modem.open()

            model = self.modem.query_model()
            sim = self.modem.query_sim()
            signal = self.modem.query_signal()
            self.log_sig.emit(f"模组型号: {model}")
            self.log_sig.emit(f"SIM 状态: {sim}")
            self.log_sig.emit(f"信号强度: {signal}")
            self.info_sig.emit(model, sim, signal)

            if self.do_uac:
                done, need_replug = self.modem.enable_uac()
                self.uac_sig.emit(done, need_replug)
        except Exception as exc:
            self.error_sig.emit(str(exc))
            self.log_sig.emit(f"检测失败: {exc}")
        finally:
            self.finished_sig.emit()
