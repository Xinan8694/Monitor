"""Minimal Win32 tray icon using the Windows Segoe UI font."""
import ctypes
import sys
import threading

_CALL = ctypes.WINFUNCTYPE if hasattr(ctypes, "WINFUNCTYPE") else ctypes.CFUNCTYPE

DWORD = ctypes.c_uint32
WORD = ctypes.c_uint16
LONG = ctypes.c_int32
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
TPM_RETURNCMD = 0x00000100
TPM_RIGHTBUTTON = 0x00000002

CMD_CLOSE = 1001
ICON_SIZE = 32
FONT_FACE = "Segoe UI"
COLOR_WINDOWTEXT = 8
DIB_RGB_COLORS = 0
BI_RGB = 0
ANTIALIASED_QUALITY = 4
DEFAULT_CHARSET = 1
DT_CENTER = 0x00000001
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
DT_NOPREFIX = 0x00000800


class POINT(ctypes.Structure):
    _fields_ = [("x", INT), ("y", INT)]


class RECT(ctypes.Structure):
    _fields_ = [("left", LONG), ("top", LONG), ("right", LONG), ("bottom", LONG)]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", HANDLE), ("message", UINT), ("wParam", WPARAM),
                ("lParam", LPARAM), ("time", DWORD), ("pt", POINT),
                ("lPrivate", DWORD)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", DWORD), ("Data2", WORD),
                ("Data3", WORD), ("Data4", ctypes.c_ubyte * 8)]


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


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", DWORD), ("biWidth", LONG), ("biHeight", LONG),
                ("biPlanes", WORD), ("biBitCount", WORD), ("biCompression", DWORD),
                ("biSizeImage", DWORD), ("biXPelsPerMeter", LONG),
                ("biYPelsPerMeter", LONG), ("biClrUsed", DWORD),
                ("biClrImportant", DWORD)]


class RGBQUAD(ctypes.Structure):
    _fields_ = [("rgbBlue", ctypes.c_ubyte), ("rgbGreen", ctypes.c_ubyte),
                ("rgbRed", ctypes.c_ubyte), ("rgbReserved", ctypes.c_ubyte)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", RGBQUAD * 1)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", ctypes.c_int), ("xHotspot", DWORD), ("yHotspot", DWORD),
                ("hbmMask", HANDLE), ("hbmColor", HANDLE)]


_WNDPROC = _CALL(LRESULT, HANDLE, UINT, WPARAM, LPARAM)


def glyph_for_mode(mode):
    return {"sdr": "S", "hdr": "H"}.get(mode, "?")


class WindowsTray:
    """Text-only S/H/? tray icon in Segoe UI; context menu contains only Close."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Windows notification area is only available on Windows")
        self._lock = threading.RLock()
        self._status = "?  分区控光:?  亮度:?"
        self._mode = None
        self._added = False
        self._closed = False
        self._class_name = "MonitorHdrOsmTrayWindow"
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self._setup_api()
        self._icons = {}
        self._owned_icons = []
        for key, glyph in (("sdr", "S"), ("hdr", "H"), ("unknown", "?")):
            icon = self._create_text_icon(glyph)
            if not icon:
                self._destroy_icons()
                raise RuntimeError("Unable to render the Segoe UI tray glyph: %s" % glyph)
            self._owned_icons.append(icon)
            self._icons[key] = icon

        self._hinstance = self._kernel32.GetModuleHandleW(None)
        self._taskbar_created = 0
        self._wndproc = _WNDPROC(self._window_proc)
        wc = WNDCLASSW()
        wc.style = 0x0008  # CS_DBLCLKS
        wc.lpfnWndProc = ctypes.cast(self._wndproc, HANDLE)
        wc.hInstance = self._hinstance
        wc.lpszClassName = self._class_name
        atom = self._user32.RegisterClassW(ctypes.byref(wc))
        if not atom and ctypes.get_last_error() != 1410:
            self._destroy_icons()
            raise ctypes.WinError(ctypes.get_last_error())
        self._hwnd = self._user32.CreateWindowExW(
            0, self._class_name, "HDR OSD", 0, 0, 0, 0, 0,
            None, None, self._hinstance, None,
        )
        if not self._hwnd:
            self._destroy_icons()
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
            self._user32.DestroyWindow(self._hwnd)
            self._destroy_icons()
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
        self._user32.DestroyIcon.argtypes = [P]
        self._user32.DestroyIcon.restype = ctypes.c_int
        self._user32.GetSysColor.argtypes = [INT]
        self._user32.GetSysColor.restype = DWORD
        self._user32.DrawTextW.argtypes = [P, ctypes.c_wchar_p, INT,
                                           ctypes.POINTER(RECT), UINT]
        self._user32.DrawTextW.restype = INT
        self._user32.CreateIconIndirect.argtypes = [ctypes.POINTER(ICONINFO)]
        self._user32.CreateIconIndirect.restype = P
        self._shell32.Shell_NotifyIconW.argtypes = [DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        self._shell32.Shell_NotifyIconW.restype = ctypes.c_int

        self._gdi32.CreateCompatibleDC.argtypes = [P]
        self._gdi32.CreateCompatibleDC.restype = P
        self._gdi32.DeleteDC.argtypes = [P]
        self._gdi32.DeleteDC.restype = ctypes.c_int
        self._gdi32.CreateDIBSection.argtypes = [P, ctypes.POINTER(BITMAPINFO), UINT,
                                                 ctypes.POINTER(P), P, DWORD]
        self._gdi32.CreateDIBSection.restype = P
        self._gdi32.SelectObject.argtypes = [P, P]
        self._gdi32.SelectObject.restype = P
        self._gdi32.DeleteObject.argtypes = [P]
        self._gdi32.DeleteObject.restype = ctypes.c_int
        self._gdi32.CreateBitmap.argtypes = [INT, INT, UINT, UINT, P]
        self._gdi32.CreateBitmap.restype = P
        self._gdi32.SetBkMode.argtypes = [P, INT]
        self._gdi32.SetBkMode.restype = INT
        self._gdi32.SetTextColor.argtypes = [P, DWORD]
        self._gdi32.SetTextColor.restype = DWORD
        self._gdi32.CreateFontW.argtypes = [INT, INT, INT, INT, INT, DWORD, DWORD, DWORD,
            DWORD, DWORD, DWORD, DWORD, DWORD, ctypes.c_wchar_p]
        self._gdi32.CreateFontW.restype = P

    def _create_text_icon(self, glyph):
        """Render a plain Segoe UI glyph on a transparent 32px icon canvas."""
        dc = bitmap = mask = font = None
        old_bitmap = old_font = None
        try:
            dc = self._gdi32.CreateCompatibleDC(None)
            if not dc:
                return None
            info = BITMAPINFO()
            info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            info.bmiHeader.biWidth = ICON_SIZE
            info.bmiHeader.biHeight = -ICON_SIZE  # top-down DIB
            info.bmiHeader.biPlanes = 1
            info.bmiHeader.biBitCount = 32
            info.bmiHeader.biCompression = BI_RGB
            bits = HANDLE()
            bitmap = self._gdi32.CreateDIBSection(
                dc, ctypes.byref(info), DIB_RGB_COLORS, ctypes.byref(bits), None, 0
            )
            if not bitmap or not bits:
                return None

            color_ref = int(self._user32.GetSysColor(COLOR_WINDOWTEXT))
            target = (color_ref & 0xFF, (color_ref >> 8) & 0xFF, (color_ref >> 16) & 0xFF)
            light_text = sum(target) >= 3 * 128
            ctypes.memset(bits, 0 if light_text else 255, ICON_SIZE * ICON_SIZE * 4)

            old_bitmap = self._gdi32.SelectObject(dc, bitmap)
            font = self._gdi32.CreateFontW(
                -25, 0, 0, 0, 600, 0, 0, 0, DEFAULT_CHARSET, 0, 0,
                ANTIALIASED_QUALITY, 0, FONT_FACE,
            )
            if not font:
                return None
            old_font = self._gdi32.SelectObject(dc, font)
            self._gdi32.SetBkMode(dc, 1)  # TRANSPARENT
            self._gdi32.SetTextColor(dc, color_ref)
            rect = RECT(0, 0, ICON_SIZE, ICON_SIZE)
            flags = DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX
            self._user32.DrawTextW(dc, glyph, 1, ctypes.byref(rect), flags)

            pixels = (ctypes.c_ubyte * (ICON_SIZE * ICON_SIZE * 4)).from_address(bits.value)
            target_avg = max(1.0, sum(target) / 3.0)
            for i in range(0, len(pixels), 4):
                blue, green, red = pixels[i], pixels[i + 1], pixels[i + 2]
                avg = (red + green + blue) / 3.0
                coverage = avg / target_avg if light_text else (255.0 - avg) / max(1.0, 255.0 - target_avg)
                alpha = max(0.0, min(1.0, coverage))
                pixels[i] = round(target[2] * alpha)
                pixels[i + 1] = round(target[1] * alpha)
                pixels[i + 2] = round(target[0] * alpha)
                pixels[i + 3] = round(255 * alpha)

            mask_bits = (ctypes.c_ubyte * (ICON_SIZE * ((ICON_SIZE + 15) // 16 * 2)))()
            mask = self._gdi32.CreateBitmap(
                ICON_SIZE, ICON_SIZE, 1, 1, ctypes.cast(mask_bits, HANDLE)
            )
            if not mask:
                return None
            icon_info = ICONINFO()
            icon_info.fIcon = 1
            icon_info.hbmMask = mask
            icon_info.hbmColor = bitmap
            return self._user32.CreateIconIndirect(ctypes.byref(icon_info))
        except Exception:
            return None
        finally:
            if old_font and dc:
                self._gdi32.SelectObject(dc, old_font)
            if old_bitmap and dc:
                self._gdi32.SelectObject(dc, old_bitmap)
            if font:
                self._gdi32.DeleteObject(font)
            if mask:
                self._gdi32.DeleteObject(mask)
            if bitmap:
                self._gdi32.DeleteObject(bitmap)
            if dc:
                self._gdi32.DeleteDC(dc)

    def _destroy_icons(self):
        for icon in self._owned_icons:
            self._user32.DestroyIcon(icon)
        self._owned_icons.clear()

    def _icon_key(self):
        return self._mode if self._mode in ("sdr", "hdr") else "unknown"

    def _apply_icon_and_tip(self):
        self._nid.hIcon = self._icons[self._icon_key()]
        self._nid.szTip = self._status[:127]

    def update(self, status, kind="warn", mode=None):
        with self._lock:
            if self._closed:
                return
            status = str(status).replace("\n", " ")[:127]
            changed = status != self._status or mode != self._mode
            self._status, self._mode = status, mode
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
        self._user32.AppendMenuW(menu, MF_STRING, CMD_CLOSE, "关闭")
        point = POINT()
        self._user32.GetCursorPos(ctypes.byref(point))
        self._user32.SetForegroundWindow(self._hwnd)
        command = self._user32.TrackPopupMenu(
            menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, point.x, point.y, 0, self._hwnd, None
        )
        self._user32.DestroyMenu(menu)
        if command == CMD_CLOSE:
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
        self._destroy_icons()
