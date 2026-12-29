# SPDX-License-Identifier: GPL-2.0-or-later
"""Record the private Cinnamon session with its actual X11 pointer and drag previews."""
import os
import subprocess
import time
from pathlib import Path

from gi.repository import Gdk, Gtk


class Demo:
    def __init__(self, evaluate, set_colors, scale):
        assert scale == 2, "Use SCALE=2 tests/smart-tray.sh --demo"
        self.evaluate = evaluate
        self.set_colors = set_colors
        self.width, self.height = 644, 430
        root = Gdk.get_default_root_window()
        self.x, self.y = root.get_width() - self.width, root.get_height() - self.height
        self.rest = self.x + 76, self.y + 264
        self.pointer = self.rest

    @staticmethod
    def pause(seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(.005)

    def center(self, actor):
        return self.evaluate("((w) => w.get_transformed_position().map((n,i) => "
                             f"Math.round(n+w.get_size()[i]/2)))({actor})")

    def move(self, target, seconds):
        start = time.monotonic()
        frames = round(seconds * 30)
        for i in range(1, frames + 1):
            t = i / frames
            ease = t * t * (3 - 2 * t)
            point = [str(round(a + ease * (b - a))) for a, b in zip(self.pointer, target)]
            subprocess.run(["xdotool", "mousemove", *point], check=True)
            self.pause(start + t * seconds - time.monotonic())
        self.pointer = target

    def drag(self, source, target, rest):
        self.move(self.center(source), .45)
        subprocess.run(["xdotool", "mousedown", "1"], check=True)
        self.pause(.15)
        self.move(self.center(target), .8)
        self.pause(.18)
        assert self.evaluate("!!a.drag.clone")
        subprocess.run(["xdotool", "mouseup", "1"], check=True)
        self.pause(.14)
        self.move(rest, .35)
        self.pause(.42)
        assert self.evaluate("!a.drag.active")

    def record(self):
        raw = Path.home() / "capture.mkv"
        gif = Path.home() / "smart-tray.gif"
        self.move(self.rest, .2)
        self.pause(.5)
        ffmpeg = ["ffmpeg", "-loglevel", "error", "-y"]
        recorder = subprocess.Popen(ffmpeg + [
            "-f", "x11grab", "-framerate", "20", "-draw_mouse", "1",
            "-video_size", f"{self.width}x{self.height}", "-i", f"{os.environ['DISPLAY']}+{self.x},{self.y}",
            "-c:v", "ffv1", "-threads", "2", str(raw)
        ], stdin=subprocess.PIPE)
        try:
            self.pause(1)
            # Swapping the first two icons lets the final drop on the arrow
            # restore the original order in both groups for a seamless loop.
            self.drag("a.ordered(true)[0].icon.actor", "a.ordered(true)[1].icon.actor",
                      (self.x + 227, self.y + 151))
            assert self.evaluate("a.ordered(true)[1].id === 'flameshot'")
            self.drag("a.ordered(true)[1].icon.actor", "a.ordered(false)[1].icon.actor", self.rest)
            assert self.evaluate("a.ordered(false)[1].id === 'flameshot'")
            subprocess.run(["xdotool", "click", "1"], check=True)
            self.pause(.24)
            assert self.evaluate("!a.menu.isOpen")
            self.drag("a.ordered(false)[1].icon.actor", "a.ordered(false)[2].icon.actor",
                      (self.x + 390, self.y + 300))
            assert self.evaluate("a.ordered(false)[2].id === 'flameshot'")
            self.drag("a.ordered(false)[2].icon.actor", "a._chevron", (self.x + 280, self.y + 315))
            assert self.evaluate("a.ordered(true)[0].id === 'flameshot'")
            self.move(self.center("a._chevron"), .4)
            subprocess.run(["xdotool", "click", "1"], check=True)
            self.move(self.rest, .50)
            assert self.evaluate("a.menu.isOpen")
            self.pause(.9)
            for mode in ("panel", "all", "color"):
                self.set_colors(mode)
                self.pause(1.5 if mode != "color" else .85)
        finally:
            recorder.communicate(b"q", timeout=10)
        assert recorder.returncode == 0
        subprocess.run(ffmpeg + [
            "-i", str(raw), "-filter_complex_threads", "1", "-filter_complex",
            "fps=20,split[a][b];[a]palettegen=reserve_transparent=1[p];"
            "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
            "-loop", "0", str(gif)
        ], check=True)
        Path("artwork/smart-tray.gif").write_bytes(gif.read_bytes())
