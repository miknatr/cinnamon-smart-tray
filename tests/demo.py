# SPDX-License-Identifier: GPL-2.0-or-later
"""Record the private Cinnamon session with its actual X11 pointer and drag previews."""
import os
import subprocess
import time
from pathlib import Path

import cairo
from gi.repository import Gdk, GdkPixbuf, Gtk


STEPS = [
    ("Reorder the grid", "Drag Flameshot onto Steam."),
    ("Pin an icon", "Drag Flameshot to the panel."),
    ("Swap panel icons", "Drop Flameshot on Slack."),
    ("Hide an icon", "Drop it on the arrow."),
    ("Grayscale", "On the panel only"),
    ("Grayscale", "On the panel and in the grid"),
]


class Demo:
    def __init__(self, desktop, evaluate, set_colors, scale):
        assert scale == 2, "Use SCALE=2 tests/smart-tray.sh --demo"
        self.desktop = desktop
        self.evaluate = evaluate
        self.set_colors = set_colors
        self.width, self.height = 960, 430
        root = Gdk.get_default_root_window()
        self.x, self.y = root.get_width() - self.width, root.get_height() - self.height
        self.rest = self.x + 392, self.y + 284
        self.pointer = self.rest
        self.logo = GdkPixbuf.Pixbuf.new_from_file_at_size("artwork/icon.svg", 56, 56)
        self.step = 0
        desktop.connect_after("draw", self.draw_caption)
        desktop.queue_draw()

    def draw_caption(self, desktop, ctx):
        # Paint on the wallpaper only. Cinnamon draws the popup and panel above it.
        ctx.translate(self.x, self.y)
        shade = cairo.LinearGradient(0, 0, 550, 0)
        shade.add_color_stop_rgba(0, .03, .07, .06, .83)
        shade.add_color_stop_rgba(.6, .03, .07, .06, .64)
        shade.add_color_stop_rgba(1, .03, .07, .06, 0)
        ctx.set_source(shade)
        ctx.paint()
        Gdk.cairo_set_source_pixbuf(ctx, self.logo, 40, 61)
        ctx.paint()
        ctx.select_font_face("Ubuntu", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_source_rgb(1, 1, 1)
        ctx.set_font_size(29)
        ctx.move_to(108, 99)
        ctx.show_text("Smart Tray")
        title, action = STEPS[self.step]
        ctx.set_font_size(42)
        ctx.move_to(42, 195)
        ctx.show_text(title)
        ctx.select_font_face("Ubuntu")
        ctx.set_font_size(26)
        ctx.set_source_rgb(.92, .96, .91)
        ctx.move_to(44, 241)
        ctx.show_text(action)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_width(6)
        for i in range(len(STEPS)):
            ctx.set_source_rgba(.69, .96, .57, 1 if i == self.step else .24)
            ctx.move_to(47 + 46 * i, 293)
            ctx.rel_line_to(30, 0)
            ctx.stroke()

    def caption(self, step, hold=.2):
        self.step = step
        self.desktop.queue_draw()
        self.pause(hold)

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
                      (self.x + 543, self.y + 151))
            assert self.evaluate("a.ordered(true)[1].id === 'flameshot'")
            self.caption(1)
            self.drag("a.ordered(true)[1].icon.actor", "a.ordered(false)[1].icon.actor", self.rest)
            assert self.evaluate("a.ordered(false)[1].id === 'flameshot'")
            subprocess.run(["xdotool", "click", "1"], check=True)
            self.pause(.24)
            assert self.evaluate("!a.menu.isOpen")
            self.caption(2)
            self.drag("a.ordered(false)[1].icon.actor", "a.ordered(false)[2].icon.actor",
                      (self.x + 706, self.y + 300))
            assert self.evaluate("a.ordered(false)[2].id === 'flameshot'")
            self.caption(3)
            self.drag("a.ordered(false)[2].icon.actor", "a._chevron", (self.x + 596, self.y + 315))
            assert self.evaluate("a.ordered(true)[0].id === 'flameshot'")
            self.move(self.center("a._chevron"), .4)
            subprocess.run(["xdotool", "click", "1"], check=True)
            self.move(self.rest, .50)
            assert self.evaluate("a.menu.isOpen")
            self.pause(.9)
            for step, mode, hold in [(4, "panel", 2), (5, "all", 2), (0, "color", .6)]:
                self.set_colors(mode)
                self.caption(step, hold)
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
