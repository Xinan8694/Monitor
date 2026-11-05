"""Minimal Windows notification-area icon, implemented with the standard library."""
import ctypes
import threading

if hasattr(ctypes, "WINFUNCTYPE"):
    _CALL = ctypes.WINFUNCTYPE
else:  # allows importing and testing this module off Windows
    _CALL = ctypes.CFUNCTYPE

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
NIF_INFO = 0x00000010
NIIF_INFO = 0x00000001

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_GRAYED = 0x00000001
TPM_RETURNCMD = 0x00000100
TPM_RIGHTBUTTON = 0x00000002

IDI_ERROR = 32513
IDI_WARNING = 32515
IDI_INFORMATION = 32516

CMD_STATUS = 1001
CMD_DETAILS = 1002
CMD_TOGGLE_AUTOSTART = 1003
CMD_EXIT = 1004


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
    """Small tray icon with status tooltip and a minimal context menu."""
    def __init__(self, startup_enabled=True, on_toggle_autostart=None):
        if __import__("sys").platform != "win32":
            raise OSError("Windows notification area is only available on Windows")
        self._lock = threading.RLock()
        self._status = "正在启动 HDR OSD"
        self._kind = "warn"
        self._startup_enabled = startup_enabled
        self._on_toggle_autostart = on_toggle_autostart
        self._added = False
        self._closed = False
        self._class_name = "MonitorHdrOsmTrayWindow"
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._setup_api()
        self._hinstance = self._kernel32.GetModuleHandleW(None)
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
        self._shell32.Shell_NotifyIconW.argtypes = [DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        self._shell32.Shell_NotifyIconW.restype = ctypes.c_int

    def _apply_icon_and_tip(self):
        icon_id = {"ok": IDI_INFORMATION, "warn": IDI_WARNING, "error": IDI_ERROR}.get(
            self._kind, IDI_WARNING
        )
        self._nid.hIcon = self._user32.LoadIconW(None, ctypes.c_void_p(icon_id))
        self._nid.szTip = self._status[:127]

    @property
    def startup_enabled(self):
        with self._lock:
            return self._startup_enabled

    def set_startup_enabled(self, enabled):
        with self._lock:
            self._startup_enabled = bool(enabled)

    def update(self, status, kind="warn"):
        with self._lock:
            if self._closed:
                return
            status = str(status).replace("\n", " | ")[:127]
            changed = status != self._status or kind != self._kind
            self._status, self._kind = status, kind
            if not changed or not self._added:
                return
            self._apply_icon_and_tip()
            self._nid.uFlags = NIF_ICON | NIF_TIP
            self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))
            self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP

    def notify(self, title, message, kind="info"):
        with self._lock:
            if self._closed or not self._added:
                return
            self._nid.szInfoTitle = str(title)[:63]
            self._nid.szInfo = str(message).replace("\n", " ")[:255]
            self._nid.uTimeoutOrVersion = 5000
            self._nid.dwInfoFlags = {"info": NIIF_INFO, "warn": 2, "error": 3}.get(kind, NIIF_INFO)
            self._nid.uFlags = NIF_INFO
            self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))
            self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP

    def _show_menu(self):
        menu = self._user32.CreatePopupMenu()
        if not menu:
            return
        with self._lock:
            status = self._status
            startup = self._startup_enabled
        self._user32.AppendMenuW(menu, MF_STRING | MF_GRAYED, CMD_STATUS, status)
        self._user32.AppendMenuW(menu, MF_STRING, CMD_DETAILS, "查看当前状态")
        self._user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        self._user32.AppendMenuW(menu, MF_STRING | MF_GRAYED, CMD_STATUS + 1,
                                 "自动跟随 Windows HDR：始终开启")
        self._user32.AppendMenuW(
            menu, MF_STRING, CMD_TOGGLE_AUTOSTART,
            "关闭开机自启" if startup else "开启开机自启",
        )
        self._user32.AppendMenuW(menu, MF_STRING, CMD_EXIT, "退出并清理")
        point = POINT()
        self._user32.GetCursorPos(ctypes.byref(point))
        self._user32.SetForegroundWindow(self._hwnd)
        command = self._user32.TrackPopupMenu(
            menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, point.x, point.y, 0, self._hwnd, None
        )
        self._user32.DestroyMenu(menu)
        if command == CMD_DETAILS:
            self.notify("HDR OSD 状态", status)
        elif command == CMD_TOGGLE_AUTOSTART:
            enabled = not startup
            success = bool(self._on_toggle_autostart and self._on_toggle_autostart())
            if success:
                self.set_startup_enabled(enabled)
            message = ("已开启开机自启" if enabled else "已关闭开机自启") if success else "开机自启设置失败"
            self.notify("HDR OSD", message, "info" if success else "error")
        elif command == CMD_EXIT:
            self._user32.PostQuitMessage(0)

    def _window_proc(self, hwnd, message, wparam, lparam):
        if message == WM_APP_TRAY:
            event = lparam & 0xFFFF
            if event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                self._show_menu()
            elif event == WM_LBUTTONDBLCLK:
                self.notify("HDR OSD 状态", self._status)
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
