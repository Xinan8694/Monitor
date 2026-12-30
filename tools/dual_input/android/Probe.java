package local.monitor.dual;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.PorterDuff;
import android.media.tv.TvContract;
import android.media.tv.TvInputInfo;
import android.media.tv.TvInputManager;
import android.media.tv.TvView;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.Choreographer;
import android.view.Gravity;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.widget.FrameLayout;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Locale;

/** Public TIF only. Explicit, time-bounded tests. No capture, overlay or audio permissions. */
public final class Probe extends Activity {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private TvView a, b;
    private Trial trial;
    private String idA, idB, layout, overlay;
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

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        start = now();
        root = new FrameLayout(this);
        setContentView(root);
        try {
            TvInputManager mgr = getSystemService(TvInputManager.class);
            StringBuilder choices = new StringBuilder("Monitor • passthrough inputs\n");
            for (TvInputInfo input : mgr.getTvInputList()) {
                if (!input.isPassthroughInput()) continue;
                String line = input.getId() + " type=" + input.getType()
                    + " parent=" + input.getParentId() + " state=" + mgr.getInputState(input.getId());
                log(line);
                choices.append(line).append('\n');
            }
            String first = getIntent().getStringExtra("a");
            String second = getIntent().getStringExtra("b");
            idA = resolve(mgr, first);
            idB = resolve(mgr, second);
            layout = getIntent().getStringExtra("layout");
            if (layout == null) layout = "split";
            overlay = getIntent().getStringExtra("overlay");
            if (overlay == null) overlay = "off";
            hint = getIntent().getBooleanExtra("subHint", false);
            if (idA == null || (second != null && (idB == null || idA.equals(idB)))
                    || !layout.matches("pip|split|full") || !overlay.matches("off|small|full")
                    || (idB != null && !overlay.equals("off"))) {
                TextView text = new TextView(this);
                text.setText(choices.toString());
                text.setTextSize(16);
                root.addView(text);
                log("inventory only: no valid selection");
                return;
            }
            int seconds = Math.max(15, Math.min(600, getIntent().getIntExtra("seconds", 45)));
            trial = new Trial(now(), idB != null, seconds);
            log("duration_s=" + seconds);
            log("layout=" + layout + " subHint=" + hint);
            handler.post(poll);
        } catch (RuntimeException e) { failure(e); }
    }

    private final Runnable poll = new Runnable() {
        @Override public void run() {
            if (done) return;
            try {
                Trial.Action action = trial.tick(now());
                if (action == Trial.Action.END) { end("timeout/complete"); return; }
                if (a == null && root.getWidth() > 0 && root.getHeight() > 0) open(false);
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
        log(which + "tune " + id + " view=" + w + "x" + h);
        view.tune(id, uri);
        if (!second && !overlay.equals("off")) benchmark = new Benchmark(overlay.equals("full"));
    }

    /** A single media-overlay surface in this Activity. Never request a display mode switch. */
    private final class Benchmark implements SurfaceHolder.Callback, Choreographer.FrameCallback {
        private final Choreographer clock = Choreographer.getInstance();
        private final SurfaceHolder holder;
        private final boolean full;
        private final Paint paint = new Paint();
        private final int[] colors = {Color.rgb(1, 1, 1), Color.rgb(8, 8, 8), Color.rgb(16, 16, 16),
                                      Color.RED, Color.BLUE, Color.WHITE};
        private final ArrayList<Long> intervals = new ArrayList<>(), costs = new ArrayList<>();
        private long lastCallback, firstPost, lastPost;

        Benchmark(boolean full) {
            this.full = full;
            SurfaceView surface = new SurfaceView(Probe.this);
            surface.setZOrderMediaOverlay(true);
            holder = surface.getHolder();
            holder.setFormat(PixelFormat.TRANSLUCENT);
            holder.setFixedSize(full ? 3840 : 512, full ? 2160 : 128);
            holder.addCallback(this);
            paint.setTextSize(28);
            root.addView(surface, new FrameLayout.LayoutParams(
                    full ? root.getWidth() : 512, full ? root.getHeight() : 128,
                    Gravity.TOP | Gravity.LEFT));
        }

        @Override public void surfaceCreated(SurfaceHolder h) {
            if (!done) clock.postFrameCallback(this);
        }

        @Override public void surfaceChanged(SurfaceHolder h, int format, int w, int height) {
            log("overlay=" + overlay + " surface=" + w + "x" + height + " format=" + format);
        }

        @Override public void surfaceDestroyed(SurfaceHolder h) {
            clock.removeFrameCallback(this);
        }

        @Override public void doFrame(long frameTimeNanos) {
            if (done) return;
            long begin = System.nanoTime();
            if (lastCallback != 0) intervals.add(begin - lastCallback);
            lastCallback = begin;
            try {
                Canvas c = holder.lockHardwareCanvas();
                try {
                    draw(c, costs.size() + 1);
                } finally {
                    holder.unlockCanvasAndPost(c);
                }
                lastPost = System.nanoTime();
                if (costs.isEmpty()) firstPost = lastPost;
                costs.add(lastPost - begin);
                clock.postFrameCallback(this);
            } catch (RuntimeException e) { failure(e); }
        }

        private void rect(Canvas c, int x, int y, int w, int h, int color) {
            paint.setColor(color);
            c.drawRect(x, y, x+w, y+h, paint);
        }

        private void draw(Canvas c, int frame) {
            c.drawColor(Color.TRANSPARENT, PorterDuff.Mode.CLEAR);
            int w = c.getWidth(), h = c.getHeight();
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
            holder.removeCallback(this);
            String fps = lastPost > firstPost ? String.format(Locale.ROOT, "%.2f",
                    (costs.size()-1) * 1e9 / (lastPost-firstPost)) : "unknown";
            log("overlay=" + overlay + " posts=" + costs.size() + " submit_fps=" + fps
                    + " callback_ms_median/p95=" + stats(intervals)
                    + " draw_post_ms_median/p95=" + stats(costs));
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
