# SPDX-License-Identifier: GPL-2.0-or-later
"""Record the private Cinnamon session with its actual X11 pointer and drag previews."""
import os
import subprocess
import time
from pathlib import Path

import cairo
from gi.repository import Gdk, GdkPixbuf, Gtk


STEPS = [
    ("Pin Mail", "Drag it to the panel."),
    ("Swap icons", "Drop Mail on Calendar."),
    ("Hide Mail", "Drop it on the arrow."),
    ("Grayscale", "On the panel only"),
    ("Grayscale", "On the panel and in the grid"),
]


class Demo:
    def __init__(self, desktop, evaluate, set_colors, scale):
        assert scale == 2, "Use SCALE=2 tests/smart-tray.sh --demo"
        self.desktop = desktop
        self.evaluate = evaluate
        self.set_colors = set_colors
        self.step = 0
        self.logo = GdkPixbuf.Pixbuf.new_from_file_at_size("artwork/icon.svg", 56, 56)
        self.width, self.height = 964, 450
        root = Gdk.get_default_root_window()
        self.x, self.y = root.get_width() - self.width, root.get_height() - self.height
        self.rest = self.x + 332, self.y + 300
        self.pointer = self.rest

    def paint(self, ctx):
        ctx.translate(self.x, self.y)
        bg = cairo.LinearGradient(30, 375, 920, 0)
        bg.add_color_stop_rgb(0, .04, .13, .22)
        bg.add_color_stop_rgb(1, .10, .53, .57)
        ctx.set_source(bg)
        ctx.paint()
        Gdk.cairo_set_source_pixbuf(ctx, self.logo, 40, 74)
        ctx.paint()
        ctx.select_font_face("Ubuntu", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_source_rgb(1, 1, 1)
        ctx.set_font_size(29)
        ctx.move_to(108, 112)
        ctx.show_text("Smart Tray")
        title, action = STEPS[self.step]
        ctx.set_font_size(44)
        ctx.move_to(42, 206)
        ctx.show_text(title)
        ctx.select_font_face("Ubuntu")
        ctx.set_font_size(23)
        ctx.move_to(44, 248)
        ctx.show_text(action)
        for i in range(len(STEPS)):
            ctx.set_source_rgba(.38, .95, .82, 1 if i == self.step else .28)
            ctx.rectangle(44 + 48 * i, 294, 39, 5)
            ctx.fill()

    def caption(self, step):
        self.step = step
        self.desktop.queue_draw()
        self.pause(.55)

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

    def drag(self, source, target):
        self.move(self.center(source), .62)
        subprocess.run(["xdotool", "mousedown", "1"], check=True)
        self.pause(.20)
        self.move(self.center(target), 1.0)
        self.pause(.18)
        assert self.evaluate("!!a.drag.clone")
        subprocess.run(["xdotool", "mouseup", "1"], check=True)
        self.pause(.18)
        self.move(self.rest, .50)
        self.pause(.30)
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
            self.caption(0)
            self.drag("a.ordered(true)[0].icon.actor", "a.ordered(false)[1].icon.actor")
            assert self.evaluate("a.ordered(false)[1].id === 'mail'")
            subprocess.run(["xdotool", "click", "1"], check=True)
            self.pause(.25)
            assert self.evaluate("!a.menu.isOpen")
            self.caption(1)
            self.drag("a.ordered(false)[1].icon.actor", "a.ordered(false)[2].icon.actor")
            assert self.evaluate("a.ordered(false)[2].id === 'mail'")
            self.caption(2)
            self.drag("a.ordered(false)[2].icon.actor", "a._chevron")
            assert self.evaluate("a.ordered(true)[0].id === 'mail'")
            self.move(self.center("a._chevron"), .55)
            subprocess.run(["xdotool", "click", "1"], check=True)
            self.move(self.rest, .50)
            assert self.evaluate("a.menu.isOpen")
            for step, mode in [(3, "panel"), (4, "all")]:
                self.caption(step)
                self.set_colors(mode)
                self.pause(2)
            self.set_colors("color")
            self.caption(0)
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
