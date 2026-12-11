"""Animate the formatted numbers supplied by the download engine."""

import re

from gi.repository import Graphene, Gtk, Pango

from motion import SPRING_LANDING, spring_progress
from theme import TOKENS


BEAT = TOKENS["motion"]["odometer"]["targetBeatMs"] / 1000
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
RATE = re.compile(r"\d\s*[A-Za-z]*B/s\b")
FONT_FEATURES = Pango.AttrList()
FONT_FEATURES.insert(Pango.attr_font_features_new("tnum"))


class MetricsView(Gtk.Widget):
    """Roll digit glyphs while keeping the exact engine message available."""

    def __init__(self):
        super().__init__(visible=False)
        self.add_css_class("baixador-detail")
        self.set_accessible_role(Gtk.AccessibleRole.LABEL)
        self.current = self.previous = ""
        self.started = None
        self.tick = 0

    def set_message(self, text):
        if text == self.current:
            return
        self.previous, self.current = self.current, text
        self.started = None
        if self.tick:
            self.remove_tick_callback(self.tick)
            self.tick = 0
        self.set_visible(bool(RATE.search(text)))
        if not self.get_visible():
            return
        self.set_tooltip_text(text)
        self.update_property([Gtk.AccessibleProperty.LABEL], [text])
        if self.compatible_numbers() and self.animations_enabled():
            self.tick = self.add_tick_callback(self.advance)
        self.queue_resize()
        self.queue_draw()

    def compatible_numbers(self):
        return self.previous != self.current and re.sub(r"\d", "0", self.previous) == re.sub(r"\d", "0", self.current)

    def animations_enabled(self):
        return Gtk.Settings.get_for_display(self.get_display()).props.gtk_enable_animations

    def elapsed(self):
        if self.started is None:
            return 0
        clock = self.get_frame_clock()
        return (clock.get_frame_time() - self.started) / 1_000_000 if clock else 1

    def advance(self, _widget, clock):
        if self.started is None:
            self.started = clock.get_frame_time()
        self.queue_draw()
        if self.elapsed() >= 0.7 or not self.animations_enabled():
            self.tick = 0
            return False
        return True

    def layout(self, text):
        layout = self.create_pango_layout(text)
        layout.set_attributes(FONT_FEATURES)
        return layout

    def do_measure(self, orientation, for_size):
        width, height = self.layout(self.current).get_pixel_size()
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 0, width, -1, -1
        return height, height, -1, -1

    def do_snapshot(self, snapshot):
        layout = self.layout(self.current)
        width, height = layout.get_pixel_size()
        color = self.get_color()
        if not self.tick or width > self.get_width():
            layout.set_width(self.get_width() * Pango.SCALE)
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            snapshot.append_layout(layout, color)
            return
        elapsed = self.elapsed()
        whole = self.current
        previous = self.previous
        attributes = FONT_FEATURES.copy()
        for field in NUMBER.finditer(whole):
            for index in range(field.start(), field.end()):
                old, new = previous[index], whole[index]
                if old == new or not new.isdecimal():
                    continue
                byte_index = len(whole[:index].encode())
                location = layout.index_to_pos(byte_index)
                x, column = location.x / Pango.SCALE, location.width / Pango.SCALE
                delay = BEAT * min(2, sum(c.isdecimal() for c in whole[index + 1:field.end()])) / 2
                fraction = max(0, min(1, spring_progress(max(0, elapsed - delay), *SPRING_LANDING)))
                self.roll(snapshot, x, column, height, old, new, fraction, color)
                transparent = Pango.attr_foreground_alpha_new(0)
                transparent.start_index = byte_index
                transparent.end_index = byte_index + len(new.encode())
                attributes.insert(transparent)
        layout.set_attributes(attributes)
        snapshot.append_layout(layout, color)

    def roll(self, snapshot, x, width, height, old, new, fraction, color):
        snapshot.push_clip(Graphene.Rect().init(x, 0, width, height))
        for glyph, shift in ((old, -fraction), (new, 1 - fraction)):
            snapshot.save()
            snapshot.translate(Graphene.Point().init(x, shift * height))
            snapshot.append_layout(self.layout(glyph), color)
            snapshot.restore()
        snapshot.pop()
