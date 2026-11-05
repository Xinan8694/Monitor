"""Minimal Win32 tray icon with white Microsoft YaHei UI glyphs."""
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
WM_ACTIVATE = 0x0006
WM_APP_TRAY = 0x8001
WM_APP_BRIGHTNESS_REFRESH = 0x8002
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B
WM_LBUTTONDBLCLK = 0x0203
WM_HSCROLL = 0x0114
WM_COMMAND = 0x0111
WM_USER = 0x0400

WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_TABSTOP = 0x00010000
WS_EX_TOOLWINDOW = 0x00000080

TBM_GETPOS = WM_USER
TBM_SETPOS = WM_USER + 5
TBM_SETRANGE = WM_USER + 6
TB_THUMBTRACK = 5
SW_SHOWNORMAL = 5
WA_INACTIVE = 0

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

CMD_CLOSE = 1001
ID_BRIGHTNESS_LABEL = 2001
ID_BRIGHTNESS_SLIDER = 2002
ICON_SIZE = 32
BRIGHTNESS_MIN = 1
BRIGHTNESS_MAX = 100
FONT_FACE = "Microsoft YaHei UI"
FONT_SIZE = 30
FONT_WEIGHT = 600
ICON_TEXT_COLOR = 0x00FFFFFF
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


class INITCOMMONCONTROLSEX(ctypes.Structure):
    _fields_ = [("dwSize", DWORD), ("dwICC", DWORD)]


_WNDPROC = _CALL(LRESULT, HANDLE, UINT, WPARAM, LPARAM)


def glyph_for_mode(mode):
    return {"sdr": "S", "hdr": "H"}.get(mode, "?")


class WindowsTray:
    """White bold S/H/? glyphs and a native popup for backlight control."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Windows notification area is only available on Windows")
        self._lock = threading.RLock()
        self._status = "?  分区控光:?  亮度:?"
        self._mode = None
        self._brightness = None
        self._brightness_callback = None
        self._brightness_hwnd = None
        self._brightness_label = None
        self._brightness_slider = None
        self._brightness_dragging = False
        self._added = False
        self._closed = False
        self._class_name = "MonitorHdrOsmTrayWindow"
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self._comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)
        self._setup_api()
        controls = INITCOMMONCONTROLSEX(ctypes.sizeof(INITCOMMONCONTROLSEX), 0x00000004)
        if not self._comctl32.InitCommonControlsEx(ctypes.byref(controls)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._icons = {}
        self._owned_icons = []
        for key, glyph in (("sdr", "S"), ("hdr", "H"), ("unknown", "?")):
            icon = self._create_text_icon(glyph)
            if not icon:
                self._destroy_icons()
                raise RuntimeError("Unable to render the Microsoft YaHei UI tray glyph: %s" % glyph)
            self._owned_icons.append(icon)
            self._icons[key] = icon

        self._hinstance = self._kernel32.GetModuleHandleW(None)
        self._taskbar_created = 0
        self._wndproc = _WNDPROC(self._window_proc)
        wc = WNDCLASSW()
        wc.style = 0x0008  # CS_DBLCLKS
        wc.lpfnWndProc = ctypes.cast(self._wndproc, HANDLE)
        wc.hInstance = self._hinstance
        wc.hbrBackground = self._user32.GetSysColorBrush(5)  # COLOR_WINDOW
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
        self._user32.ShowWindow.argtypes = [P, INT]
        self._user32.ShowWindow.restype = ctypes.c_int
        self._user32.UpdateWindow.argtypes = [P]
        self._user32.UpdateWindow.restype = ctypes.c_int
        self._user32.SetFocus.argtypes = [P]
        self._user32.SetFocus.restype = P
        self._user32.GetSystemMetrics.argtypes = [INT]
        self._user32.GetSystemMetrics.restype = INT
        self._user32.GetSysColorBrush.argtypes = [INT]
        self._user32.GetSysColorBrush.restype = P
        self._user32.EnableWindow.argtypes = [P, ctypes.c_int]
        self._user32.EnableWindow.restype = ctypes.c_int
        self._user32.SetWindowTextW.argtypes = [P, ctypes.c_wchar_p]
        self._user32.SetWindowTextW.restype = ctypes.c_int
        self._user32.SendMessageW.argtypes = [P, UINT, WPARAM, LPARAM]
        self._user32.SendMessageW.restype = LPARAM
        self._comctl32.InitCommonControlsEx.argtypes = [ctypes.POINTER(INITCOMMONCONTROLSEX)]
        self._comctl32.InitCommonControlsEx.restype = ctypes.c_int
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
        self._user32.PostMessageW.argtypes = [P, UINT, WPARAM, LPARAM]
        self._user32.PostMessageW.restype = ctypes.c_int
        self._user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        self._user32.GetCursorPos.restype = ctypes.c_int
        self._user32.SetForegroundWindow.argtypes = [P]
        self._user32.SetForegroundWindow.restype = ctypes.c_int
        self._user32.DestroyWindow.argtypes = [P]
        self._user32.DestroyWindow.restype = ctypes.c_int
        self._user32.DestroyIcon.argtypes = [P]
        self._user32.DestroyIcon.restype = ctypes.c_int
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
        """Render a plain white Microsoft YaHei UI glyph on a transparent icon."""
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

            color_ref = ICON_TEXT_COLOR
            ctypes.memset(bits, 0, ICON_SIZE * ICON_SIZE * 4)

            old_bitmap = self._gdi32.SelectObject(dc, bitmap)
            font = self._gdi32.CreateFontW(
                -FONT_SIZE, 0, 0, 0, FONT_WEIGHT, 0, 0, 0, DEFAULT_CHARSET, 0, 0,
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
            for i in range(0, len(pixels), 4):
                alpha = max(pixels[i], pixels[i + 1], pixels[i + 2])
                pixels[i] = pixels[i + 1] = pixels[i + 2] = alpha
                pixels[i + 3] = alpha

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

    def set_brightness_callback(self, callback):
        self._brightness_callback = callback

    def _sync_brightness_controls(self, force=False):
        if not self._brightness_slider or not self._brightness_label:
            return
        value = self._brightness
        available = isinstance(value, int) and BRIGHTNESS_MIN <= value <= BRIGHTNESS_MAX
        self._user32.EnableWindow(self._brightness_slider, available)
        self._user32.SetWindowTextW(
            self._brightness_label,
            "背光亮度: %s (1-100)" % (value if available else "--")
        )
        if available and (force or not self._brightness_dragging):
            self._user32.SendMessageW(self._brightness_slider, TBM_SETPOS, 1, value)

    def _show_brightness(self):
        if self._brightness_hwnd:
            self._user32.ShowWindow(self._brightness_hwnd, SW_SHOWNORMAL)
            self._user32.SetForegroundWindow(self._brightness_hwnd)
            self._sync_brightness_controls(force=True)
            return
        point = POINT()
        self._user32.GetCursorPos(ctypes.byref(point))
        width, height = 290, 150
        screen_width = self._user32.GetSystemMetrics(0)
        screen_height = self._user32.GetSystemMetrics(1)
        x = max(0, min(point.x, max(0, screen_width - width)))
        y = max(0, min(point.y, max(0, screen_height - height)))
        self._brightness_hwnd = self._user32.CreateWindowExW(
            WS_EX_TOOLWINDOW, self._class_name, "显示器亮度",
            WS_POPUP | WS_CAPTION | WS_SYSMENU,
            x, y, width, height, self._hwnd, None, self._hinstance, None,
        )
        if not self._brightness_hwnd:
            self._brightness_hwnd = None
            return
        self._brightness_label = self._user32.CreateWindowExW(
            0, "STATIC", "背光亮度: -- (1-100)", WS_CHILD | WS_VISIBLE,
            14, 10, 250, 22, self._brightness_hwnd,
            ctypes.c_void_p(ID_BRIGHTNESS_LABEL), self._hinstance, None,
        )
        self._brightness_slider = self._user32.CreateWindowExW(
            0, "msctls_trackbar32", "", WS_CHILD | WS_VISIBLE | WS_TABSTOP,
            12, 36, 260, 38, self._brightness_hwnd,
            ctypes.c_void_p(ID_BRIGHTNESS_SLIDER), self._hinstance, None,
        )
        close_button = self._user32.CreateWindowExW(
            0, "BUTTON", "关闭程序", WS_CHILD | WS_VISIBLE | WS_TABSTOP,
            184, 82, 86, 26, self._brightness_hwnd,
            ctypes.c_void_p(CMD_CLOSE), self._hinstance, None,
        )
        if not self._brightness_label or not self._brightness_slider or not close_button:
            self._user32.DestroyWindow(self._brightness_hwnd)
            self._brightness_hwnd = None
            self._brightness_label = None
            self._brightness_slider = None
            return
        track_range = (BRIGHTNESS_MAX << 16) | BRIGHTNESS_MIN
        self._user32.SendMessageW(self._brightness_slider, TBM_SETRANGE, 1, track_range)
        self._sync_brightness_controls(force=True)
        self._user32.ShowWindow(self._brightness_hwnd, SW_SHOWNORMAL)
        self._user32.UpdateWindow(self._brightness_hwnd)
        self._user32.SetForegroundWindow(self._brightness_hwnd)
        self._user32.SetFocus(self._brightness_slider)

    def _on_brightness_scroll(self, code):
        if not self._brightness_slider:
            return
        value = int(self._user32.SendMessageW(self._brightness_slider, TBM_GETPOS, 0, 0))
        value = max(BRIGHTNESS_MIN, min(BRIGHTNESS_MAX, value))
        self._user32.SetWindowTextW(
            self._brightness_label, "背光亮度: %d (1-100)" % value
        )
        if code == TB_THUMBTRACK:
            self._brightness_dragging = True
            return
        if code != TB_THUMBTRACK:
            self._brightness_dragging = False
            if self._brightness_callback:
                self._brightness_callback(value)

    def update(self, status, kind="warn", mode=None, brightness=None):
        with self._lock:
            if self._closed:
                return
            status = str(status).replace("\n", " ")[:127]
            changed = status != self._status or mode != self._mode
            brightness_changed = brightness != self._brightness
            self._status, self._mode, self._brightness = status, mode, brightness
            if changed and self._added:
                self._apply_icon_and_tip()
                self._nid.uFlags = NIF_ICON | NIF_TIP
                self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))
                self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            if brightness_changed and self._brightness_hwnd:
                self._user32.PostMessageW(
                    self._brightness_hwnd, WM_APP_BRIGHTNESS_REFRESH, 0, 0
                )

    def _window_proc(self, hwnd, message, wparam, lparam):
        if (hwnd == self._hwnd and self._taskbar_created
                and message == self._taskbar_created):
            if self._added:
                self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
            self._apply_icon_and_tip()
            self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            self._added = bool(self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid)))
            return 0
        if hwnd == self._hwnd and message == WM_APP_TRAY:
            event = lparam & 0xFFFF
            if event in (WM_RBUTTONUP, WM_CONTEXTMENU, WM_LBUTTONDBLCLK):
                self._show_brightness()
            return 0
        if hwnd == self._brightness_hwnd:
            if message == WM_APP_BRIGHTNESS_REFRESH:
                self._sync_brightness_controls()
                return 0
            if message == WM_HSCROLL and lparam == self._brightness_slider:
                self._on_brightness_scroll(wparam & 0xFFFF)
                return 0
            if message == WM_COMMAND and (wparam & 0xFFFF) == CMD_CLOSE:
                self._user32.PostQuitMessage(0)
                return 0
            if message == WM_CLOSE:
                self._user32.DestroyWindow(hwnd)
                return 0
            if message == WM_DESTROY:
                self._brightness_hwnd = None
                self._brightness_label = None
                self._brightness_slider = None
                self._brightness_dragging = False
                return 0
            if message == WM_ACTIVATE and (wparam & 0xFFFF) == WA_INACTIVE:
                self._user32.DestroyWindow(hwnd)
                return 0
        if hwnd == self._hwnd and message == WM_CLOSE:
            self._user32.DestroyWindow(hwnd)
            return 0
        if hwnd == self._hwnd and message == WM_DESTROY:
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
        if self._brightness_hwnd:
            self._user32.DestroyWindow(self._brightness_hwnd)
            self._brightness_hwnd = None
        if self._hwnd:
            self._user32.DestroyWindow(self._hwnd)
            self._hwnd = None
        self._destroy_icons()
