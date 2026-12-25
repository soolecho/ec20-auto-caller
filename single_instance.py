"""
单实例锁 (基于 Qt 本地套接字, 无需额外依赖)

保证同一用户下只运行一个程序实例：
- 第一个实例监听一个本地管道
- 再次启动的实例连上管道, 发送 "show" 唤醒已有窗口后自行退出
- 程序崩溃后残留的管道会自动清理, 不会导致下次无法启动
"""

from PyQt6.QtNetwork import QLocalServer, QLocalSocket

SERVER_NAME = "EC20_Auto_Caller_ByChunfengYuLu_SingleInstance"


class SingleInstance:
    """单实例守卫。必须在 QApplication 创建之后调用 acquire()。"""

    def __init__(self, on_activate=None):
        self._server = None
        self._on_activate = on_activate

    def acquire(self) -> bool:
        """
        返回 True: 本进程是唯一实例, 继续运行。
        返回 False: 已有实例在运行, 已通知它显示窗口, 本进程应立即退出。
        """
        probe = QLocalSocket()
        probe.connectToServer(SERVER_NAME)
        if probe.waitForConnected(300):
            try:
                probe.write(b"show")
                probe.flush()
                probe.waitForBytesWritten(300)
            except Exception:
                pass
            probe.disconnectFromServer()
            return False

        # 清理上次异常退出残留的失效管道
        QLocalServer.removeServer(SERVER_NAME)
        server = QLocalServer()
        if not server.listen(SERVER_NAME):
            # 极少数权限异常时放行, 避免程序完全起不来
            return True
        server.newConnection.connect(self._on_new_connection)
        self._server = server
        return True

    def _on_new_connection(self) -> None:
        conn = self._server.nextPendingConnection()
        if not conn:
            return

        def _ready():
            try:
                data = bytes(conn.readAll())
            except Exception:
                data = b""
            conn.close()
            if b"show" in data and self._on_activate:
                self._on_activate()

        conn.readyRead.connect(_ready)
