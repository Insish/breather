#!/usr/bin/env python3

import argparse
import os
import signal
import socket
import sys
import time
from pathlib import Path


def parse_command():
    parser = argparse.ArgumentParser()
    parser.color = False
    actions = parser.add_mutually_exclusive_group()
    for short, name, description in (
        ("b", "background", "start without opening settings"),
        ("s", "skip", "skip the current break"),
        ("p", "pause", "pause or resume the work timer"),
        ("w", "watch", "stream the time until the next break"),
        ("r", "restart", "restart breather and open settings"),
        ("q", "stop", "stop breather"),
    ):
        actions.add_argument(f"-{short}", f"--{name}", dest="command",
                             action="store_const", const=name, help=description)
    args, qt_args = parser.parse_known_args()
    return args.command or "settings", [sys.argv[0], *qt_args]


def run_client(command):
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/runtime-{os.getuid()}"
    path = os.path.join(runtime_dir, "breather.sock")
    while True:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.connect(path)
                client.sendall(f"{command}\n".encode())
                if command == "pause":
                    return
                with client.makefile(encoding="utf-8") as stream:
                    for line in stream:
                        print(line, end="", flush=True)
        except (FileNotFoundError, ConnectionError):
            if command == "pause":
                return
        print("", flush=True)
        time.sleep(2)


# Keep the bar client independent of Qt and the display server.
if __name__ == "__main__":
    command, qt_args = parse_command()
    if command in ("watch", "pause"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        run_client(command)
        sys.exit(0)


from PyQt6.QtWidgets import QApplication, QLabel, QWidget, QVBoxLayout
from PyQt6.QtCore import QElapsedTimer, QLockFile, QStandardPaths, QTimer, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from config import load_settings
from idle_time import idle_milliseconds
from settings_window import SettingsWindow
from timer import format_time

RESTART_EXIT_CODE = 10
watchers = set()
paused_ms = None
seconds_left = 0
extra_time = QElapsedTimer()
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
    work_timer.start(load_settings()["work_seconds"] * 1000)
    publish_time()


def toggle_pause():
    global paused_ms
    if paused_ms is not None:
        work_timer.start(paused_ms)
        paused_ms = None
    elif work_timer.isActive():
        paused_ms = work_timer.remainingTime()
        work_timer.stop()
    publish_time()


def publish_time():
    watch_timer.stop()
    if not watchers:
        return
    remaining = paused_ms if paused_ms is not None else max(0, work_timer.remainingTime())
    message = f"{format_time((remaining + 999) // 1000)}\n".encode()
    for client in watchers.copy():
        if client.bytesToWrite() == 0:
            client.write(message)
    if work_timer.isActive() and remaining > 1000:
        watch_timer.start(remaining % 1000 or 1000)


def show_reminder():
    global seconds_left, settings
    publish_time()
    settings = load_settings()
    seconds_left = settings["break_seconds"]
    for screen in app.screens():
        break_windows.append(create_break_window(screen))
    idle_timer.start(1000)


def check_idle():
    if seconds_left == 0:
        check_return()
        return

    try:
        if idle_milliseconds() < settings["idle_seconds"] * 1000:
            idle_timer.start(250)
            return
    except OSError as error:
        print(f"{error}. Starting break without idle detection.", file=sys.stderr)

    break_timer.start(1000)


def check_return():
    elapsed_ms = extra_time.elapsed()
    try:
        # A shorter idle interval means input occurred after the countdown ended.
        if idle_milliseconds() < elapsed_ms:
            finish_break()
            return
    except OSError as error:
        print(f"{error}. Ending break.", file=sys.stderr)
        finish_break()
        return

    seconds = elapsed_ms // 1000
    for _, time_label in break_windows:
        time_label.setText(format_time(seconds))
    idle_timer.start(100)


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
        break_timer.stop()
        extra_time.start()
        idle_timer.start(100)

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
    if not client.canReadLine():
        return
    command = bytes(client.readLine()).strip()
    if command == b"watch":
        watchers.add(client)
        client.disconnected.connect(lambda: watchers.discard(client))
        publish_time()
        return
    client.disconnectFromServer()
    if command == b"settings":
        show_settings()
    elif command == b"skip":
        finish_break()
    elif command == b"pause":
        toggle_pause()
    elif command == b"stop":
        app.quit()
    elif command == b"restart":
        app.exit(RESTART_EXIT_CODE)


def accept_commands(server):
    while server.hasPendingConnections():
        client = server.nextPendingConnection()
        client.disconnected.connect(client.deleteLater)
        client.readyRead.connect(lambda client=client: handle_command(client))
        if client.bytesAvailable():
            handle_command(client)


def start_server(app, command):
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
            client.write(f"{command}\n".encode())
            if client.bytesToWrite() and not client.waitForBytesWritten(500):
                raise RuntimeError(client.errorString())
            client.disconnectFromServer()
            return None

        if client.error() not in (
            QLocalSocket.LocalSocketError.ServerNotFoundError,
            QLocalSocket.LocalSocketError.ConnectionRefusedError,
        ):
            raise RuntimeError(client.errorString())

        if command in ("skip", "stop"):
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
    app = QApplication(qt_args)
    app.setApplicationName("breather")
    app.setDesktopFileName("breather")
    app.setQuitOnLastWindowClosed(False)
    try:
        server = start_server(app, command)
    except RuntimeError as error:
        sys.exit(f"breather: {error}")
    if server is None:
        sys.exit(0)

    work_timer = QTimer(app)
    work_timer.setTimerType(Qt.TimerType.PreciseTimer)
    work_timer.setSingleShot(True)
    work_timer.timeout.connect(show_reminder)
    watch_timer = QTimer(app)
    watch_timer.setTimerType(Qt.TimerType.PreciseTimer)
    watch_timer.setSingleShot(True)
    watch_timer.timeout.connect(publish_time)
    break_timer = QTimer(app)
    break_timer.setTimerType(Qt.TimerType.PreciseTimer)
    break_timer.timeout.connect(update_labels)
    idle_timer = QTimer(app)
    idle_timer.setSingleShot(True)
    idle_timer.setTimerType(Qt.TimerType.PreciseTimer)
    idle_timer.timeout.connect(check_idle)
    start_work()
    if command != "background":
        show_settings()
    exit_code = app.exec()
    if exit_code == RESTART_EXIT_CODE:
        os.execv(sys.executable, [sys.executable, *qt_args])
    sys.exit(exit_code)
