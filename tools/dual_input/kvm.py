"""Offline keyboard/mouse routing policy. No input hooks, USB writes or video control."""
import argparse
from dataclasses import dataclass
import time

# Examples from docs/dual-input/hardware.md. Calibrate them on the actual monitor.
DEFAULT_SOURCES = {29: "A", 23: "B", 34: "local"}
SHORTCUTS = {"ctrl-alt-1": "A", "ctrl-alt-2": "B", "ctrl-alt-0": "local"}
DOUBLE_MS = 350


@dataclass(frozen=True)
class Plan:
    mode: str
    target: str
    actions: tuple


class Router:
    """Accept logical events from a trusted controller, never raw ADB poll results."""

    def __init__(self, sources=None):
        self.sources = dict(DEFAULT_SOURCES if sources is None else sources)
        if any(t not in ("A", "B", "local") for t in self.sources.values()):
            raise ValueError("invalid target")
        self.mode = "single"
        self.target = "off"
        self._reset_gestures()

    def _reset_gestures(self):
        self._temporary = False
        self._first = None
        self._held = False

    def _plan(self, target):
        actions = []
        if target != self.target:
            if self.target != "off":
                actions.append("release-all:" + self.target)
            actions.extend(("select:" + target, "osd:" + target))
            self.target = target
        return Plan(self.mode, self.target, tuple(actions))

    def event(self, name, *, confirmed_source=None, now_ms=None):
        """'source' requires an independently confirmed foreground video change.
        'lost' invalidates the session. Only a fresh mode event may re-arm it.
        """
        if name == "lost":
            self.mode = "suspended"
            self._reset_gestures()
            return self._plan("off")
        if name in ("single", "dual"):
            if self.mode == name:
                return self._plan(self.target)
            self.mode = name
            self._reset_gestures()
            return self._plan("A" if name == "dual" else "off")
        if name == "source":
            if self.mode == "single":
                return self._plan(self.sources.get(confirmed_source, "off"))
            return self._plan(self.target)
        if name not in SHORTCUTS and name not in ("side-down", "side-up", "scroll-down", "scroll-up"):
            raise ValueError("unknown event")
        if self.mode != "dual":
            return self._plan(self.target)

        if name == "scroll-up":
            self._held = False
        elif name == "scroll-down":
            if self._held:
                return self._plan(self.target)
            self._held = True
            now = time.monotonic_ns() // 1_000_000 if now_ms is None else now_ms
            if self._first is not None and 0 <= now - self._first <= DOUBLE_MS:
                self._first = None
                self._temporary = False
                return self._plan("B" if self.target == "A" else "A")
            self._first = now
        else:
            self._first = None
            if name in SHORTCUTS:
                self._temporary = False
                return self._plan(SHORTCUTS[name])
            if name == "side-down" and self.target == "A":
                self._temporary = True
                return self._plan("B")
            if name == "side-up" and self._temporary:
                self._temporary = False
                return self._plan("A")
        return self._plan(self.target)


def demo():
    router = Router()
    for i, command in enumerate(("source:29", "source:23", "dual", "side-down", "side-up",
                                 "scroll-down", "scroll-up", "scroll-down", "scroll-up",
                                 "source:29", "ctrl-alt-0", "single", "source:29", "lost")):
        name, _, value = command.partition(":")
        plan = router.event(name, confirmed_source=int(value) if value else None, now_ms=i * 100)
        print(f"{command:15} {plan.mode:10} {plan.target:6} {' '.join(plan.actions)}")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    demo()
