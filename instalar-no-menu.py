#!/usr/bin/env python3
"""Instala o lançador e o ícone no menu do usuário."""

from pathlib import Path
import shutil

from gi.repository import GLib


def main():
    app_id = "io.github.local.Baixador"
    project = Path(__file__).resolve().parent
    data = Path(GLib.get_user_data_dir())
    desktop_file = data / "applications" / f"{app_id}.desktop"
    icon = data / "icons" / "hicolor" / "scalable" / "apps" / f"{app_id}.svg"

    entry = GLib.KeyFile()
    for key, value in {
        "Type": "Application",
        "Name": "Baixador",
        "Comment": "Gerenciador de downloads",
        "Exec": "bash ./abrir.sh",
        "Path": str(project),
        "Icon": app_id,
        "StartupWMClass": app_id,
    }.items():
        entry.set_string("Desktop Entry", key, value)
    entry.set_string_list("Desktop Entry", "Categories", ["Network", "FileTransfer"])
    entry.set_boolean("Desktop Entry", "Terminal", False)
    entry.set_boolean("Desktop Entry", "StartupNotify", True)

    icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(project / "assets" / icon.name, icon)
    desktop_file.parent.mkdir(parents=True, exist_ok=True)
    entry.save_to_file(str(desktop_file))
    print(f"Baixador adicionado ao menu em {desktop_file}")


if __name__ == "__main__":
    main()
