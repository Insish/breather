import signal
import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication, QLabel, QWidget, QVBoxLayout
from PyQt6.QtCore import QLockFile, QStandardPaths, QTimer, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from config import load_settings
from idle_time import idle_milliseconds
from settings_window import SettingsWindow
from timer import format_time

seconds_left = 0
break_windows = []
settings_window = None


class BreakWindow(QWidget):
    def paintEvent(self, event):
        background = QColor(0, 0, 0, round(255 * settings["dim_percent"] / 100))
        with QPainter(self) as painter:
            painter.fillRect(event.rect(), background)


def create_break_window(screen):
    window = BreakWindow()
    window.setWindowFlag(Qt.WindowType.X11BypassWindowManagerHint, True)
    window.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    window.setWindowFlag(Qt.WindowType.WindowTransparentForInput, True)
    window.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    window.setStyleSheet(
        "QLabel { color: white; background: transparent; font-size: 19px; }"
        "QLabel#title { font-size: 22px; font-weight: bold; }"
    )
    window.setWindowTitle("breather-break-overlay")
    window.setScreen(screen)
    window.setGeometry(screen.geometry())

    title = QLabel("breather")
    title.setObjectName("title")
    time_label = QLabel(format_time(seconds_left))
    layout = QVBoxLayout(window)
    layout.addStretch()
    layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignHCenter)
    layout.addWidget(time_label, alignment=Qt.AlignmentFlag.AlignHCenter)
    layout.addStretch()
    window.show()
    return window, time_label


def start_work():
    work_minutes = load_settings()["work_minutes"]
    QTimer.singleShot(work_minutes * 60_000, Qt.TimerType.PreciseTimer, show_reminder)


def show_reminder():
    global seconds_left, settings
    settings = load_settings()
    seconds_left = settings["break_minutes"] * 60
    for screen in app.screens():
        break_windows.append(create_break_window(screen))
    QTimer.singleShot(1000, Qt.TimerType.PreciseTimer, check_idle)


def check_idle():
    try:
        if idle_milliseconds() < settings["idle_seconds"] * 1000:
            QTimer.singleShot(250, check_idle)
            return
    except OSError as error:
        print(f"{error}. Starting break without idle detection.", file=sys.stderr)

    break_timer.start(1000)


def finish_break():
    break_timer.stop()
    for window, _ in break_windows:
        window.close()
    break_windows.clear()
    start_work()


def update_labels():
    global seconds_left
    seconds_left -= 1
    if seconds_left == 0:
        finish_break()
        return

    for _, time_label in break_windows:
        time_label.setText(format_time(seconds_left))


def show_settings():
    global settings_window
    if settings_window is None or not settings_window.isVisible():
        settings_window = SettingsWindow()
    settings_window.showNormal()
    settings_window.raise_()
    settings_window.activateWindow()


def handle_launch(server):
    while server.hasPendingConnections():
        server.nextPendingConnection().deleteLater()
    show_settings()


def start_server(app):
    runtime_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation)
    if not runtime_dir:
        raise RuntimeError("No user runtime directory available")
    socket_path = str(Path(runtime_dir) / "breather.sock")

    # Serialize the connection check and stale socket cleanup.
    lock = QLockFile(socket_path + ".lock")
    if not lock.tryLock(2000):
        raise RuntimeError("Could not acquire the breather startup lock")

    try:
        client = QLocalSocket()
        client.connectToServer(socket_path)
        if client.waitForConnected(500):
            client.disconnectFromServer()
            return None

        if client.error() not in (
            QLocalSocket.LocalSocketError.ServerNotFoundError,
            QLocalSocket.LocalSocketError.ConnectionRefusedError,
        ):
            raise RuntimeError(client.errorString())

        QLocalServer.removeServer(socket_path)
        server = QLocalServer(app)
        if not server.listen(socket_path):
            raise RuntimeError(server.errorString())
        server.newConnection.connect(lambda: handle_launch(server))
        app.aboutToQuit.connect(server.close)
        return server
    finally:
        lock.unlock()


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    app.setApplicationName("breather")
    app.setDesktopFileName("breather")
    app.setQuitOnLastWindowClosed(False)
    try:
        server = start_server(app)
    except RuntimeError as error:
        sys.exit(f"breather: {error}")
    if server is None:
        sys.exit(0)

    break_timer = QTimer(app)
    break_timer.timeout.connect(update_labels)
    start_work()
    if "--background" not in sys.argv:
        show_settings()
    sys.exit(app.exec())
