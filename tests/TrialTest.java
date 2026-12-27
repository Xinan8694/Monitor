package local.monitor.dual;

import java.util.Random;

public class TrialTest {
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError();
    }
    public static void main(String[] args) {
        Trial t = new Trial(0, true);
        t.video(false, true, 10);
        t.video(false, false, 5000);
        t.video(false, true, 5010);
        check(t.tick(6000)==Trial.Action.WAIT);
        t.video(false, true, 7000);
        check(t.tick(10009)==Trial.Action.WAIT);
        check(t.tick(10010)==Trial.Action.OPEN_B);
        check(t.tick(10011)==Trial.Action.WAIT);
        t.video(true, true, 10300);
        t.video(false, false, 12600);
        t.video(false, false, 13000);
        check(t.longest(13100)==2300 && t.status(13100).contains("A_losses=1"));
        check(t.tick(55009)==Trial.Action.WAIT && t.tick(55010)==Trial.Action.END);
        check(new Trial(1, false).tick(45001)==Trial.Action.END);
        check(new Trial(1, true).tick(25001)==Trial.Action.END);
        t = new Trial(0, true, Integer.MAX_VALUE);
        t.video(false, true, 0);
        check(t.tick(5000)==Trial.Action.OPEN_B);
        check(t.tick(604999)==Trial.Action.WAIT && t.tick(605000)==Trial.Action.END);
        check(new Trial(0, false, -1).tick(14999)==Trial.Action.WAIT);
        check(new Trial(0, false, -1).tick(15000)==Trial.Action.END);
        Random rng = new Random(3200160);
        for (int test = 0; test < 10000; test++) {
            t = new Trial(0, true);
            boolean a = false, b = false, open = false;
            int continuous = 0, both = 0, max = 0, losses = 0;
            for (int step=0; step<240; step++) {
                int ms = step * 100;
                boolean next = rng.nextInt(50) == 0 ? !a : a;
                if (open && a && !next) losses++;
                a = next;
                if (open && rng.nextInt(12)==0) b = !b;
                t.video(false, a, ms);
                t.video(true, b, ms);
                continuous = a ? continuous+1 : 0;
                Trial.Action action = t.tick(ms);
                boolean expected = !open && continuous >= 51;
                check((action==Trial.Action.OPEN_B) == expected);
                open |= expected;
                if (a && b) both++; else both=0;
                max = Math.max(max, both);
                check(t.longest(ms+100)==100L*max);
            }
            check(t.status(24000).contains("A_losses="+losses+" "));
        }
        System.out.println("PASS 10000 callback timelines");
    }
}
