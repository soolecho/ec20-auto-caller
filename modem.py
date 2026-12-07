"""
EC20 AT 串口控制模块
负责: 打开串口、发送 AT 命令、拨号、检测接通/对方挂断、挂断。
所有耗时操作都避免阻塞主线程; 通话状态以 AT+CLCC 轮询为准, URC 作为辅助。
"""

import queue
import re
import threading
import time
from typing import List, Optional, Tuple

import serial
import serial.tools.list_ports


def list_serial_ports() -> List[str]:
    """返回本机可用串口列表, 如 ['COM3', 'COM15']。"""
    return [p.device for p in serial.tools.list_ports.comports()]


class Modem:
    """EC20 调制解调器封装。"""

    # URC 中代表呼叫结束的关键字 (ERROR 太宽泛, 不用它判断挂断)
    CALL_END_URCS = ("NO CARRIER", "VOICE CALL: END", "BUSY", "NO ANSWER",
                     "CME ERROR", "CMS ERROR")
    CALL_BEGIN_URCS = ("VOICE CALL: BEGIN",)
    RING_URCS = ("RING",)

    def __init__(self, port: str, baudrate: int = 115200, log_cb=None):
        self.port = port
        self.baudrate = baudrate
        self.log_cb = log_cb or (lambda msg: None)

        self.ser: Optional[serial.Serial] = None
        self._running = False
        self._reader: Optional[threading.Thread] = None
        self._resp_queue: queue.Queue = queue.Queue()
        self._urc_queue: queue.Queue = queue.Queue()
        self._write_lock = threading.Lock()
        self.dialed_number: str = ""      # 最近一次拨出的号码, 用于精确判断接通

    # ------------------------------------------------------------------ 日志
    def _log(self, msg: str) -> None:
        self.log_cb(msg)

    # -------------------------------------------------------------- 生命周期
    def open(self) -> None:
        if self.ser and self.ser.is_open:
            return
        # 新版 pyserial 的构造函数不接受 dtr/rts 关键字,
        # 先建未打开的对象并设置属性, 再 open, 避免部分板子上 DTR 触发模组复位。
        self.ser = serial.Serial(port=None, baudrate=self.baudrate, timeout=0.15,
                                 write_timeout=1, rtscts=False)
        self.ser.dtr = False
        self.ser.rts = False
        self.ser.port = self.port
        self.ser.open()
        self._running = True
        self._reader = threading.Thread(target=self._read_loop, daemon=True,
                                        name="modem-reader")
        self._reader.start()

        # 基础初始化: 关回显、开启详细错误、设置 CRLF
        self.send_command("ATE0", timeout=2)
        self.send_command("AT+CMEE=2", timeout=2)
        self._drain_urc()
        self._log(f"串口 {self.port} 已打开")

    def close(self) -> None:
        self._running = False
        if self.ser and self.ser.is_open:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        self._reader = None
        self._log("串口已关闭")

    def is_open(self) -> bool:
        return bool(self.ser and self.ser.is_open)

    def reader_alive(self) -> bool:
        """读线程是否存活。UAC 开启后 USB 重枚举会让读线程静默退出。"""
        return bool(self._reader and self._reader.is_alive())

    def reopen(self) -> None:
        """丢弃旧句柄并重新打开(用于 USB 重枚举后恢复)。"""
        self.close()
        self.open()

    # -------------------------------------------------------------- 串口读取
    def _read_loop(self) -> None:
        while self._running and self.ser and self.ser.is_open:
            try:
                raw = self.ser.readline()
            except Exception:
                break
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if not line:
                continue

            upper = line.upper()
            # 注意: 不要把 "OK" 当 URC, 它会污染响应队列
            is_urc = (upper.startswith("+CLCC:") or
                      any(k in upper for k in self.CALL_END_URCS) or
                      any(k in upper for k in self.CALL_BEGIN_URCS) or
                      any(k in upper for k in self.RING_URCS))

            # 所有行都进响应队列, 供当前命令消费
            self._resp_queue.put(line)
            if is_urc:
                self._urc_queue.put(line)
                self._log(f"  [URC] {line}")

    def _drain_resp(self) -> None:
        while not self._resp_queue.empty():
            try:
                self._resp_queue.get_nowait()
            except queue.Empty:
                break

    def _drain_urc(self) -> None:
        while not self._urc_queue.empty():
            try:
                self._urc_queue.get_nowait()
            except queue.Empty:
                break

    def pop_urc(self) -> Optional[str]:
        try:
            return self._urc_queue.get_nowait()
        except queue.Empty:
            return None

    # ------------------------------------------------------------ AT 命令收发
    def send_command(self, cmd: str, timeout: float = 3.0) -> List[str]:
        """发送一条 AT 命令并返回响应行列表。线程安全。"""
        if not self.is_open():
            raise RuntimeError("串口未打开")
        with self._write_lock:
            self._drain_resp()
            try:
                self.ser.write((cmd + "\r\n").encode("ascii"))
            except Exception as exc:
                raise RuntimeError(f"写串口失败: {exc}") from exc

            lines: List[str] = []
            deadline = time.time() + timeout
            while time.time() < deadline:
                try:
                    line = self._resp_queue.get(timeout=0.05)
                except queue.Empty:
                    continue
                lines.append(line)
                up = line.upper()
                if (up == "OK" or up == "ERROR" or
                        up.startswith("+CME ERROR") or up.startswith("+CMS ERROR") or
                        up == "NO CARRIER"):
                    break
            return lines

    @staticmethod
    def _ok(lines: List[str]) -> bool:
        return any(line.upper() == "OK" for line in lines)

    # -------------------------------------------------------------- 信息查询
    def query_model(self) -> str:
        lines = self.send_command("AT+QGMR", timeout=4)
        for line in lines:
            if line and not line.upper() in ("OK", "ERROR") and not line.startswith("+"):
                return line
        return "未知"

    def query_sim(self) -> str:
        """返回 SIM 状态描述。"""
        lines = self.send_command("AT+CPIN?", timeout=3)
        text = " ".join(lines).upper()
        if "READY" in text:
            return "SIM 就绪"
        if "SIM PIN" in text:
            return "需要 SIM PIN"
        if "ERROR" in text:
            return "未检测到 SIM / 异常"
        return "未知"

    def query_signal(self) -> str:
        lines = self.send_command("AT+CSQ", timeout=3)
        for line in lines:
            if line.startswith("+CSQ:"):
                m = re.search(r"\+CSQ:\s*(\d+),", line)
                if m:
                    val = int(m.group(1))
                    if val == 99:
                        return "无信号"
                    return f"{val}/31 (约 {-113 + val * 2} dBm)"
        return "未知"

    @staticmethod
    def _parse_usb_config(cfg_line: str) -> List[str]:
        """
        解析 +QCFG: "usbcfg",0x2C7C,0x0125,1,1,1,1,1,0,1
        注意: 字符串里的 "usbcfg" 是配置名, 不是参数, 写命令时不能带上,
        否则会变成 AT+QCFG="usbcfg","usbcfg",... 导致模组返回 ERROR。
        """
        body = cfg_line.split(":", 1)[-1].strip()
        parts = [p.strip() for p in body.split(",") if p.strip()]
        if parts and parts[0].strip('"').lower() == "usbcfg":
            parts = parts[1:]
        return parts

    def query_usb_config(self) -> Tuple[bool, str, bool]:
        """
        查询 USB 配置。返回 (固件是否支持UAC配置, 原始配置行, UAC位是否已开)。
        EC20 的 USBCFG 返回形如: +QCFG: "usbcfg",0x2C7C,0x0125,1,1,1,1,1,0,1
        共 9 个参数, 最后一位=1 表示 UAC 已启用。
        """
        lines = self.send_command('AT+QCFG="usbcfg"', timeout=4)
        cfg_line = next((l for l in lines if l.upper().startswith("+QCFG")), "")
        if not cfg_line:
            self._log("  查询 USB 配置失败")
            return False, "", False

        self._log(f"  当前 USB 配置: {cfg_line}")
        parts = self._parse_usb_config(cfg_line)
        # 形如: 0x2C7C | 0x0125 | 1 | 1 | 1 | 1 | 1 | 0 | 1  (共9项, 末位=UAC)
        if len(parts) < 9:
            self._log(f"  USBCFG 只有 {len(parts)} 个参数 (<9), 该固件不支持用 AT 开启 UAC")
            return False, cfg_line, False

        uac_on = parts[-1] == "1"
        self._log(f"  USB 配置共 {len(parts)} 项, UAC 位 = {parts[-1]} ({'已开' if uac_on else '未开'})")
        return True, cfg_line, uac_on

    def enable_uac(self) -> Tuple[bool, bool]:
        """
        开启 UAC 声卡。完整流程:
          1. 查询 USBCFG, 确认固件支持
          2. 若 UAC 位未开 -> 写入 USBCFG 最后一位=1, 需要重启模组
          3. 重启后发送 AT+QPCMV=1,2 启用语音路由
        返回 (是否完成配置, 是否需要用户重插 USB 后再次点击)。
        """
        supported, cfg_line, uac_on = self.query_usb_config()
        if not supported:
            self._log("  UAC 配置失败: 固件不支持或查询无响应")
            return False, False

        # 第一步: UAC 位未开 -> 写入配置
        if not uac_on:
            parts = self._parse_usb_config(cfg_line)
            parts[-1] = "1"                       # 最后一位 = UAC
            new_cfg = ",".join(parts)
            cmd = f'AT+QCFG="usbcfg",{new_cfg}'
            self._log(f"  写入 USB 配置: {cmd}")
            resp = self.send_command(cmd, timeout=5)
            ok = self._ok(resp)
            if not ok:
                self._log(f"  UAC 位写入失败, 模组返回: {' | '.join(resp) or '(无响应)'}")
                return False, False

            self._log("  USB 配置已写入, 正在重启模组使其生效 (AT+CFUN=1,1) ...")
            self.send_command("AT+CFUN=1,1", timeout=3)
            self._log("  模组已重启。请等待约 10 秒, 重插一次 USB, 然后再次点击'检测模组'按钮完成第二步。")
            return True, True                     # 配置成功, 但需要重插后再来一次

        # 第二步: UAC 位已开 -> 发送 QPCMV
        self._log("  UAC 位已开启, 发送 AT+QPCMV=1,2 ...")
        ok = self._ok(self.send_command("AT+QPCMV=1,2", timeout=4))
        if ok:
            self._log("  UAC 语音路由已开启 ✓")
            self._log("  请重新插拔 USB, 设备管理器 '声音、视频和游戏控制器' 下应出现 'AC Interface'")
        else:
            self._log("  AT+QPCMV=1,2 返回失败, 请确认模组为 CEFAG 语音版")
        return ok, False

    def ensure_audio_route(self) -> bool:
        """
        确保 UAC 语音路由已开启。

        注意: AT+QPCMV=1,2 断电/重启后不保存, 每次重插 USB 后都要重发。
        """
        def _read_route() -> str:
            for line in self.send_command("AT+QPCMV?", timeout=3):
                if line.upper().startswith("+QPCMV:"):
                    return line[7:].strip()
            return ""

        # 检测 3: AT 回读确认路由真的是 1,2, 而不是只看写入命令返回 OK
        current = _read_route()
        self._log(f"  [检测] 当前语音路由(QPCMV): {current or '未查询到'}")
        if current.replace(" ", "") == "1,2":
            self._log("  [检测] 语音路由回读确认 1,2 ✓")
            return True

        ok = self._ok(self.send_command("AT+QPCMV=1,2", timeout=4))
        if not ok:
            self._log("  ⚠ [检测] 开启语音路由失败 (请确认已开启 UAC 并重启过模组)")
            return False
        after = _read_route().replace(" ", "")
        # 写入 OK 后必须再回读一次确认生效, 防止命令被接受但路由未真正切换
        if after == "1,2":
            self._log(f"  [检测] 语音路由已开启并回读确认 ✓ (QPCMV={after})")
            return True
        self._log(f"  ⚠ [检测] 写入 QPCMV=1,2 返回 OK, 但回读为 "
                  f"'{after or '空'}', 路由未生效")
        return False

    # ---------------------------------------------------------------- 拨号控制
    def dial(self, number: str) -> Tuple[bool, str]:
        """
        发起呼叫。返回 (是否起呼成功, 响应摘要)。

        注意: 开启 UAC 后模组 USB 会重枚举, AT 串口的 OK 可能丢失,
        但 ATD 已经真正执行。因此不能只靠 OK 判断, 要用 AT+CLCC
        确认有没有"新出现的、拨给该号码的通话"。
        """
        self._drain_urc()
        number = re.sub(r"[^\d+]", "", number.strip())
        if not number:
            return False, "号码为空"

        # 拨号前的通话快照, 用于识别"新起呼"的那一路
        try:
            before = {c["idx"] for c in self.active_calls()}
        except Exception:
            before = set()

        if not self.reader_alive():
            self._log("  ⚠ 串口读线程已退出, 尝试重开串口...")
            try:
                self.reopen()
                self._log("  串口已重新打开")
            except Exception as exc:
                return False, f"串口读线程失效且重开失败: {exc}"

        cmd = f"ATD{number};"
        self._log(f"  发送拨号命令: {cmd}")
        lines = self.send_command(cmd, timeout=6)
        text = " | ".join(lines)
        up = text.upper()
        self._log(f"  ATD 原始响应: {text or '(空)'}")

        if "NO CARRIER" in up or "BUSY" in up:
            return False, text or "呼叫被拒绝"
        if "+CME ERROR" in up or "+CMS ERROR" in up:
            return False, text or "模组返回错误"

        ok = self._ok(lines)
        want = self._digits(number)
        # OK 丢失时, 用 CLCC 确认是否真的起呼了
        if not ok:
            try:
                for c in self.active_calls():
                    if c["idx"] in before:
                        continue
                    got = self._digits(c["num"])
                    if (not got or want.endswith(got) or got.endswith(want)):
                        ok = True
                        text = (text + " | " if text else "") + \
                               f"CLCC确认起呼(idx={c['idx']},stat={c['stat']})"
                        self._log(f"  OK 未收到, 但 CLCC 确认已起呼: {text}")
                        break
            except Exception as exc:
                self._log(f"  CLCC 确认失败: {exc}")

        if ok:
            self.dialed_number = number   # 供 is_connected() 精确匹配, 避免误判残留通话
        return ok, text or "无响应(可能USB重枚举)"

    def hangup(self) -> None:
        """挂断当前通话。"""
        self._log("  发送挂断命令: AT+CHUP")
        self.send_command("AT+CHUP", timeout=3)

    def active_calls(self) -> List[dict]:
        """返回当前通话列表。每项含 idx/dir/stat/num。"""
        lines = self.send_command("AT+CLCC", timeout=1.5)
        calls = []
        for line in lines:
            if not line.upper().startswith("+CLCC:"):
                continue
            parts = [p.strip().strip('"') for p in line[6:].split(",")]
            if len(parts) >= 3:
                calls.append({
                    "idx": parts[0],
                    "dir": parts[1],       # 0=主叫(MO), 1=被叫(MT)
                    "stat": parts[2],      # 0=active, 1=held, 2=dialing, 3=alerting, 4=incoming
                    "mode": parts[3] if len(parts) > 3 else "0",  # 0=语音
                    "num": parts[5] if len(parts) > 5 else "",
                })
        return calls

    @staticmethod
    def _digits(s: str) -> str:
        return re.sub(r"\D", "", s or "")

    def is_connected(self) -> bool:
        """
        是否已接通: 只认「自己拨出的主叫语音通话」且状态为 active。
        不能简单看 stat==0 —— 模块里可能残留被叫/数据通话 (dir=1, stat=0),
        会把拨号中的通话误判成已接通, 导致刚拨出去就挂断。
        """
        want = self._digits(self.dialed_number)
        for c in self.active_calls():
            if c["dir"] != "0" or c["stat"] != "0":
                continue
            if c["mode"] not in ("", "0"):
                continue
            got = self._digits(c["num"])
            # 号码可能带 +86 / 无号码, 用后缀匹配兼容
            if not want or not got or want.endswith(got) or got.endswith(want):
                return True
        return False

    def has_any_call(self) -> bool:
        """是否存在任何状态的通话 (dialing/alerting/active 等)。"""
        return len(self.active_calls()) > 0

    def wait_for_answer(self, timeout: float = 40.0,
                        stop_cb=None) -> Tuple[bool, str]:
        """等待接通。返回 (是否接通, 结束原因)。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if stop_cb and stop_cb():
                return False, "用户停止"

            # 先处理 URC
            urc = self.pop_urc()
            if urc:
                up = urc.upper()
                if any(k in up for k in self.CALL_END_URCS):
                    return False, f"呼叫失败 ({urc})"
                if any(k in up for k in self.CALL_BEGIN_URCS):
                    return True, "已接通"

            if self.is_connected():
                return True, "已接通"

            time.sleep(0.3)
        return False, "接通超时"

    def wait_for_call_end(self, max_duration: float,
                          stop_cb=None) -> str:
        """
        在通话中等待, 直到: 对方挂断 / 达到 max_duration / 用户停止。
        返回结束原因: '对端挂断' | '到达设定时长' | '用户停止'。
        """
        start = time.time()
        # 先清空旧 URC, 避免误判
        self._drain_urc()

        while True:
            if stop_cb and stop_cb():
                return "用户停止"

            urc = self.pop_urc()
            if urc and any(k in urc.upper() for k in self.CALL_END_URCS):
                self._log(f"  检测到对端挂断: {urc}")
                return "对端挂断"

            elapsed = time.time() - start
            if elapsed >= max_duration:
                return "到达设定时长"

            # 只用 CLCC 做兜底检测, 降低串口压力
            if not self.is_connected():
                return "对端挂断"

            time.sleep(0.4)
