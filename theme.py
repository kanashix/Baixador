"""GTK styles generated from the Baixador design tokens."""

import json
from pathlib import Path
from string import Template

from gi.repository import Gtk


DIRECTORY = Path(__file__).resolve().parent
TOKENS = json.loads((DIRECTORY / "tokens.json").read_text(encoding="utf-8"))
SPACE_1, SPACE_2, SPACE_3, SPACE_4, SPACE_5, SPACE_6, SPACE_7 = TOKENS["spacing"]["scale"]
COMPONENT = TOKENS["components"]


def stylesheet(dark):
    palette = TOKENS["color"]["dark" if dark else "light"]
    colors = "\n".join(
        f"@define-color bx_{name} {color};" for name, color in palette.items() if name != "note"
    )
    values = {name: f"{value}px" for name, value in TOKENS["radius"].items() if isinstance(value, int)}
    values["badgeRadius"] = values["serviceBadge"]
    for name, spec in TOKENS["typography"]["sizes"].items():
        values[name] = f"font-size: {spec['size']}px; font-weight: {spec['weight']};"
    for index, value in enumerate(TOKENS["spacing"]["scale"], start=1):
        values[f"s{index}"] = f"{value}px"
    values["focusWidth"] = str(COMPONENT["focusRing"]["width"]) + "px"
    values["focusOffset"] = str(COMPONENT["focusRing"]["offset"]) + "px"
    return colors + "\n" + Template((DIRECTORY / "theme.css").read_text()).substitute(values)


def install_theme(display):
    settings = Gtk.Settings.get_for_display(display)
    provider = Gtk.CssProvider()

    def refresh(*_):
        preference = settings.props.gtk_application_prefer_dark_theme
        theme_name = settings.props.gtk_theme_name or ""
        scheme = settings.get_property("gtk-interface-color-scheme") if settings.find_property("gtk-interface-color-scheme") else None
        scheme_name = getattr(scheme, "value_nick", "")
        dark = (scheme_name == "dark" if scheme_name in {"dark", "light"}
                else preference or "dark" in theme_name.casefold())
        provider.load_from_string(stylesheet(dark))

    for name in ("gtk-application-prefer-dark-theme", "gtk-theme-name", "gtk-interface-color-scheme"):
        if settings.find_property(name):
            settings.connect("notify::" + name, refresh)
    refresh()
    Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
