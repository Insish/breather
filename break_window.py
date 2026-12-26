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
    work_seconds = load_settings()["work_seconds"]
    QTimer.singleShot(work_seconds * 1000, Qt.TimerType.PreciseTimer, show_reminder)


def show_reminder():
    global seconds_left, settings
    settings = load_settings()
    seconds_left = settings["break_seconds"]
    for screen in app.screens():
        break_windows.append(create_break_window(screen))
    idle_timer.start(1000)


def check_idle():
    try:
        if idle_milliseconds() < settings["idle_seconds"] * 1000:
            idle_timer.start(250)
            return
    except OSError as error:
        print(f"{error}. Starting break without idle detection.", file=sys.stderr)

    break_timer.start(1000)


def finish_break():
    if not break_windows:
        return
    idle_timer.stop()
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


def handle_command(client):
    command = bytes(client.read(1))
    if command == b"s":
        show_settings()
    elif command == b"x":
        finish_break()
    client.disconnectFromServer()


def accept_commands(server):
    while server.hasPendingConnections():
        client = server.nextPendingConnection()
        client.disconnected.connect(client.deleteLater)
        client.readyRead.connect(lambda client=client: handle_command(client))
        if client.bytesAvailable():
            handle_command(client)


def start_server(app, *, skip_break):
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
            client.write(b"x" if skip_break else b"s")
            if not client.waitForBytesWritten(500):
                raise RuntimeError(client.errorString())
            client.disconnectFromServer()
            return None

        if client.error() not in (
            QLocalSocket.LocalSocketError.ServerNotFoundError,
            QLocalSocket.LocalSocketError.ConnectionRefusedError,
        ):
            raise RuntimeError(client.errorString())

        if skip_break:
            return None

        QLocalServer.removeServer(socket_path)
        server = QLocalServer(app)
        if not server.listen(socket_path):
            raise RuntimeError(server.errorString())
        server.newConnection.connect(lambda: accept_commands(server))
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
        server = start_server(app, skip_break="--skip" in sys.argv)
    except RuntimeError as error:
        sys.exit(f"breather: {error}")
    if server is None:
        sys.exit(0)

    break_timer = QTimer(app)
    break_timer.timeout.connect(update_labels)
    idle_timer = QTimer(app)
    idle_timer.setSingleShot(True)
    idle_timer.setTimerType(Qt.TimerType.PreciseTimer)
    idle_timer.timeout.connect(check_idle)
    start_work()
    if "--background" not in sys.argv:
        show_settings()
    sys.exit(app.exec())
