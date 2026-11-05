"""Small Win32 notification-area icon for the HDR/SDR tray monitor."""
import ctypes
import os
import sys
import threading

_CALL = ctypes.WINFUNCTYPE if hasattr(ctypes, "WINFUNCTYPE") else ctypes.CFUNCTYPE

DWORD = ctypes.c_uint32
UINT = ctypes.c_uint32
INT = ctypes.c_int32
HANDLE = ctypes.c_void_p
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
LRESULT = ctypes.c_ssize_t

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_APP_TRAY = 0x8001
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B
WM_LBUTTONDBLCLK = 0x0203

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_GRAYED = 0x00000001
TPM_RETURNCMD = 0x00000100
TPM_RIGHTBUTTON = 0x00000002

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
IDI_ERROR = 32513
IDI_WARNING = 32515
IDI_INFORMATION = 32516
CMD_STATUS = 1001
CMD_EXIT = 1002


class POINT(ctypes.Structure):
    _fields_ = [("x", INT), ("y", INT)]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", HANDLE), ("message", UINT), ("wParam", WPARAM),
                ("lParam", LPARAM), ("time", DWORD), ("pt", POINT),
                ("lPrivate", DWORD)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", DWORD), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", DWORD), ("hWnd", HANDLE), ("uID", UINT), ("uFlags", UINT),
        ("uCallbackMessage", UINT), ("hIcon", HANDLE), ("szTip", ctypes.c_wchar * 128),
        ("dwState", DWORD), ("dwStateMask", DWORD), ("szInfo", ctypes.c_wchar * 256),
        ("uTimeoutOrVersion", UINT), ("szInfoTitle", ctypes.c_wchar * 64),
        ("dwInfoFlags", DWORD), ("guidItem", GUID), ("hBalloonIcon", HANDLE),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", UINT), ("lpfnWndProc", HANDLE), ("cbClsExtra", INT),
                ("cbWndExtra", INT), ("hInstance", HANDLE), ("hIcon", HANDLE),
                ("hCursor", HANDLE), ("hbrBackground", HANDLE),
                ("lpszMenuName", ctypes.c_wchar_p), ("lpszClassName", ctypes.c_wchar_p)]


_WNDPROC = _CALL(LRESULT, HANDLE, UINT, WPARAM, LPARAM)


class WindowsTray:
    """A tiny tray icon: S for SDR, H for HDR, with only status and exit in its menu."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Windows notification area is only available on Windows")
        self._lock = threading.RLock()
        self._status = "Windows HDR 状态读取中"
        self._mode = None
        self._kind = "warn"
        self._added = False
        self._closed = False
        self._class_name = "MonitorHdrOsmTrayWindow"
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._setup_api()
        self._icons, self._owned_icons = self._load_icons()
        self._hinstance = self._kernel32.GetModuleHandleW(None)
        self._taskbar_created = 0
        self._wndproc = _WNDPROC(self._window_proc)
        wc = WNDCLASSW()
        wc.style = 0x0008  # CS_DBLCLKS
        wc.lpfnWndProc = ctypes.cast(self._wndproc, HANDLE)
        wc.hInstance = self._hinstance
        wc.lpszClassName = self._class_name
        atom = self._user32.RegisterClassW(ctypes.byref(wc))
        if not atom and ctypes.get_last_error() != 1410:  # class already registered
            raise ctypes.WinError(ctypes.get_last_error())
        self._hwnd = self._user32.CreateWindowExW(
            0, self._class_name, "HDR OSD", 0, 0, 0, 0, 0,
            None, None, self._hinstance, None,
        )
        if not self._hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self._taskbar_created = self._user32.RegisterWindowMessageW("TaskbarCreated")
        self._nid = NOTIFYICONDATAW()
        self._nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        self._nid.hWnd = self._hwnd
        self._nid.uID = 1
        self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        self._nid.uCallbackMessage = WM_APP_TRAY
        self._apply_icon_and_tip()
        if not self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._added = True

    def _setup_api(self):
        P = HANDLE
        self._kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        self._kernel32.GetModuleHandleW.restype = P
        self._user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        self._user32.RegisterClassW.restype = ctypes.c_uint16
        self._user32.RegisterWindowMessageW.argtypes = [ctypes.c_wchar_p]
        self._user32.RegisterWindowMessageW.restype = UINT
        self._user32.CreateWindowExW.argtypes = [DWORD, ctypes.c_wchar_p, ctypes.c_wchar_p,
            DWORD, INT, INT, INT, INT, P, P, P, P]
        self._user32.CreateWindowExW.restype = P
        self._user32.DefWindowProcW.argtypes = [P, UINT, WPARAM, LPARAM]
        self._user32.DefWindowProcW.restype = LRESULT
        self._user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), P, UINT, UINT]
        self._user32.GetMessageW.restype = INT
        self._user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
        self._user32.TranslateMessage.restype = ctypes.c_int
        self._user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
        self._user32.DispatchMessageW.restype = LRESULT
        self._user32.PostQuitMessage.argtypes = [INT]
        self._user32.PostQuitMessage.restype = None
        self._user32.CreatePopupMenu.argtypes = []
        self._user32.CreatePopupMenu.restype = P
        self._user32.AppendMenuW.argtypes = [P, UINT, WPARAM, ctypes.c_wchar_p]
        self._user32.AppendMenuW.restype = ctypes.c_int
        self._user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        self._user32.GetCursorPos.restype = ctypes.c_int
        self._user32.SetForegroundWindow.argtypes = [P]
        self._user32.SetForegroundWindow.restype = ctypes.c_int
        self._user32.TrackPopupMenu.argtypes = [P, UINT, INT, INT, INT, P, P]
        self._user32.TrackPopupMenu.restype = UINT
        self._user32.DestroyMenu.argtypes = [P]
        self._user32.DestroyMenu.restype = ctypes.c_int
        self._user32.DestroyWindow.argtypes = [P]
        self._user32.DestroyWindow.restype = ctypes.c_int
        self._user32.LoadIconW.argtypes = [P, P]
        self._user32.LoadIconW.restype = P
        self._user32.LoadImageW.argtypes = [P, ctypes.c_wchar_p, UINT, INT, INT, UINT]
        self._user32.LoadImageW.restype = P
        self._user32.DestroyIcon.argtypes = [P]
        self._user32.DestroyIcon.restype = ctypes.c_int
        self._shell32.Shell_NotifyIconW.argtypes = [DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        self._shell32.Shell_NotifyIconW.restype = ctypes.c_int

    def _load_icons(self):
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
        icons, owned = {}, []
        for key, filename, fallback in (
            ("sdr", "sdr.ico", IDI_INFORMATION),
            ("hdr", "hdr.ico", IDI_WARNING),
            ("unknown", "unknown.ico", IDI_ERROR),
        ):
            path = os.path.join(base, filename)
            icon = None
            if os.path.isfile(path):
                icon = self._user32.LoadImageW(
                    None, path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
                )
                if icon:
                    owned.append(icon)
            if not icon:
                icon = self._user32.LoadIconW(None, ctypes.c_void_p(fallback))
            icons[key] = icon
        return icons, owned

    def _icon_key(self):
        return self._mode if self._mode in ("sdr", "hdr") else "unknown"

    def _apply_icon_and_tip(self):
        self._nid.hIcon = self._icons[self._icon_key()]
        self._nid.szTip = self._status[:127]

    def update(self, status, kind="warn", mode=None):
        with self._lock:
            if self._closed:
                return
            status = str(status).replace("\n", " | ")[:127]
            changed = status != self._status or kind != self._kind or mode != self._mode
            self._status, self._kind, self._mode = status, kind, mode
            if not changed or not self._added:
                return
            self._apply_icon_and_tip()
            self._nid.uFlags = NIF_ICON | NIF_TIP
            self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))
            self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP

    def _show_menu(self):
        menu = self._user32.CreatePopupMenu()
        if not menu:
            return
        with self._lock:
            status = self._status
        self._user32.AppendMenuW(menu, MF_STRING | MF_GRAYED, CMD_STATUS, status)
        self._user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        self._user32.AppendMenuW(menu, MF_STRING, CMD_EXIT, "退出并清理")
        point = POINT()
        self._user32.GetCursorPos(ctypes.byref(point))
        self._user32.SetForegroundWindow(self._hwnd)
        command = self._user32.TrackPopupMenu(
            menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, point.x, point.y, 0, self._hwnd, None
        )
        self._user32.DestroyMenu(menu)
        if command == CMD_EXIT:
            self._user32.PostQuitMessage(0)

    def _window_proc(self, hwnd, message, wparam, lparam):
        if self._taskbar_created and message == self._taskbar_created:
            if self._added:
                self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
            self._apply_icon_and_tip()
            self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            self._added = bool(self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid)))
            return 0
        if message == WM_APP_TRAY:
            event = lparam & 0xFFFF
            if event in (WM_RBUTTONUP, WM_CONTEXTMENU, WM_LBUTTONDBLCLK):
                self._show_menu()
            return 0
        if message == WM_CLOSE:
            self._user32.DestroyWindow(hwnd)
            return 0
        if message == WM_DESTROY:
            if self._added:
                self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                self._added = False
            self._user32.PostQuitMessage(0)
            return 0
        return self._user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def run(self):
        message = MSG()
        while True:
            result = self._user32.GetMessageW(ctypes.byref(message), None, 0, 0)
            if result <= 0:
                break
            self._user32.TranslateMessage(ctypes.byref(message))
            self._user32.DispatchMessageW(ctypes.byref(message))

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
        if self._hwnd:
            self._user32.DestroyWindow(self._hwnd)
            self._hwnd = None
        for icon in self._owned_icons:
            self._user32.DestroyIcon(icon)
        self._owned_icons.clear()
