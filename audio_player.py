"""
UAC 音频播放模块
EC20 的 USB 声卡固定为 8000Hz / 16bit / 单声道。
本模块把任意音频文件 (wav/mp3/flac/ogg...) 转成该格式, 并通过 sounddevice 播放。
播放过程支持回调中断, 以便对端挂断时立即停止。
"""

from typing import Callable, List, Optional, Tuple

import numpy as np
import sounddevice as sd
import soundfile as sf

TARGET_RATE = 8000          # EC20 UAC 固定采样率
BLOCK_FRAMES = 640          # 80ms, 与 UAC 传输节奏接近


class AudioPlayer:
    """加载并播放语音文件到指定输出设备 (即 EC20 的 UAC 声卡)。"""

    def __init__(self, log_cb=None):
        self.log_cb = log_cb or (lambda msg: None)
        self._pcm: Optional[np.ndarray] = None      # int16, mono, 8000Hz
        self._duration: float = 0.0
        self._source: str = ""
        self._stream = None
        self._playing = False

    # ------------------------------------------------------------------ 日志
    def _log(self, msg: str) -> None:
        self.log_cb(msg)

    # -------------------------------------------------------------- 设备枚举
    @staticmethod
    def list_output_devices() -> List[dict]:
        """返回可用输出设备信息列表。"""
        result = []
        try:
            devices = sd.query_devices()
            for idx, dev in enumerate(devices):
                if dev["max_output_channels"] > 0:
                    result.append({
                        "index": idx,
                        "name": dev["name"],
                        "channels": dev["max_output_channels"],
                        "sr": dev["default_samplerate"],
                        "api": dev.get("hostapi", 0),
                    })
        except Exception:
            pass
        return result

    @staticmethod
    def suggest_uac_devices() -> List[int]:
        """猜测哪些设备是 EC20 UAC 声卡 (名称含 AC Interface / USB Audio 等)。"""
        keywords = ("ac interface", "usb audio", "quectel", "ec20",
                    "usb sound", "uac")
        found = []
        for dev in AudioPlayer.list_output_devices():
            name = dev["name"].lower()
            if any(k in name for k in keywords):
                found.append(dev["index"])
        return found

    # -------------------------------------------------------------- 文件加载
    @staticmethod
    def _resample(data: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
        """线性插值重采样 (电话音质足够, 无需 scipy)。"""
        if src_rate == dst_rate:
            return data
        n_dst = int(round(len(data) * dst_rate / src_rate))
        if n_dst < 1:
            return data[:1]
        x_src = np.linspace(0, len(data) - 1, len(data))
        x_dst = np.linspace(0, len(data) - 1, n_dst)
        return np.interp(x_dst, x_src, data).astype(np.float32)

    def load_file(self, path: str) -> Tuple[bool, str]:
        """加载音频文件并转成 8000Hz 单声道 int16 PCM。"""
        try:
            data, sr = sf.read(path, dtype="float32", always_2d=True)
        except Exception as exc:
            return False, f"读取音频失败: {exc}"

        # 多声道 -> 单声道
        if data.shape[1] > 1:
            data = data.mean(axis=1)
        else:
            data = data[:, 0]

        # 归一化, 避免破音
        peak = float(np.max(np.abs(data))) if len(data) else 0.0
        if peak > 1.0:
            data = data / peak
        elif 0.0 < peak < 1.0:
            data = data / peak * 0.9

        # 重采样到 8k
        data = self._resample(data, int(sr), TARGET_RATE)

        # 转 int16
        pcm = np.clip(data, -1.0, 1.0)
        pcm = (pcm * 32767).astype(np.int16)

        self._pcm = pcm
        self._duration = len(pcm) / TARGET_RATE
        self._source = path
        self._log(f"音频已加载: {path.split('/')[-1].split(chr(92))[-1]} "
                  f"({sr}Hz -> {TARGET_RATE}Hz, {self._duration:.1f}秒)")
        return True, f"{self._duration:.1f}秒 / {sr}Hz -> 8kHz"

    def is_loaded(self) -> bool:
        return self._pcm is not None and len(self._pcm) > 0

    def duration(self) -> float:
        return self._duration

    # ------------------------------------------------------------------ 播放
    def play_once(self, device_index: int,
                  stop_cb: Optional[Callable[[], bool]] = None) -> str:
        """
        播放一次。返回: '完成' | '中断' | '错误: ...'
        stop_cb 返回 True 时立即停止 (用于对端挂断)。
        """
        if not self.is_loaded():
            return "错误: 未加载音频"

        self._playing = True
        try:
            dev = sd.query_devices(device_index)
            self._log(f"  [音频] 输出设备: {dev['name']} (索引 {device_index})")
            with sd.OutputStream(
                samplerate=TARGET_RATE,
                channels=1,
                dtype="int16",
                device=device_index,
                blocksize=BLOCK_FRAMES,
            ) as stream:
                data = self._pcm
                total = len(data)
                for offset in range(0, total, BLOCK_FRAMES):
                    if self._playing is False:
                        return "中断"
                    if stop_cb and stop_cb():
                        self._log("  [音频] 收到停止信号, 中断播放")
                        return "中断"
                    block = data[offset:offset + BLOCK_FRAMES]
                    if len(block) < BLOCK_FRAMES:
                        # 尾部补零, 保持块大小一致
                        pad = np.zeros(BLOCK_FRAMES - len(block), dtype=np.int16)
                        block = np.concatenate([block, pad])
                    # sounddevice 的 write() 本身是阻塞式的, 没有 blocking 参数
                    stream.write(block)
            return "完成"
        except Exception as exc:
            return f"错误: {exc}"
        finally:
            self._playing = False

    def play_loop(self, device_index: int,
                  duration: float,
                  stop_cb: Optional[Callable[[], bool]] = None) -> str:
        """
        循环播放直到 duration 秒结束或 stop_cb 触发。
        duration <= 0 表示只播放一次。
        """
        if not self.is_loaded():
            return "错误: 未加载音频"

        self._playing = True
        start_time = 0.0
        try:
            dev = sd.query_devices(device_index)
            self._log(f"  [音频] 输出设备: {dev['name']} (索引 {device_index})")
            with sd.OutputStream(
                samplerate=TARGET_RATE,
                channels=1,
                dtype="int16",
                device=device_index,
                blocksize=BLOCK_FRAMES,
            ) as stream:
                while self._playing:
                    if stop_cb and stop_cb():
                        self._log("  [音频] 收到停止信号, 中断播放")
                        return "中断"

                    data = self._pcm
                    for offset in range(0, len(data), BLOCK_FRAMES):
                        if not self._playing:
                            return "中断"
                        if stop_cb and stop_cb():
                            return "中断"
                        block = data[offset:offset + BLOCK_FRAMES]
                        if len(block) < BLOCK_FRAMES:
                            pad = np.zeros(BLOCK_FRAMES - len(block), dtype=np.int16)
                            block = np.concatenate([block, pad])
                        stream.write(block)
                        start_time += BLOCK_FRAMES / TARGET_RATE
                        if 0 < duration <= start_time:
                            return "完成"
                    if duration <= 0:
                        return "完成"
            return "完成"
        except Exception as exc:
            return f"错误: {exc}"
        finally:
            self._playing = False

    def stop(self) -> None:
        self._playing = False
        if self._stream is not None:
            try:
                self._stream.stop()
            except Exception:
                pass
