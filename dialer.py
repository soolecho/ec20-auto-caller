"""
拨号任务调度线程
流程: 拨号 -> 等待接通 -> 播放语音 -> (等待到设定时长 / 对方挂断) -> 挂断 -> 延迟 -> 下一个
对方挂断由独立的轻量监控线程检测, 播放回调只读取标志位, 保证能即时中断。
"""

import threading
import time
from typing import List, Optional

from PyQt6.QtCore import QThread, pyqtSignal

from modem import Modem
from audio_player import AudioPlayer


class CallMonitor(threading.Thread):
    """通话中在后台检测对端挂断 / 用户停止, 只设置标志位, 不直接操作 UI。"""

    END_KEYS = ("NO CARRIER", "VOICE CALL: END", "BUSY", "NO ANSWER")

    def __init__(self, modem: Modem, worker: "DialerWorker"):
        super().__init__(daemon=True, name="call-monitor")
        self.modem = modem
        self.worker = worker
        self.running = True

    def run(self) -> None:
        # 刚接通的瞬间 CLCC 状态可能还没稳定, 先让出一点时间避免误判挂断
        time.sleep(1.0)
        while self.running:
            if self.worker._stop_requested:
                break
            urc = self.modem.pop_urc()
            if urc and any(k in urc.upper() for k in self.END_KEYS):
                self.worker._peer_hung_up = True
                self.worker.log_sig.emit(f"    [监控] 对端挂断: {urc}")
                break
            try:
                if not self.modem.is_connected():
                    self.worker._peer_hung_up = True
                    self.worker.log_sig.emit("    [监控] CLCC 检测: 通话已结束")
                    break
            except Exception:
                pass
            time.sleep(0.4)


class DialerWorker(QThread):
    """批量拨号工作线程。"""

    log_sig = pyqtSignal(str)
    status_sig = pyqtSignal(str)
    progress_sig = pyqtSignal(int, int)          # 当前序号(1-based), 总数
    result_sig = pyqtSignal(str, str)            # 号码, 结果描述
    finished_sig = pyqtSignal()
    error_sig = pyqtSignal(str)

    def __init__(self,
                 modem: Modem,
                 player: AudioPlayer,
                 numbers: List[str],
                 audio_device: int,
                 ring_timeout: float = 40.0,
                 call_duration: float = 30.0,
                 dial_delay: float = 3.0,
                 loop_audio: bool = True,
                 parent=None):
        super().__init__(parent)
        self.modem = modem
        self.player = player
        self.numbers = numbers
        self.audio_device = audio_device
        self.ring_timeout = ring_timeout
        self.call_duration = call_duration
        self.dial_delay = dial_delay
        self.loop_audio = loop_audio

        self._stop_requested = False
        self._peer_hung_up = False
        self._monitor: Optional[CallMonitor] = None

    # ------------------------------------------------------------------ 控制
    def request_stop(self) -> None:
        self._stop_requested = True
        self.log_sig.emit("收到停止请求, 将在当前步骤结束后退出...")

    def _should_stop(self) -> bool:
        return self._stop_requested or self._peer_hung_up

    def _log(self, msg: str) -> None:
        self.log_sig.emit(msg)

    def _sleep_interruptable(self, seconds: float) -> None:
        """可中断的等待, 每 0.2s 检查停止标志。"""
        end = time.time() + seconds
        while time.time() < end:
            if self._stop_requested:
                break
            time.sleep(0.2)

    # ------------------------------------------------------------------ 主流程
    def run(self) -> None:
        total = len(self.numbers)
        try:
            if not self.modem.is_open():
                self.modem.open()

            for idx, number in enumerate(self.numbers, start=1):
                if self._stop_requested:
                    break

                self.progress_sig.emit(idx, total)
                self._peer_hung_up = False
                number = number.strip()
                self._log(f"—— 第 {idx}/{total} 个: {number} ——")
                self.status_sig.emit(f"正在拨打 {number}")

                # 1) 拨号
                try:
                    ok, detail = self.modem.dial(number)
                except Exception as exc:
                    self.result_sig.emit(number, f"拨号异常: {exc}")
                    self._log(f"  拨号异常: {exc}")
                    self._sleep_interruptable(self.dial_delay)
                    continue

                if not ok:
                    self.result_sig.emit(number, f"拨号失败: {detail}")
                    self._log(f"  拨号失败: {detail}")
                    self._sleep_interruptable(self.dial_delay)
                    continue
                self._log("  拨号命令已发出, 等待接通...")

                # 2) 等待接通
                connected, reason = self.modem.wait_for_answer(
                    timeout=self.ring_timeout,
                    stop_cb=lambda: self._stop_requested,
                )
                if not connected:
                    self.modem.hangup()
                    self.result_sig.emit(number, reason)
                    self._log(f"  未接通: {reason}")
                    self._sleep_interruptable(self.dial_delay)
                    continue

                self._log("  ✓ 通话已接通")
                self.status_sig.emit(f"通话中: {number}")

                # 3) 启动挂断监控
                self._peer_hung_up = False
                self._monitor = CallMonitor(self.modem, self)
                self._monitor.start()

                # 4) 播放语音 (单独保护: 播放出错也不能卡住, 仍要继续到挂断)
                play_result = ""
                try:
                    self.status_sig.emit(f"播放语音: {number}")
                    if self.loop_audio and self.call_duration > 0:
                        play_result = self.player.play_loop(
                            self.audio_device,
                            duration=self.call_duration,
                            stop_cb=self._should_stop,
                        )
                    else:
                        play_result = self.player.play_once(
                            self.audio_device,
                            stop_cb=self._should_stop,
                        )
                        if play_result == "完成" and not self._should_stop():
                            # 单次播放结束, 继续等待到设定时长或对方挂断
                            remain = max(0.0, self.call_duration - self.player.duration())
                            if remain > 0:
                                self._log(f"  语音播放完毕, 继续通话 {remain:.0f} 秒...")
                                self.status_sig.emit(f"通话中(等待挂断): {number}")
                                deadline = time.time() + remain
                                while time.time() < deadline and not self._should_stop():
                                    time.sleep(0.3)
                except Exception as exc:
                    play_result = f"错误: {exc}"
                self._log(f"  语音播放结果: {play_result}")
                # 播放异常/不完整要显式标记, 避免结果表只显示"已挂断"掩盖问题
                if play_result.startswith("错误"):
                    self._log("  ⚠ [检测] 语音播放失败, 对方可能未听到语音")
                elif play_result == "不完整":
                    self._log("  ⚠ [检测] 语音播放不完整, 请检查音频文件或通话时长设置")

                # 5) 停止监控并挂断 (无论如何都必须挂断, 否则电话一直通着)
                if self._monitor:
                    self._monitor.running = False
                    self._monitor = None

                try:
                    self.modem.hangup()
                except Exception as exc:
                    self._log(f"  挂断异常: {exc}")

                if self._peer_hung_up:
                    result = "对方挂断(已自动进入下一个)"
                elif self._stop_requested:
                    result = "用户停止"
                else:
                    result = f"已挂断(通话{self.call_duration:.0f}秒)"
                # 播放异常标记进结果表, 让问题一眼可见
                if play_result.startswith("错误"):
                    result += " ⚠播放失败"
                elif play_result == "不完整":
                    result += " ⚠播放不完整"

                self.result_sig.emit(number, result)
                self._log(f"  {result}")

                # 6) 拨号间隔
                if self.dial_delay > 0 and not self._stop_requested:
                    self._log(f"  等待 {self.dial_delay:.0f} 秒后拨下一个...")
                    self.status_sig.emit(f"间隔等待 {self.dial_delay:.0f} 秒")
                    self._sleep_interruptable(self.dial_delay)

            self.status_sig.emit("全部完成")
            self._log("=== 全部号码处理完毕 ===")

        except Exception as exc:
            self.error_sig.emit(str(exc))
            self._log(f"任务异常: {exc}")
            # 兜底: 异常退出时确保没有遗留通话
            try:
                if self.modem.has_any_call():
                    self.modem.hangup()
                    self._log("  异常退出前已挂断通话")
            except Exception:
                pass
        finally:
            if self._monitor:
                self._monitor.running = False
                self._monitor = None
            self.status_sig.emit("已停止")
            self.finished_sig.emit()
