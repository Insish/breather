import atexit
import ctypes as ct
from functools import cache


class XScreenSaverInfo(ct.Structure):
    # Field order and sizes follow X11/extensions/scrnsaver.h.
    _fields_ = [
        ("window", ct.c_ulong),
        ("state", ct.c_int),
        ("kind", ct.c_int),
        ("til_or_since", ct.c_ulong),
        ("idle", ct.c_ulong),
        ("event_mask", ct.c_ulong),
    ]


@cache
def _connect():
    x11 = ct.CDLL("libX11.so.6")
    xss = ct.CDLL("libXss.so.1")
    x11.XOpenDisplay.argtypes = [ct.c_char_p]
    x11.XOpenDisplay.restype = ct.c_void_p
    x11.XCloseDisplay.argtypes = [ct.c_void_p]
    x11.XDefaultRootWindow.argtypes = [ct.c_void_p]
    x11.XDefaultRootWindow.restype = ct.c_ulong
    xss.XScreenSaverQueryInfo.argtypes = [
        ct.c_void_p, ct.c_ulong, ct.POINTER(XScreenSaverInfo)
    ]
    xss.XScreenSaverQueryInfo.restype = ct.c_int

    display = x11.XOpenDisplay(None)
    if not display:
        raise OSError("Cannot connect to X11")
    atexit.register(x11.XCloseDisplay, display)
    return xss, display, x11.XDefaultRootWindow(display)


def idle_milliseconds() -> int:
    xss, display, root = _connect()
    info = XScreenSaverInfo()
    if not xss.XScreenSaverQueryInfo(display, root, ct.byref(info)):
        raise OSError("Cannot read idle time from X11")
    return info.idle
