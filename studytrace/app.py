from __future__ import annotations

import ctypes
import faulthandler
import hashlib
import logging
import os
import sys
import tempfile
import traceback
from pathlib import Path

from PySide6.QtCore import QThreadPool, QTimer, Qt
from PySide6.QtGui import QFont, QGuiApplication, QPixmapCache
from PySide6.QtNetwork import QLocalServer, QLocalSocket, QSslSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from . import win32
from .ui import icons, theme
from .context import AppContext
from .logging_setup import configure_logging, install_exception_hooks
from .paths import AppPaths, default_root
from .ui.main_window import MainWindow
from .ui.onboarding import OnboardingDialog
from .version import APP_NAME, __version__

log = logging.getLogger(__name__)


def _singleton_name(root: Path) -> str:
    digest = hashlib.sha1(str(root.resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return f"StudyTrace.Desktop.{digest}"


class StudyTraceApplication:
    def __init__(self, argv: list[str]):
        self.argv = argv
        self.smoke = "--smoke-test" in argv
        self.background = "--background" in argv
        self.paths = self._make_paths()
        self.paths.ensure()
        self.log_path = configure_logging(self.paths, verbose="--verbose" in argv)
        install_exception_hooks(self.paths)
        self._crash_fh = None
        try:
            self._crash_fh = open(self.paths.logs / "faulthandler.log", "a", encoding="utf-8")
            faulthandler.enable(self._crash_fh)
        except Exception:
            pass

        win32.set_process_dpi_awareness()
        win32.set_app_user_model_id()
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        self.app = QApplication(argv)
        # Select before any QNetworkAccessManager is constructed, including
        # onboarding and model discovery. Never disable certificate validation.
        if sys.platform == "win32":
            QSslSocket.setActiveBackend("schannel")
            log.info("Qt TLS backend: %s", QSslSocket.activeBackend())
        self.app.setApplicationName("StudyTrace")
        self.app.setOrganizationName("StudyTrace")
        self.app.setApplicationVersion(__version__)
        self.app.setDesktopFileName("StudyTrace")
        self.app.setWindowIcon(icons.app_icon())
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setStyle("Fusion")
        font = QFont("Microsoft YaHei UI", 9)
        self.app.setFont(font)
        self.app.setStyleSheet(theme.stylesheet())
        QPixmapCache.setCacheLimit(16 * 1024)  # 16 MB
        # Keep idle thread stacks from accumulating; image prep and capture use
        # their own dedicated one-thread pools.
        QThreadPool.globalInstance().setMaxThreadCount(1)
        QThreadPool.globalInstance().setExpiryTimeout(5000)

        self.ctx: AppContext | None = None
        self.window: MainWindow | None = None
        self.server: QLocalServer | None = None
        self._quitting = False
        self._context_closed = False
        self._smoke_ok = False

    def _make_paths(self) -> AppPaths:
        if self.smoke:
            root = Path(tempfile.mkdtemp(prefix="studytrace-smoke-"))
            return AppPaths(root)
        return AppPaths(default_root())

    # ------------------------------------------------------------------ boot
    def run(self) -> int:
        if "--version" in self.argv:
            try:
                print(f"{APP_NAME} {__version__}")
            except Exception:
                pass
            return 0
        if not self._acquire_single_instance():
            return 0
        try:
            self.ctx = AppContext(self.paths)
        except Exception as exc:
            log.exception("Database initialization failed")
            QMessageBox.critical(
                None, "学迹无法启动",
                f"本地数据库初始化失败：{type(exc).__name__}\n\n"
                f"数据目录：{self.paths.root}\n"
                "请先备份该目录，再删除损坏的 studytrace.db 后重启。",
            )
            return 1

        onboarding_complete = bool(self.ctx.db.setting("app.onboarding_complete", False))
        if not onboarding_complete and not self.smoke:
            dlg = OnboardingDialog(self.ctx)
            result = dlg.exec()
            if not dlg.completed and not dlg.skipped:
                log.info("Onboarding rejected; exiting")
                self._close_context()
                return 0
            onboarding_complete = True

        if self.ctx.previous_unclean and onboarding_complete and not self.smoke:
            box = QMessageBox()
            box.setWindowTitle("学迹 · 启动恢复")
            box.setText("上次退出可能未完成，已检查本地数据。")
            box.setInformativeText(
                f"已重新排队 {self.ctx.recovered_jobs} 个分析任务。若启动时反复退出，可选择本地恢复。"
                "这会停止屏幕记录并保存纯本地模式，可稍后在设置中重新开启。")
            normal = box.addButton("按原设置启动", QMessageBox.ButtonRole.RejectRole)
            local = box.addButton("停止记录并切换本地模式", QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(normal)
            box.exec()
            if box.clickedButton() == local:
                self.ctx.use_local_recovery()
                self.background = False

        self.window = MainWindow(self.ctx)
        self.window.quit_callback = self.request_quit
        self.window.restart_callback = self.restart
        self.app.aboutToQuit.connect(self._shutdown)
        if not self.background or not onboarding_complete:
            self.window.show()
        else:
            # Force native handle creation so power/session notifications and
            # the global hotkey are registered even when starting in the tray.
            self.window.winId()
        self.ctx.start()
        if self.smoke:
            QTimer.singleShot(6000, self._smoke_finish)
        exit_after = 0
        for arg in self.argv:
            if arg.startswith("--exit-after="):
                try:
                    exit_after = max(1, int(arg.split("=", 1)[1]))
                except ValueError:
                    exit_after = 0
        if exit_after:
            QTimer.singleShot(exit_after * 1000, self.request_quit)
        QTimer.singleShot(700, self._warm_native)
        log.info("StudyTrace %s started; data root=%s", __version__, self.paths.root)
        return self.app.exec()

    def _warm_native(self):
        if self.window and not self.window._native_registered:
            self.window._register_native()

    def _smoke_finish(self):
        if self.smoke:
            try:
                if sys.platform == "win32":
                    if QSslSocket.activeBackend() != "schannel" or not QSslSocket.supportsSsl():
                        raise RuntimeError("Windows Schannel unavailable")
                    if "openssl" in QSslSocket.availableBackends() and getattr(sys,"frozen",False):
                        raise RuntimeError("Unexpected Qt OpenSSL backend in Windows package")
                for page in ("plan","review","timeline","settings","data"):
                    self.window.navigate(page)
                if "--test-ocr" in self.argv:
                    from PIL import Image, ImageDraw, ImageFont
                    from .services.redaction import mask
                    img = Image.new("RGB",(600,150),"white")
                    ImageDraw.Draw(img).text((40,30),"13812345678",fill="black",font=ImageFont.truetype("arial.ttf",48))
                    if not mask(img):
                        raise RuntimeError("Test image was not masked")
            except Exception:
                log.exception("Packaged smoke test failed")
                self.request_quit()
                return
        self._smoke_ok = True
        self._write_smoke_result("ok")
        self.request_quit()

    # ------------------------------------------------------------------ single instance
    def _acquire_single_instance(self) -> bool:
        name = _singleton_name(self.paths.root)
        socket = QLocalSocket()
        socket.connectToServer(name)
        if socket.waitForConnected(350):
            socket.write(b"show")
            socket.waitForBytesWritten(350)
            socket.disconnectFromServer()
            log.info("Another StudyTrace instance is already running; focusing it")
            return False
        QLocalServer.removeServer(name)
        self.server = QLocalServer()
        if not self.server.listen(name):
            log.warning("Single-instance server could not listen: %s", self.server.errorString())
        else:
            self.server.newConnection.connect(self._on_new_connection)
        return True

    def _on_new_connection(self):
        if not self.server:
            return
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            if not sock:
                continue
            try:
                sock.readyRead.connect(sock.deleteLater)
                sock.waitForReadyRead(120)
                data = bytes(sock.readAll())
                if b"show" in data or not data:
                    if self.window:
                        self.window.show_window()
                sock.disconnectFromServer()
            except Exception:
                pass

    # ------------------------------------------------------------------ quit
    def restart(self):
        """Start a new process (possibly with a new data root) and exit."""
        from PySide6.QtCore import QProcess

        if getattr(sys, "frozen", False):
            program = sys.executable
            args: list[str] = []
        else:
            program = sys.executable
            args = [str(Path(__file__).resolve().parent.parent / "run.py")]
        # Release the single-instance pipe and global hotkey before the
        # replacement process starts, or the new process would fail to register
        # Ctrl+Shift+Space and appear to lose the shortcut.
        if self.window:
            self.window.prepare_shutdown()
        if self.server:
            self.server.close()
            self.server = None
        started = QProcess.startDetached(program, args)
        if isinstance(started, tuple):
            started = started[0]
        if not started:
            log.error("Could not start replacement process")
            QMessageBox.warning(
                None, "重启失败",
                "无法自动启动新进程。请手动双击 学迹.exe 重新打开；数据目录指针已经保存。",
            )
        QTimer.singleShot(250, self.request_quit)

    def request_quit(self):
        if self._quitting:
            return
        self._quitting = True
        log.info("Quit requested")
        if self.window:
            self.window.prepare_shutdown()
        QTimer.singleShot(0, self._quit_now)

    def _quit_now(self):
        self.app.quit()

    def _close_context(self):
        if self._context_closed:
            return
        self._context_closed = True
        if self.ctx:
            try:
                self.ctx.shutdown()
            except Exception:
                log.exception("Context shutdown failed")

    def _shutdown(self):
        self._close_context()
        if self.server:
            self.server.close()
        if self.smoke and not self._smoke_ok:
            self._write_smoke_result("failed")
        if self._crash_fh:
            try:
                faulthandler.disable()
                self._crash_fh.close()
            except Exception:
                pass

    def _write_smoke_result(self, status: str):
        text = f"{status} version={__version__} root={self.paths.root}\n"
        try:
            (self.paths.logs / "smoke-ok.txt").write_text(text, encoding="utf-8")
        except OSError:
            pass
        try:
            target = Path(tempfile.gettempdir()) / "studytrace-smoke-result.txt"
            target.write_text(text, encoding="utf-8")
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    # Avoid a double-click console window on Windows; the app is windowed.
    try:
        instance = StudyTraceApplication(argv)
    except Exception:
        try:
            path = Path(tempfile.gettempdir()) / "studytrace-startup-error.txt"
            path.write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise
    return instance.run()


if __name__ == "__main__":
    raise SystemExit(main())
