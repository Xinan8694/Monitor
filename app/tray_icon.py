"""Win32 tray labels styled in white Segoe UI with global brightness hotkeys."""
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
WM_HOTKEY = 0x0312
WM_PAINT = 0x000F
WM_TIMER = 0x0113
WM_NCHITTEST = 0x0084
WM_APP_BRIGHTNESS = 0x8002
HUD_TIMER = 21
TRAY_RETRY_TIMER = 22
HUD_TIMEOUT_MS = 1800

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

MF_STRING = 0x00000000
TPM_RETURNCMD = 0x00000100
TPM_RIGHTBUTTON = 0x00000002
CMD_EXIT = 1001
HOTKEY_UP = 2001
HOTKEY_DOWN = 2002
MOD_ALT = 0x0001
VK_UP = 0x0026
VK_DOWN = 0x0028
HOTKEY_STEP = 5
SM_CXSMICON = 49
SM_CYSMICON = 50
FONT_FACE = "Segoe UI"
FONT_SIZE_SCALE = 0.85
FONT_WEIGHT = 500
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


class SIZE(ctypes.Structure):
    _fields_ = [("cx", LONG), ("cy", LONG)]


class TEXTMETRICW(ctypes.Structure):
    _fields_ = [(name, LONG) for name in (
        "tmHeight", "tmAscent", "tmDescent", "tmInternalLeading",
        "tmExternalLeading", "tmAveCharWidth", "tmMaxCharWidth", "tmWeight",
        "tmOverhang", "tmDigitizedAspectX", "tmDigitizedAspectY")] + [
        (name, ctypes.c_wchar) for name in ("tmFirstChar", "tmLastChar",
                                            "tmDefaultChar", "tmBreakChar")] + [
        (name, ctypes.c_ubyte) for name in ("tmItalic", "tmUnderlined", "tmStruckOut",
                                           "tmPitchAndFamily", "tmCharSet")]


class RECT(ctypes.Structure):
    _fields_ = [("left", LONG), ("top", LONG), ("right", LONG), ("bottom", LONG)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", HANDLE), ("fErase", INT), ("rcPaint", RECT),
                ("fRestore", INT), ("fIncUpdate", INT),
                ("rgbReserved", ctypes.c_ubyte * 32)]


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
    return {"sdr": "SDR", "hdr": "HDR"}.get(mode, "?")


def font_width_reductions(glyph):
    """Allow HDR one additional width step to better match SDR's cap height."""
    return (1, 2) if glyph == "HDR" else (1,)


def icon_layout_for_metrics(small_width, small_height):
    """Match Explorer's DPI-scaled small-icon canvas and fit the full mode label."""
    width = max(16, int(small_width))
    height = max(16, int(small_height))
    font_size = max(9, round(height * FONT_SIZE_SCALE))
    unknown_font_size = font_size
    return width, height, font_size, unknown_font_size


def normalize_label_pixels(pixels, width, height):
    """Center GDI-rendered ink using whole pixels, without resampling it."""
    source = bytes(pixels)
    rows = [y for y in range(height) if any(
        max(source[(y * width + x) * 4:(y * width + x) * 4 + 3]) >= 32
        for x in range(width)
    )]
    if not rows:
        return
    top, bottom = rows[0], rows[-1]
    dest_top = (height - (bottom - top + 1)) // 2
    pixels[:] = bytes(len(pixels))
    for y in range(top, bottom + 1):
        for x in range(width):
            i = (y * width + x) * 4
            value = max(source[i:i + 3])
            out = ((dest_top + y - top) * width + x) * 4
            pixels[out:out + 4] = bytes((value, value, value, value))


def _enable_per_monitor_dpi_awareness():
    """Request physical-pixel metrics before creating the tray HWND or icons."""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        set_context = user32.SetProcessDpiAwarenessContext
        set_context.argtypes = [HANDLE]
        set_context.restype = ctypes.c_int
        if set_context(ctypes.c_void_p(-4)):  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
            return
    except (AttributeError, OSError):
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        set_awareness = shcore.SetProcessDpiAwareness
        set_awareness.argtypes = [INT]
        set_awareness.restype = LONG
        if set_awareness(2) >= 0:  # S_OK and S_FALSE both indicate DPI awareness is set
            return
    except (AttributeError, OSError):
        pass
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


class WindowsTray:
    """Segoe UI tray labels, global brightness hotkeys, and an Exit-only menu."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Windows notification area is only available on Windows")
        _enable_per_monitor_dpi_awareness()
        self._lock = threading.RLock()
        self._notify_lock = threading.Lock()
        self._tip_event = threading.Event()
        self._brightness_preview = None
        self._status = "?  分区控光:?  亮度:?"
        self._mode = None
        self._brightness_step_callback = None
        self._error_logger = None
        self._hotkeys = {}
        self._hud_hwnd = None
        self._hud_value = None
        self._hud_state = "failed"
        self._hud_wndproc = _WNDPROC(self._hud_window_proc)
        self._added = False
        self._closed = False
        self._class_name = "MonitorHdrOsmTrayWindow"
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self._setup_api()
        self._icon_width, self._icon_height, self._font_size, self._unknown_font_size = (
            self._icon_layout_for_current_dpi()
        )
        self._icons = {}
        self._owned_icons = []
        for key, glyph in (("sdr", "SDR"), ("hdr", "HDR"), ("unknown", "?")):
            icon = self._create_text_icon(glyph)
            if not icon:
                self._destroy_icons()
                raise RuntimeError("Unable to render the Segoe UI tray label: %s" % glyph)
            self._owned_icons.append(icon)
            self._icons[key] = icon

        self._hinstance = self._kernel32.GetModuleHandleW(None)
        self._hwnd = None  # CreateWindowExW sends messages before returning.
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
        self._hud_class = self._class_name + "BrightnessHUD"
        hud_class = WNDCLASSW()
        hud_class.lpfnWndProc = ctypes.cast(self._hud_wndproc, HANDLE)
        hud_class.hInstance = self._hinstance
        hud_class.lpszClassName = self._hud_class
        self._hud_class_registered = bool(self._user32.RegisterClassW(ctypes.byref(hud_class)))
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
        self._tip_thread = threading.Thread(target=self._tip_worker, name="Tray tooltip", daemon=True)
        self._tip_thread.start()
        for hotkey_id, key, delta in (
            (HOTKEY_UP, VK_UP, HOTKEY_STEP),
            (HOTKEY_DOWN, VK_DOWN, -HOTKEY_STEP),
        ):
            if self._user32.RegisterHotKey(self._hwnd, hotkey_id, MOD_ALT, key):
                self._hotkeys[hotkey_id] = delta

    def _setup_api(self):
        P = HANDLE
        self._kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        self._kernel32.GetModuleHandleW.restype = P
        self._user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        self._user32.RegisterClassW.restype = ctypes.c_uint16
        self._user32.RegisterWindowMessageW.argtypes = [ctypes.c_wchar_p]
        self._user32.RegisterWindowMessageW.restype = UINT
        self._user32.GetSystemMetrics.argtypes = [INT]
        self._user32.GetSystemMetrics.restype = INT
        try:
            self._user32.GetDpiForSystem.argtypes = []
            self._user32.GetDpiForSystem.restype = UINT
            self._user32.GetSystemMetricsForDpi.argtypes = [INT, UINT]
            self._user32.GetSystemMetricsForDpi.restype = INT
        except AttributeError:
            pass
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
        self._user32.RegisterHotKey.argtypes = [P, INT, UINT, UINT]
        self._user32.RegisterHotKey.restype = ctypes.c_int
        self._user32.UnregisterHotKey.argtypes = [P, INT]
        self._user32.UnregisterHotKey.restype = ctypes.c_int
        self._user32.CreatePopupMenu.argtypes = []
        self._user32.CreatePopupMenu.restype = P
        self._user32.AppendMenuW.argtypes = [P, UINT, WPARAM, ctypes.c_wchar_p]
        self._user32.AppendMenuW.restype = ctypes.c_int
        self._user32.TrackPopupMenu.argtypes = [P, UINT, INT, INT, INT, P, P]
        self._user32.TrackPopupMenu.restype = UINT
        self._user32.DestroyMenu.argtypes = [P]
        self._user32.DestroyMenu.restype = ctypes.c_int
        self._user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        self._user32.GetCursorPos.restype = ctypes.c_int
        self._user32.SetForegroundWindow.argtypes = [P]
        self._user32.SetForegroundWindow.restype = ctypes.c_int
        self._user32.DestroyWindow.argtypes = [P]
        self._user32.DestroyWindow.restype = ctypes.c_int
        self._user32.DestroyIcon.argtypes = [P]
        self._user32.DestroyIcon.restype = ctypes.c_int
        self._user32.PostMessageW.argtypes = [P, UINT, WPARAM, LPARAM]
        self._user32.PostMessageW.restype = ctypes.c_int
        self._user32.SetTimer.argtypes = [P, ctypes.c_size_t, UINT, P]
        self._user32.SetTimer.restype = ctypes.c_size_t
        self._user32.KillTimer.argtypes = [P, ctypes.c_size_t]
        self._user32.KillTimer.restype = ctypes.c_int
        self._user32.IsWindowVisible.argtypes = [P]
        self._user32.IsWindowVisible.restype = ctypes.c_int
        self._user32.ShowWindow.argtypes = [P, INT]
        self._user32.ShowWindow.restype = ctypes.c_int
        self._user32.SetWindowPos.argtypes = [P, P, INT, INT, INT, INT, UINT]
        self._user32.SetWindowPos.restype = ctypes.c_int
        self._user32.InvalidateRect.argtypes = [P, ctypes.POINTER(RECT), INT]
        self._user32.InvalidateRect.restype = ctypes.c_int
        self._user32.BeginPaint.argtypes = [P, ctypes.POINTER(PAINTSTRUCT)]
        self._user32.BeginPaint.restype = P
        self._user32.EndPaint.argtypes = [P, ctypes.POINTER(PAINTSTRUCT)]
        self._user32.EndPaint.restype = ctypes.c_int
        self._user32.GetClientRect.argtypes = [P, ctypes.POINTER(RECT)]
        self._user32.GetClientRect.restype = ctypes.c_int
        self._user32.FillRect.argtypes = [P, ctypes.POINTER(RECT), P]
        self._user32.FillRect.restype = INT
        self._user32.SystemParametersInfoW.argtypes = [UINT, UINT, P, UINT]
        self._user32.SystemParametersInfoW.restype = ctypes.c_int
        self._gdi32.CreateSolidBrush.argtypes = [DWORD]
        self._gdi32.CreateSolidBrush.restype = P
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
        self._gdi32.GetTextExtentPoint32W.argtypes = [P, ctypes.c_wchar_p, INT,
                                                     ctypes.POINTER(SIZE)]
        self._gdi32.GetTextExtentPoint32W.restype = ctypes.c_int
        self._gdi32.GetTextMetricsW.argtypes = [P, ctypes.POINTER(TEXTMETRICW)]
        self._gdi32.GetTextMetricsW.restype = ctypes.c_int
        self._gdi32.GdiFlush.argtypes = []
        self._gdi32.GdiFlush.restype = ctypes.c_int

    def _icon_layout_for_current_dpi(self):
        dpi = 96
        try:
            dpi = int(self._user32.GetDpiForSystem()) or dpi
        except (AttributeError, OSError):
            pass
        try:
            get_metric_for_dpi = self._user32.GetSystemMetricsForDpi
            small_width = int(get_metric_for_dpi(SM_CXSMICON, dpi))
            small_height = int(get_metric_for_dpi(SM_CYSMICON, dpi))
        except (AttributeError, OSError):
            small_width = int(self._user32.GetSystemMetrics(SM_CXSMICON))
            small_height = int(self._user32.GetSystemMetrics(SM_CYSMICON))
        if small_width <= 0:
            small_width = round(16 * dpi / 96)
        if small_height <= 0:
            small_height = round(16 * dpi / 96)
        self._dpi = dpi
        return icon_layout_for_metrics(small_width, small_height)

    def _try_wider_font(self, dc, font, size, glyph, width, height):
        """Try one wider GDI font without raster resampling or clipping."""
        metrics, original = TEXTMETRICW(), SIZE()
        if (not self._gdi32.GetTextMetricsW(dc, ctypes.byref(metrics))
                or not self._gdi32.GetTextExtentPoint32W(dc, glyph, len(glyph),
                                                        ctypes.byref(original))):
            return font
        candidate = self._gdi32.CreateFontW(
            -size, metrics.tmAveCharWidth + 1, 0, 0, FONT_WEIGHT, 0, 0, 0,
            DEFAULT_CHARSET, 0, 0, ANTIALIASED_QUALITY, 0, FONT_FACE,
        )
        if not candidate:
            return font
        previous = self._gdi32.SelectObject(dc, candidate)
        if not previous:
            self._gdi32.DeleteObject(candidate)
            return font
        extent = SIZE()
        measured = self._gdi32.GetTextExtentPoint32W(dc, glyph, len(glyph),
                                                    ctypes.byref(extent))
        if measured and original.cx < extent.cx <= width and extent.cy <= height:
            self._gdi32.DeleteObject(font)
            return candidate
        self._gdi32.SelectObject(dc, previous)
        self._gdi32.DeleteObject(candidate)
        return font

    def _create_text_icon(self, glyph):
        """Render a DPI-scaled white Segoe UI label on a transparent wide icon."""
        width, height = self._icon_width, self._icon_height
        dc = bitmap = mask = font = None
        old_bitmap = old_font = None
        try:
            dc = self._gdi32.CreateCompatibleDC(None)
            if not dc:
                return None
            info = BITMAPINFO()
            info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            info.bmiHeader.biWidth = width
            info.bmiHeader.biHeight = -height  # top-down DIB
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
            ctypes.memset(bits, 0, width * height * 4)

            old_bitmap = self._gdi32.SelectObject(dc, bitmap)
            font_size = self._unknown_font_size if glyph == "?" else self._font_size
            # Prefer natural width. HDR may try one extra width reduction
            # to fit a larger cap height in the same square icon.
            # Measure each candidate to avoid clipping at the icon edges.
            for size in range(font_size, 5, -1):
                candidate = self._gdi32.CreateFontW(
                    -size, 0, 0, 0, FONT_WEIGHT, 0, 0, 0, DEFAULT_CHARSET, 0, 0,
                    ANTIALIASED_QUALITY, 0, FONT_FACE,
                )
                if not candidate:
                    return None
                previous = self._gdi32.SelectObject(dc, candidate)
                extent, metrics = SIZE(), TEXTMETRICW()
                measured = self._gdi32.GetTextExtentPoint32W(
                    dc, glyph, len(glyph), ctypes.byref(extent)
                )
                if measured and extent.cx <= width and extent.cy <= height:
                    font, old_font = candidate, previous
                    break
                can_condense = (glyph != "?" and measured and extent.cy <= height
                                and self._gdi32.GetTextMetricsW(dc, ctypes.byref(metrics))
                                and metrics.tmAveCharWidth > 1)
                self._gdi32.SelectObject(dc, previous)
                self._gdi32.DeleteObject(candidate)
                if not measured:
                    return None
                if can_condense:
                    for reduction in font_width_reductions(glyph):
                        if metrics.tmAveCharWidth <= reduction:
                            break
                        candidate = self._gdi32.CreateFontW(
                            -size, metrics.tmAveCharWidth - reduction, 0, 0, FONT_WEIGHT,
                            0, 0, 0, DEFAULT_CHARSET, 0, 0, ANTIALIASED_QUALITY, 0, FONT_FACE,
                        )
                        if not candidate:
                            return None
                        previous = self._gdi32.SelectObject(dc, candidate)
                        measured = self._gdi32.GetTextExtentPoint32W(
                            dc, glyph, len(glyph), ctypes.byref(extent)
                        )
                        if measured and extent.cx <= width and extent.cy <= height:
                            font, old_font = candidate, previous
                            break
                        self._gdi32.SelectObject(dc, previous)
                        self._gdi32.DeleteObject(candidate)
                        if not measured:
                            return None
                    if font:
                        break
            if not font:
                return None
            if glyph != "?":
                font = self._try_wider_font(dc, font, size, glyph, width, height)
            self._gdi32.SetBkMode(dc, 1)  # TRANSPARENT
            self._gdi32.SetTextColor(dc, color_ref)
            rect = RECT(0, 0, width, height)
            flags = DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX
            self._user32.DrawTextW(dc, glyph, len(glyph), ctypes.byref(rect), flags)

            self._gdi32.GdiFlush()
            pixels = (ctypes.c_ubyte * (width * height * 4)).from_address(bits.value)
            normalize_label_pixels(pixels, width, height)

            mask_stride = ((width + 15) // 16) * 2
            mask_bits = (ctypes.c_ubyte * (height * mask_stride))()
            mask = self._gdi32.CreateBitmap(
                width, height, 1, 1, ctypes.cast(mask_bits, HANDLE)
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
        """Update the tooltip without holding the UI lock during the shell call."""
        with self._notify_lock:
            notification = None
            with self._lock:
                if self._closed:
                    return
                status = str(status).replace("\n", " ")[:127]
                if getattr(self, "_brightness_preview", None) is not None:
                    status = self._status_with_brightness(status, self._brightness_preview)
                changed = status != self._status or mode != self._mode
                self._status, self._mode = status, mode
                if changed and self._added:
                    self._apply_icon_and_tip()
                    self._nid.uFlags = NIF_ICON | NIF_TIP
                    notification = NOTIFYICONDATAW.from_buffer_copy(self._nid)
                    self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            if notification is not None:
                self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(notification))

    @staticmethod
    def _status_with_brightness(status, value):
        prefix, separator, _ = status.rpartition("亮度:")
        return (prefix + separator + str(value))[:127] if separator else status

    def _tip_worker(self):
        """Coalesce tooltip updates, and survive transient shell failures."""
        while True:
            self._tip_event.wait()
            self._tip_event.clear()
            try:
                with self._notify_lock:
                    with self._lock:
                        if self._closed:
                            return
                        if not self._added:
                            continue
                        self._apply_icon_and_tip()
                        self._nid.uFlags = NIF_TIP
                        notification = NOTIFYICONDATAW.from_buffer_copy(self._nid)
                        self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
                    self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(notification))
            except Exception as exc:
                logger = getattr(self, "_error_logger", None)
                if logger:
                    try:
                        logger("托盘提示更新异常，稍后重试：%s: %s" % (type(exc).__name__, exc))
                    except Exception:
                        pass
                with self._lock:
                    if self._closed:
                        return
                self._tip_event.wait(1.0)
                self._tip_event.set()

    def set_error_logger(self, logger):
        self._error_logger = logger

    def set_brightness_step_callback(self, callback):
        self._brightness_step_callback = callback

    def show_brightness(self, value=None, state="failed"):
        """Queue the HUD and asynchronously update its matching tray tooltip."""
        code = {"target": 0, "confirmed": 1, "failed": 2, "confirmed_silent": 3}.get(state, 2)
        if code in (0, 1, 3) and (isinstance(value, bool) or not isinstance(value, int)
                                   or not 1 <= value <= 100):
            code = 2
        with self._lock:
            if not self._closed and self._hwnd:
                self._brightness_preview = value if code == 0 else None
                shown = value if code in (0, 1, 3) else "?"
                self._status = self._status_with_brightness(self._status, shown)
                self._tip_event.set()
                self._user32.PostMessageW(self._hwnd, WM_APP_BRIGHTNESS, code,
                                          value if code in (0, 1, 3) else 0)

    def _show_brightness_hud(self, code, value):
        if not self._hud_class_registered:
            return
        if code == 3:
            # Confirmation updates an existing HUD but never reopens or extends it.
            if self._hud_hwnd and self._user32.IsWindowVisible(self._hud_hwnd):
                self._hud_state = "confirmed"
                self._hud_value = value if 1 <= value <= 100 else None
                self._user32.InvalidateRect(self._hud_hwnd, None, True)
            return
        if not self._hud_hwnd:
            # Tool window, topmost, click-through and no activation.
            self._hud_hwnd = self._user32.CreateWindowExW(
                0x080000A8, self._hud_class, "", 0x80000000,
                0, 0, 0, 0, None, None, self._hinstance, None,
            )
        if not self._hud_hwnd:
            return
        self._hud_state = ("target", "confirmed", "failed")[code] if code in (0, 1, 2) else "failed"
        self._hud_value = value if self._hud_state in ("target", "confirmed") and 1 <= value <= 100 else None
        scale = self._dpi / 96.0
        w, h = round(280 * scale), round(82 * scale)
        area = RECT()
        if not self._user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):
            area = RECT(0, 0, self._user32.GetSystemMetrics(0), self._user32.GetSystemMetrics(1))
        x = area.left + (area.right - area.left - w) // 2
        y = area.bottom - h - round(65 * scale)
        self._user32.SetWindowPos(self._hud_hwnd, ctypes.c_void_p(-1), x, y, w, h,
                                  0x0010 | 0x0040)  # NOACTIVATE | SHOWWINDOW
        self._user32.InvalidateRect(self._hud_hwnd, None, True)
        self._user32.SetTimer(self._hwnd, HUD_TIMER, HUD_TIMEOUT_MS, None)

    def _hud_window_proc(self, hwnd, message, wparam, lparam):
        if message == WM_NCHITTEST:
            return -1  # HTTRANSPARENT
        if message == WM_PAINT:
            ps = PAINTSTRUCT()
            dc = self._user32.BeginPaint(hwnd, ctypes.byref(ps))
            if dc:
                try:
                    self._paint_brightness_hud(hwnd, dc)
                finally:
                    self._user32.EndPaint(hwnd, ctypes.byref(ps))
            return 0
        return self._user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def _paint_brightness_hud(self, hwnd, dc):
        rect = RECT()
        self._user32.GetClientRect(hwnd, ctypes.byref(rect))
        scale = self._dpi / 96.0
        def fill(r, color):
            brush = self._gdi32.CreateSolidBrush(color)
            if brush:
                self._user32.FillRect(dc, ctypes.byref(r), brush)
                self._gdi32.DeleteObject(brush)
        fill(rect, 0x00221F1D)
        margin = round(20 * scale)
        text_rect = RECT(margin, round(12 * scale), rect.right - margin, round(42 * scale))
        label = ("亮度   %d%%" % self._hud_value
                 if self._hud_value is not None else "亮度   未确认")
        font = self._gdi32.CreateFontW(-round(17 * scale), 0, 0, 0, 400, 0, 0, 0,
                                       DEFAULT_CHARSET, 0, 0, ANTIALIASED_QUALITY, 0, FONT_FACE)
        old = self._gdi32.SelectObject(dc, font) if font else None
        self._gdi32.SetBkMode(dc, 1)
        self._gdi32.SetTextColor(dc, ICON_TEXT_COLOR)
        self._user32.DrawTextW(dc, label, len(label), ctypes.byref(text_rect), DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX)
        if old:
            self._gdi32.SelectObject(dc, old)
        if font:
            self._gdi32.DeleteObject(font)
        bar_top = round(54 * scale)
        bar_bottom = bar_top + max(3, round(5 * scale))
        bar_right = rect.right - margin
        fill(RECT(margin, bar_top, bar_right, bar_bottom), 0x00645E59)
        if self._hud_value is not None:
            end = margin + round((bar_right - margin) * self._hud_value / 100)
            fill(RECT(margin, bar_top, end, bar_bottom), 0x00FFFFFF)

    def _show_menu(self):
        menu = self._user32.CreatePopupMenu()
        if not menu:
            return
        self._user32.AppendMenuW(menu, MF_STRING, CMD_EXIT, "退出")
        point = POINT()
        self._user32.GetCursorPos(ctypes.byref(point))
        self._user32.SetForegroundWindow(self._hwnd)
        command = self._user32.TrackPopupMenu(
            menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, point.x, point.y, 0, self._hwnd, None
        )
        self._user32.DestroyMenu(menu)
        if command == CMD_EXIT:
            self._user32.PostQuitMessage(0)

    def _restore_tray_icon(self):
        """Explorer may not be ready on TaskbarCreated; retry until added."""
        with self._lock:
            if self._closed:
                return
            self._apply_icon_and_tip()
            self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            notification = NOTIFYICONDATAW.from_buffer_copy(self._nid)
        added = bool(self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(notification)))
        with self._lock:
            self._added = added
        if added:
            self._user32.KillTimer(self._hwnd, TRAY_RETRY_TIMER)
        else:
            self._user32.SetTimer(self._hwnd, TRAY_RETRY_TIMER, 2000, None)

    def _window_proc(self, hwnd, message, wparam, lparam):
        if hwnd == self._hwnd and self._taskbar_created and message == self._taskbar_created:
            if self._added:
                self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
            self._added = False
            self._restore_tray_icon()
            return 0
        if hwnd == self._hwnd and message == WM_APP_TRAY:
            event = lparam & 0xFFFF
            if event in (WM_RBUTTONUP, WM_CONTEXTMENU, WM_LBUTTONDBLCLK):
                self._show_menu()
            return 0
        if hwnd == self._hwnd and message == WM_APP_BRIGHTNESS:
            self._show_brightness_hud(int(wparam), int(lparam))
            return 0
        if hwnd == self._hwnd and message == WM_TIMER and wparam == TRAY_RETRY_TIMER:
            self._restore_tray_icon()
            return 0
        if hwnd == self._hwnd and message == WM_TIMER and wparam == HUD_TIMER:
            self._user32.KillTimer(hwnd, HUD_TIMER)
            if self._hud_hwnd:
                self._user32.ShowWindow(self._hud_hwnd, 0)
            return 0
        if hwnd == self._hwnd and message == WM_HOTKEY:
            delta = self._hotkeys.get(int(wparam))
            if delta and self._brightness_step_callback:
                self._brightness_step_callback(delta)
            return 0
        if hwnd == self._hwnd and message == WM_CLOSE:
            self._user32.DestroyWindow(hwnd)
            return 0
        if hwnd == self._hwnd and message == WM_DESTROY:
            self._user32.KillTimer(hwnd, HUD_TIMER)
            self._user32.KillTimer(hwnd, TRAY_RETRY_TIMER)
            if self._hud_hwnd:
                self._user32.DestroyWindow(self._hud_hwnd)
                self._hud_hwnd = None
            if self._added:
                self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                self._added = False
            for hotkey_id in tuple(self._hotkeys):
                self._user32.UnregisterHotKey(hwnd, hotkey_id)
            self._hotkeys.clear()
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
            self._tip_event.set()
        if self._hwnd:
            for hotkey_id in tuple(self._hotkeys):
                self._user32.UnregisterHotKey(self._hwnd, hotkey_id)
            self._hotkeys.clear()
            self._user32.DestroyWindow(self._hwnd)
            self._hwnd = None
        self._destroy_icons()
