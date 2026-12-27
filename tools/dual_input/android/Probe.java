package local.monitor.dual;

import android.app.Activity;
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
import android.view.Gravity;
import android.widget.FrameLayout;
import android.widget.TextView;

/** Public TIF only. Explicit, time-bounded tests. No capture, overlay or audio permissions. */
public final class Probe extends Activity {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private TvView a, b;
    private Trial trial;
    private String idA, idB, layout;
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
            hint = getIntent().getBooleanExtra("subHint", false);
            if (idA == null || (second != null && (idB == null || idA.equals(idB)))
                    || !layout.matches("pip|split|full")) {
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
        release(b);
        release(a);
        finish();
    }

    @Override protected void onPause() {
        end("background");
        super.onPause();
    }
}
