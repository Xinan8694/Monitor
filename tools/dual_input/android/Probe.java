package local.monitor.dual;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.PorterDuff;
import android.graphics.drawable.ColorDrawable;
import android.media.tv.TvContract;
import android.media.tv.TvInputInfo;
import android.media.tv.TvInputManager;
import android.media.tv.TvView;
import android.net.Uri;
import android.opengl.EGL14;
import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLSurface;
import android.opengl.GLES20;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.Choreographer;
import android.view.Display;
import android.view.Gravity;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.widget.FrameLayout;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Locale;

/** Public TIF only. Explicit, time-bounded tests. No capture, overlay or audio permissions. */
public class Probe extends Activity {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private TvView a, b;
    private Trial trial;
    private String idA, idB, layout, overlay, renderer, format;
    private boolean overlayOnly;
    private float rate;
    private Display.Mode mode;
    private Benchmark benchmark;
    private boolean done, hint;
    private long start;

    private long now() { return SystemClock.elapsedRealtime(); }

    private void log(String msg) {
        Log.i("MonitorDual", "+" + (now() - start) + "ms " + msg);
    }

    private String resolve(TvInputManager manager, String key) {
        if (key == null || !key.matches("HW[0-9]+")) return null;
        String match = null;
        for (TvInputInfo input : manager.getTvInputList()) {
            if (!input.isPassthroughInput() || input.getParentId() != null ||
                (input.getType() != TvInputInfo.TYPE_HDMI &&
                 input.getType() != TvInputInfo.TYPE_DISPLAY_PORT)) continue;
            if (!input.getId().endsWith("/" + key)) continue;
            if (match != null) return null;
            match = input.getId();
        }
        return match;
    }

    private String option(String key, String fallback) {
        String value = getIntent().getStringExtra(key);
        return value == null ? fallback : value;
    }

    private String inputLabel(String id) {
        String key = id.substring(id.lastIndexOf('/') + 1);
        return key.matches("HW[0-9]+") ? key : "other";
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        start = now();
        String first = getIntent().getStringExtra("a");
        String second = getIntent().getStringExtra("b");
        layout = option("layout", "split");
        overlay = option("overlay", "off");
        renderer = option("renderer", "canvas");
        format = option("format", "rgba8");
        rate = getIntent().getFloatExtra("rate", 0);
        hint = getIntent().getBooleanExtra("subHint", false);
        overlayOnly = first == null && second == null && overlay.matches("small|full");
        root = new FrameLayout(this);
        getWindow().setBackgroundDrawable(new ColorDrawable(overlayOnly ? Color.TRANSPARENT : Color.BLACK));
        setContentView(root);
        try {
            if (!layout.matches("pip|split|full") || !overlay.matches("off|small|full")
                    || !renderer.matches("canvas|gles") || !format.matches("rgba8|rgba10")
                    || !Float.isFinite(rate) || rate < 0) {
                end("invalid options");
                return;
            }
            if (!overlayOnly) {
                TvInputManager mgr = getSystemService(TvInputManager.class);
                idA = resolve(mgr, first);
                idB = resolve(mgr, second);
                if (idA == null || (second != null && (idB == null || idA.equals(idB)))
                        || (idB != null && !overlay.equals("off"))) {
                    StringBuilder choices = new StringBuilder("Monitor • passthrough inputs\n");
                    for (TvInputInfo input : mgr.getTvInputList()) {
                        if (!input.isPassthroughInput()) continue;
                        String line = inputLabel(input.getId()) + " type=" + input.getType()
                                + " parent=" + (input.getParentId() != null)
                                + " state=" + mgr.getInputState(input.getId());
                        log(line);
                        choices.append(line).append('\n');
                    }
                    TextView text = new TextView(this);
                    text.setText(choices.toString());
                    text.setTextSize(16);
                    root.addView(text);
                    log("inventory only: no valid selection");
                    return;
                }
            }
            int seconds = Math.max(15, Math.min(600, getIntent().getIntExtra("seconds", 45)));
            trial = new Trial(now(), idB != null, seconds);
            log("duration_s=" + seconds);
            log("layout=" + layout + " subHint=" + hint + " overlayOnly=" + overlayOnly
                    + " renderer=" + renderer + " format=" + format + " rate=" + rate);
            handler.post(poll);
        } catch (RuntimeException e) { failure(e); }
    }

    private String describe(Display.Mode m) {
        return m.getModeId() + " " + m.getPhysicalWidth() + "x" + m.getPhysicalHeight()
                + "@" + m.getRefreshRate();
    }

    private final Runnable poll = new Runnable() {
        @Override public void run() {
            if (done) return;
            try {
                Trial.Action action = trial.tick(now());
                if (action == Trial.Action.END) { end("timeout/complete"); return; }
                if (mode == null && root.getWidth() > 0 && root.getHeight() > 0) {
                    Display display = root.getDisplay();
                    mode = display.getMode();
                    log("mode=" + describe(mode) + " root=" + root.getWidth() + "x" + root.getHeight());
                    for (Display.Mode m : display.getSupportedModes()) log("supported=" + describe(m));
                    if (!overlayOnly) open(false);
                    if (!overlay.equals("off")) benchmark = new Benchmark(overlay.equals("full"));
                }
                if (action == Trial.Action.OPEN_B) open(true);
                if (!done) handler.postDelayed(this, 100);
            } catch (RuntimeException e) { failure(e); }
        }
    };

    private void open(final boolean second) {
        String id = second ? idB : idA;
        final String which = second ? "B " : "A ";
        TvView view = new TvView(this);
        if (second) b = view; else a = view;
        int w = root.getWidth(), h = root.getHeight();
        if (idB != null && layout.equals("split")) { w /= 2; h /= 2; }
        if (second && layout.equals("pip")) { w /= 3; h /= 3; }
        int gravity = second ? Gravity.RIGHT : Gravity.LEFT;
        gravity |= second && layout.equals("pip") ? Gravity.BOTTOM : Gravity.CENTER_VERTICAL;
        if (second && !layout.equals("split")) view.setZOrderMediaOverlay(true);
        view.setCallback(new TvView.TvInputCallback() {
            private void event(boolean available, String what) {
                if (done) return;
                trial.video(second, available, now());
                log(which + what + " " + trial.status(now()));
            }
            @Override public void onVideoAvailable(String input) { event(true, "available"); }
            @Override public void onVideoUnavailable(String input, int reason) {
                event(false, "unavailable=" + reason);
            }
            @Override public void onDisconnected(String input) { event(false, "disconnected"); }
            @Override public void onConnectionFailed(String input) { event(false, "failed"); }
            @Override public void onVideoSizeChanged(String input, int x, int y) {
                if (!done) log(which + "reported_size=" + x + "x" + y);
            }
        });
        root.addView(view, new FrameLayout.LayoutParams(w, h, gravity));
        Uri uri = TvContract.buildChannelUriForPassthroughInput(id);
        // Optional compatibility hypothesis only. Keep the standard passthrough path.
        if (second && hint) uri = uri.buildUpon().appendQueryParameter("path", "sub").build();
        log(which + "tune " + inputLabel(id) + " view=" + w + "x" + h);
        view.tune(id, uri);
    }

    /** A single media-overlay surface in this Activity. */
    private final class Benchmark implements SurfaceHolder.Callback, Choreographer.FrameCallback {
        private final Choreographer clock = Choreographer.getInstance();
        private final SurfaceHolder holder;
        private final SurfaceView surface;
        private final Gl gl = renderer.equals("gles") ? new Gl() : null;
        private final int width, height;
        private int drawW, drawH;
        private final boolean full;
        private final Paint paint = new Paint();
        private final int[] colors = {Color.rgb(1, 1, 1), Color.rgb(8, 8, 8), Color.rgb(16, 16, 16),
                                      Color.RED, Color.BLUE, Color.WHITE};
        private final ArrayList<Long> intervals = new ArrayList<>(), costs = new ArrayList<>();
        private long lastCallback, firstPost, lastPost;

        Benchmark(boolean full) {
            this.full = full;
            width = full ? 3840 : 512;
            height = full ? 2160 : 128;
            drawW = width;
            drawH = height;
            surface = new SurfaceView(Probe.this);
            surface.setZOrderMediaOverlay(true);
            holder = surface.getHolder();
            holder.setFormat(format.equals("rgba10") ? PixelFormat.RGBA_1010102 : PixelFormat.TRANSLUCENT);
            holder.setFixedSize(width, height);
            holder.addCallback(this);
            paint.setTextSize(28);
            root.addView(surface, new FrameLayout.LayoutParams(
                    full ? root.getWidth() : Math.max(1, Math.round(width * (float) root.getWidth() / mode.getPhysicalWidth())),
                    full ? root.getHeight() : Math.max(1, Math.round(height * (float) root.getHeight() / mode.getPhysicalHeight())),
                    Gravity.TOP | Gravity.LEFT));
        }

        @Override public void surfaceCreated(SurfaceHolder h) {
            if (done) return;
            try {
                Surface target = h.getSurface();
                if (rate > 0 && Build.VERSION.SDK_INT >= 30) {
                    target.setFrameRate(rate, Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);
                    log("requested_hz=" + rate);
                }
                if (gl != null) gl.start(target, format.equals("rgba10"));
                clock.postFrameCallback(this);
            } catch (RuntimeException e) { failure(e); }
        }

        @Override public void surfaceChanged(SurfaceHolder h, int format, int w, int height) {
            drawW = w > 0 ? w : width;
            drawH = height > 0 ? height : this.height;
            int lw = surface.getWidth(), lh = surface.getHeight();
            int pw = Math.round(lw * (float) mode.getPhysicalWidth() / root.getWidth());
            int ph = Math.round(lh * (float) mode.getPhysicalHeight() / root.getHeight());
            log("overlay=" + overlay + " surface=" + w + "x" + height + " format=" + format
                    + " logical=" + lw + "x" + lh + " physical_estimate=" + pw + "x" + ph);
        }

        @Override public void surfaceDestroyed(SurfaceHolder h) {
            clock.removeFrameCallback(this);
            if (gl != null) gl.close();
        }

        @Override public void doFrame(long frameTimeNanos) {
            if (done) return;
            long begin = System.nanoTime();
            if (lastCallback != 0) intervals.add(begin - lastCallback);
            lastCallback = begin;
            try {
                if (gl == null) {
                    Canvas c = holder.lockHardwareCanvas();
                    try {
                        draw(c, costs.size() + 1);
                    } finally {
                        holder.unlockCanvasAndPost(c);
                    }
                } else {
                    gl.clear();
                    draw(null, costs.size() + 1);
                    gl.swap();
                }
                lastPost = System.nanoTime();
                if (costs.isEmpty()) firstPost = lastPost;
                costs.add(lastPost - begin);
                clock.postFrameCallback(this);
            } catch (RuntimeException e) { failure(e); }
        }

        private void rect(Canvas c, int x, int y, int w, int h, int color) {
            if (gl != null) {
                GLES20.glScissor(x, drawH - y - h, w, h);
                GLES20.glClearColor(Color.red(color) / 255f, Color.green(color) / 255f,
                        Color.blue(color) / 255f, 1f);
                GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT);
                return;
            }
            paint.setColor(color);
            c.drawRect(x, y, x+w, y+h, paint);
        }

        private void draw(Canvas c, int frame) {
            if (c != null) c.drawColor(Color.TRANSPARENT, PorterDuff.Mode.CLEAR);
            int w = drawW, h = drawH;
            int flash = (frame & 1) == 0 ? Color.WHITE : Color.BLACK;
            if (full) {
                // Visit both physical edges. CLEAR above must remove the preceding positions.
                int step = Math.abs((frame - 1) % 480 - 240);
                rect(c, (w-32)*step/240, h/3, 32, 32, Color.WHITE);
                rect(c, w/3, (h-32)*step/240, 32, 32, Color.CYAN);
                rect(c, w/2-16, h/2-16, 32, 32, flash);
            }
            for (int i = 0; i < 4; i++) {
                boolean left = (i & 1) == 0, top = (i & 2) == 0;
                if (full) rect(c, left ? 2 : w-34, top ? 2 : h-34, 32, 32, flash);
                rect(c, left ? 0 : w-24, top ? 0 : h-1, 24, 1, Color.WHITE);
                rect(c, left ? 0 : w-1, top ? 0 : h-24, 1, 24, Color.WHITE);
            }
            int x = full ? w/2-100 : 16, y = full ? h/2-24 : 16;
            for (int i = 0; i < 48; i++) {
                int color = (i & 1) == 0 ? Color.WHITE : Color.BLACK;
                rect(c, x+i, y, 1, 40, color);
                rect(c, x+(full ? 152 : 60), y+i, 40, 1, color);
            }
            for (int i = 0; i < colors.length; i++) rect(c, 148+i*40, 16, 24, 24, colors[i]);
            rect(c, 420, 16, 56, 56, flash);
            if (c == null) return; // No text rasterization on the GLES path.
            rect(c, 148, 58, 148, 36, Color.BLACK);
            paint.setColor(Color.WHITE);
            c.drawText("#" + frame, 154, 86, paint);
        }

        private String stats(ArrayList<Long> values) {
            int n = values.size();
            if (n == 0) return "unknown";
            Collections.sort(values);
            double median = (values.get((n-1)/2) + values.get(n/2)) / 2e6;
            return String.format(Locale.ROOT, "%.3f/%.3f", median, values.get((95*n-1)/100) / 1e6);
        }

        void stop() {
            clock.removeFrameCallback(this);
            if (gl != null) gl.close();
            holder.removeCallback(this);
            String fps = lastPost > firstPost ? String.format(Locale.ROOT, "%.2f",
                    (costs.size()-1) * 1e9 / (lastPost-firstPost)) : "unknown";
            log("overlay=" + overlay + " posts=" + costs.size() + " submit_fps=" + fps
                    + " callback_ms_median/p95=" + stats(intervals)
                    + " draw_post_ms_median/p95=" + stats(costs));
        }
    }

    private static final class Gl {
        private EGLDisplay display = EGL14.EGL_NO_DISPLAY;
        private EGLContext context = EGL14.EGL_NO_CONTEXT;
        private EGLSurface window = EGL14.EGL_NO_SURFACE;

        private static void check(boolean ok) {
            if (!ok) throw new IllegalStateException("EGL failure");
        }

        void start(Surface target, boolean tenBit) {
            display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY);
            int[] version = new int[2];
            check(display != EGL14.EGL_NO_DISPLAY && EGL14.eglInitialize(display, version, 0, version, 1));
            EGLConfig config = tenBit ? createContext(true, 3) : null;
            if (config == null) config = createContext(tenBit, 2);
            check(config != null);
            window = EGL14.eglCreateWindowSurface(display, config, target, new int[]{EGL14.EGL_NONE}, 0);
            check(window != EGL14.EGL_NO_SURFACE);
        }

        private EGLConfig createContext(boolean tenBit, int clientVersion) {
            int rgb = tenBit ? 10 : 8;
            int[] attrs = {EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT,
                    EGL14.EGL_RENDERABLE_TYPE, clientVersion == 3 ? 0x0040 : EGL14.EGL_OPENGL_ES2_BIT,
                    EGL14.EGL_RED_SIZE, rgb, EGL14.EGL_GREEN_SIZE, rgb, EGL14.EGL_BLUE_SIZE, rgb,
                    EGL14.EGL_ALPHA_SIZE, tenBit ? 2 : 8, EGL14.EGL_BUFFER_SIZE, 32, EGL14.EGL_NONE};
            int[] count = new int[1], bits = new int[1];
            if (!EGL14.eglChooseConfig(display, attrs, 0, null, 0, 0, count, 0) || count[0] == 0) return null;
            EGLConfig[] configs = new EGLConfig[count[0]];
            if (!EGL14.eglChooseConfig(display, attrs, 0, configs, 0, configs.length, count, 0)) return null;
            // EGL channel sizes are minima. Skip larger float configs.
            for (int i = 0; i < count[0]; i++) {
                if (EGL14.eglGetConfigAttrib(display, configs[i], EGL14.EGL_BUFFER_SIZE, bits, 0)
                        && bits[0] == 32) {
                    context = EGL14.eglCreateContext(display, configs[i], EGL14.EGL_NO_CONTEXT,
                            new int[]{EGL14.EGL_CONTEXT_CLIENT_VERSION, clientVersion, EGL14.EGL_NONE}, 0);
                    if (context != EGL14.EGL_NO_CONTEXT) return configs[i];
                }
            }
            return null;
        }

        void clear() {
            check(EGL14.eglMakeCurrent(display, window, window, context));
            GLES20.glDisable(GLES20.GL_SCISSOR_TEST);
            GLES20.glClearColor(0, 0, 0, 0);
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT);
            GLES20.glEnable(GLES20.GL_SCISSOR_TEST);
        }

        void swap() { check(EGL14.eglSwapBuffers(display, window)); }

        void close() {
            if (display == EGL14.EGL_NO_DISPLAY) return;
            EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT);
            if (window != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(display, window);
            if (context != EGL14.EGL_NO_CONTEXT) EGL14.eglDestroyContext(display, context);
            EGL14.eglTerminate(display);
            display = EGL14.EGL_NO_DISPLAY;
            context = EGL14.EGL_NO_CONTEXT;
            window = EGL14.EGL_NO_SURFACE;
        }
    }

    private void failure(RuntimeException e) { end("error=" + e.getClass().getSimpleName()); }

    private void release(TvView v) {
        if (v == null) return;
        try { v.reset(); } catch (RuntimeException e) { log("reset " + e.getClass().getSimpleName()); }
    }

    private void end(String why) {
        if (done) return;
        done = true;
        handler.removeCallbacksAndMessages(null);
        log(why + (trial == null ? "" : " " + trial.status(now())));
        if (benchmark != null) benchmark.stop();
        release(b);
        release(a);
        finish();
    }

    @Override protected void onPause() {
        end("background");
        super.onPause();
    }
}
