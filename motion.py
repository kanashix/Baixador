"""Tempo e animações da interface GTK do Baixador.

Os quadros são amostrados a partir do instante de início da transição; nenhum
progresso é acumulado de um callback para o seguinte.
"""

from __future__ import annotations

import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango


SPRING_RESPONSE = (520.0, 30.0)
SPRING_LANDING = (90.0, 15.0)
SPRING_PANEL = (120.0, 24.0)


def spring_progress(elapsed, stiffness, damping, reduced_motion=False):
    """Retorna a resposta unitária analítica de uma mola amortecida.

    ``stiffness`` assume massa unitária; ``damping`` é o coeficiente viscoso.
    A função é pura e pode ser chamada em qualquer ordem temporal para
    reproduzir exatamente o mesmo quadro.
    """
    elapsed = float(elapsed)
    stiffness = float(stiffness)
    damping = float(damping)
    if not all(math.isfinite(value) for value in (elapsed, stiffness, damping)):
        raise ValueError("elapsed, stiffness e damping precisam ser finitos")
    if stiffness <= 0 or damping < 0:
        raise ValueError("stiffness deve ser positivo e damping não pode ser negativo")
    if reduced_motion:
        return 1.0
    if elapsed <= 0:
        return 0.0

    natural_frequency = math.sqrt(stiffness)
    decay = damping / 2.0
    discriminant = decay * decay - natural_frequency * natural_frequency

    if math.isclose(discriminant, 0.0, rel_tol=1e-12, abs_tol=1e-12):
        remainder = (1.0 + decay * elapsed) * math.exp(-decay * elapsed)
    elif discriminant < 0:
        damped_frequency = math.sqrt(-discriminant)
        remainder = math.exp(-decay * elapsed) * (
            math.cos(damped_frequency * elapsed)
            + (decay / damped_frequency) * math.sin(damped_frequency * elapsed)
        )
    else:
        root = math.sqrt(discriminant)
        fast_root = -decay + root
        slow_root = -decay - root
        remainder = (
            fast_root * math.exp(slow_root * elapsed)
            - slow_root * math.exp(fast_root * elapsed)
        ) / (fast_root - slow_root)
    return 1.0 - remainder


def spring_value(start, end, elapsed, stiffness, damping, reduced_motion=False):
    """Interpolates a scalar with the analytic spring response."""
    progress = spring_progress(elapsed, stiffness, damping, reduced_motion)
    return float(start) + (float(end) - float(start)) * progress


def _animations_enabled(widget):
    """Read GTK's desktop motion preference, with a safe pre-display fallback."""
    try:
        display = widget.get_display()
        settings = Gtk.Settings.get_for_display(display) if display else Gtk.Settings.get_default()
    except (TypeError, RuntimeError):
        settings = None
    if settings is None:
        return True
    prop = settings.find_property("gtk-enable-animations")
    return bool(settings.get_property("gtk-enable-animations")) if prop else True


def _settling_time(damping):
    # Seven decay time constants leave less than 0.1% of the transient.
    if damping <= 0:
        return 2.0
    return max(0.5, min(2.0, 14.0 / damping))


class LayeredLabel(Gtk.Overlay):
    """Gtk label that crossfades text in two stacked layers.

    ``get_label()`` returns the newest text immediately, including while the
    prior label is still fading out. Set ``reduced_motion=True`` to force the
    immediate path, or leave it unset to follow GTK's system preference.
    """

    def __init__(self, label="", *, reduced_motion=None, ellipsize=False, **kwargs):
        super().__init__(**kwargs)
        self._reduced_motion_override = reduced_motion
        self._css_classes = set()
        self._ellipsize = Pango.EllipsizeMode.NONE
        self.set_child(Gtk.Box())
        self._current = Gtk.Label(label=label, xalign=0)
        self._prepare_layer(self._current)
        self.add_overlay(self._current)
        self.set_measure_overlay(self._current, True)
        self._layers = [self._current]
        self._animation = None
        self._tick_id = 0
        self.set_ellipsize(ellipsize)
        self.update_property([Gtk.AccessibleProperty.LABEL], [label])

    def get_label(self):
        return self._current.get_label()

    def set_text(self, text):
        text = str(text)
        if text == self.get_label():
            return
        self._stop_tick()

        reduced = self._is_reduced_motion()
        if reduced:
            for old in self._layers:
                if old is not self._current:
                    self.remove_overlay(old)
            self._current.set_label(text)
            self._current.set_opacity(1.0)
            self._layers = [self._current]
            self._animation = None
            self.update_property([Gtk.AccessibleProperty.LABEL], [text])
            return

        starts = [(layer, layer.get_opacity()) for layer in self._layers]
        incoming = Gtk.Label(label=text, xalign=0)
        self._prepare_layer(incoming)
        incoming.set_opacity(0.0)
        self.add_overlay(incoming)
        self.set_measure_overlay(incoming, True)
        for old, _opacity in starts:
            self._set_accessible_hidden(old, True)
        self._set_accessible_hidden(incoming, False)
        self._current = incoming
        self._layers.append(incoming)
        self._animation = {
            "started": None,
            "duration": _settling_time(SPRING_RESPONSE[1]),
            "starts": starts,
            "incoming": incoming,
        }
        self.update_property([Gtk.AccessibleProperty.LABEL], [text])
        self._tick_id = self.add_tick_callback(self._on_frame)

    def _prepare_layer(self, layer):
        layer.set_hexpand(True)
        layer.set_halign(Gtk.Align.FILL)
        layer.set_valign(Gtk.Align.CENTER)
        layer.set_ellipsize(self._ellipsize)
        for css_class in self._css_classes:
            layer.add_css_class(css_class)

    @staticmethod
    def _set_accessible_hidden(layer, hidden):
        layer.update_state([Gtk.AccessibleState.HIDDEN], [hidden])

    def set_ellipsize(self, mode):
        if isinstance(mode, bool):
            mode = Pango.EllipsizeMode.END if mode else Pango.EllipsizeMode.NONE
        self._ellipsize = mode
        for layer in getattr(self, "_layers", ()):
            layer.set_ellipsize(mode)

    def add_css_class(self, css_class):
        super().add_css_class(css_class)
        self._css_classes.add(css_class)
        for layer in getattr(self, "_layers", ()):
            layer.add_css_class(css_class)

    def remove_css_class(self, css_class):
        super().remove_css_class(css_class)
        self._css_classes.discard(css_class)
        for layer in getattr(self, "_layers", ()):
            layer.remove_css_class(css_class)

    def _is_reduced_motion(self):
        if self._reduced_motion_override is not None:
            return bool(self._reduced_motion_override)
        return not _animations_enabled(self)

    def _render_at(self, elapsed):
        """Render one deterministic frame for the active transition."""
        animation = self._animation
        if animation is None:
            return False
        stiffness, damping = SPRING_RESPONSE
        progress = spring_progress(elapsed, stiffness, damping)
        progress = min(1.0, max(0.0, progress))
        for layer, opacity in animation["starts"]:
            if layer.get_parent() is not None:
                layer.set_opacity(opacity * (1.0 - progress))
        animation["incoming"].set_opacity(progress)
        return elapsed >= animation["duration"]

    def _on_frame(self, _widget, frame_clock):
        animation = self._animation
        if animation is None:
            self._tick_id = 0
            return False
        if self._is_reduced_motion():
            self._tick_id = 0
            self._finish_animation(stop_tick=False)
            return False

        frame_time = frame_clock.get_frame_time() / 1_000_000.0
        if animation["started"] is None:
            animation["started"] = frame_time
        elapsed = max(0.0, frame_time - animation["started"])
        if self._render_at(elapsed):
            self._tick_id = 0
            self._finish_animation(stop_tick=False)
            return False
        return True

    def _stop_tick(self):
        if self._tick_id:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = 0

    def _finish_animation(self, *, stop_tick=True):
        if stop_tick:
            self._stop_tick()
        current = self._current
        for layer in tuple(self._layers):
            if layer is not current:
                self.remove_overlay(layer)
        current.set_opacity(1.0)
        self._layers = [current]
        self._animation = None


def fade_widget(widget, target, spring=SPRING_PANEL, finished=None, *, reduced_motion=None):
    """Fades one widget with a spring sampled from its frame clock.

    Starting a new fade interrupts the previous one at its current opacity.
    ``finished``, when supplied, is called once after the target is reached.
    """
    target = min(1.0, max(0.0, float(target)))
    stiffness, damping = map(float, spring)
    if stiffness <= 0 or damping < 0:
        raise ValueError("stiffness deve ser positivo e damping não pode ser negativo")

    prior = getattr(widget, "_baixador_fade", None)
    if prior is not None:
        widget.remove_tick_callback(prior["tick_id"])
        widget._baixador_fade = None

    start = widget.get_opacity()
    is_reduced = (not _animations_enabled(widget)) if reduced_motion is None else reduced_motion
    if is_reduced or math.isclose(start, target, abs_tol=1e-6):
        widget.set_opacity(target)
        widget.update_state([Gtk.AccessibleState.HIDDEN], [target <= 0.0])
        if finished is not None:
            finished()
        return 0

    widget.update_state([Gtk.AccessibleState.HIDDEN], [False])
    state = {"started": None, "tick_id": 0}
    widget._baixador_fade = state

    def on_frame(_widget, frame_clock):
        if widget._baixador_fade is not state:
            return False
        if reduced_motion is None and not _animations_enabled(widget):
            progress = 1.0
            elapsed = _settling_time(damping)
        else:
            frame_time = frame_clock.get_frame_time() / 1_000_000.0
            if state["started"] is None:
                state["started"] = frame_time
            elapsed = max(0.0, frame_time - state["started"])
            progress = spring_progress(elapsed, stiffness, damping)
        widget.set_opacity(min(1.0, max(0.0, start + (target - start) * progress)))
        done = elapsed >= _settling_time(damping)
        if done:
            widget.set_opacity(target)
            widget.update_state([Gtk.AccessibleState.HIDDEN], [target <= 0.0])
            widget._baixador_fade = None
            state["tick_id"] = 0
            if finished is not None:
                finished()
            return False
        return True

    state["tick_id"] = widget.add_tick_callback(on_frame)
    return state["tick_id"]
