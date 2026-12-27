package local.monitor.dual;

/** Monotonic milliseconds. The state machine knows callbacks, never pixels. */
final class Trial {
    enum Action { WAIT, OPEN_B, END }
    private final boolean dual;
    private final long start, duration;
    private long stable = -1, opened = -1, both = -1, longest = 0;
    private int losses = 0;
    private boolean a, b;

    Trial(long now, boolean dual) {
        this(now, dual, 45);
    }

    Trial(long now, boolean dual, int seconds) {
        duration = 1000L * Math.max(15, Math.min(600, seconds));
        this.dual = dual;
        start = now;
    }

    void video(boolean second, boolean ready, long now) {
        if (second) {
            if (opened < 0) return;
            b = ready;
        } else if (a != ready) {
            if (a && opened >= 0) losses++;
            stable = ready ? now : -1;
            a = ready;
        }
        if (a && b && both < 0) both = now;
        if (!(a && b) && both >= 0) {
            longest = longest(now);
            both = -1;
        }
    }

    Action tick(long now) {
        if (!dual) return now - start >= duration ? Action.END : Action.WAIT;
        if (opened >= 0) return now - opened >= duration ? Action.END : Action.WAIT;
        if (now - start >= 25000) return Action.END;
        if (stable >= 0 && now - stable >= 5000) {
            opened = now;
            return Action.OPEN_B;
        }
        return Action.WAIT;
    }

    long longest(long now) {
        return both < 0 ? longest : Math.max(longest, now - both);
    }

    String status(long now) {
        return "A=" + a + " B_requested=" + (opened >= 0) + " B=" + b
                + " A_losses=" + losses + " callback_overlap_max_ms=" + longest(now);
    }
}
