"""Janela GTK do Baixador."""

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from engine import DownloadQueue, default_destination, engine_command, validate_url
from history import HISTORY_LIMIT, load_history, save_history


APP_ID = "io.github.local.Baixador"
SPACE_1, SPACE_2, SPACE_3, SPACE_4, SPACE_5, SPACE_6, SPACE_7 = 4, 8, 16, 24, 32, 48, 64
STATUS = {
    "queued": "Na fila",
    "running": "Baixando",
    "done": "Concluído",
    "failed": "Falhou",
    "canceled": "Cancelado",
}
STYLE = """
.baixador-title { font-size: 21pt; font-weight: 750; }
.baixador-heading { font-size: 12pt; font-weight: 700; }
.baixador-status { font-weight: 650; }
.baixador-form {
    background: alpha(@theme_fg_color, 0.045);
    border: 1px solid alpha(@theme_fg_color, 0.11);
    border-radius: 12px;
}
.baixador-queue {
    border: 1px solid alpha(@theme_fg_color, 0.14);
    border-radius: 12px;
}
.baixador-queue list { background: transparent; }
.baixador-error { color: @error_color; }
.baixador-detail { font-feature-settings: "tnum"; }
.baixador-empty-title { font-size: 12pt; font-weight: 650; }
.baixador-source { font-weight: 700; font-size: 11pt; }
"""


def text_label(text="", style=None, *, ellipsize=False):
    label = Gtk.Label(label=text, xalign=0)
    if style:
        label.add_css_class(style)
    if ellipsize:
        label.set_ellipsize(Pango.EllipsizeMode.END)
    return label


def visible_url(url, source):
    return url.partition("#")[0] if source == "MEGA" else url


class DownloadRow(Gtk.ListBoxRow):
    def __init__(self, job, queue):
        super().__init__(activatable=False, selectable=False)
        self.job = job
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
        body.set_margin_top(SPACE_3)
        body.set_margin_bottom(SPACE_3)
        body.set_margin_start(SPACE_3)
        body.set_margin_end(SPACE_3)
        self.set_child(body)

        line = Gtk.Box(spacing=SPACE_2)
        body.append(line)
        source = text_label(job.source, "baixador-source")
        source.set_hexpand(True)
        line.append(source)

        self.status = text_label(style="baixador-status")
        line.append(self.status)

        visible_link = visible_url(job.url, job.source)
        self.link = text_label(visible_link, "dim-label", ellipsize=True)
        self.link.set_tooltip_text(visible_link)
        self.link.set_selectable(True)
        body.append(self.link)

        self.progress = Gtk.ProgressBar()
        self.progress.set_margin_top(SPACE_2)
        self.progress.set_show_text(False)
        self.progress.update_property([Gtk.AccessibleProperty.LABEL], ["Progresso da transferência"])
        self.progress.set_visible(False)
        body.append(self.progress)

        footer = Gtk.Box(spacing=SPACE_2)
        footer.set_margin_top(SPACE_2)
        body.append(footer)

        self.detail = text_label(style="baixador-detail", ellipsize=True)
        self.detail.set_hexpand(True)
        self.detail.set_selectable(True)
        self.detail.set_wrap(True)
        self.detail.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.detail.set_lines(2)
        footer.append(self.detail)

        self.cancel = Gtk.Button(label="Cancelar", halign=Gtk.Align.END)
        self.cancel.set_size_request(-1, 40)
        self.cancel.connect("clicked", lambda _: queue.cancel(job))
        footer.append(self.cancel)
        self.retry = Gtk.Button(label="Tentar novamente", halign=Gtk.Align.END)
        self.retry.set_size_request(-1, 40)
        self.retry.connect("clicked", lambda _: queue.retry(job))
        footer.append(self.retry)
        self.update()

    def update(self):
        state = self.job.status
        self.status.set_label(STATUS[state])
        self.detail.set_label(self.job.detail)
        self.detail.set_tooltip_text(self.job.detail or None)
        self.detail.set_visible(bool(self.job.detail))
        progress = self.job.progress
        show_progress = state == "running" and progress is not None
        self.progress.set_visible(show_progress)
        if show_progress:
            self.progress.set_fraction(max(0.0, min(1.0, progress)))
        self.cancel.set_visible(state in {"queued", "running"})
        self.retry.set_visible(state in {"failed", "canceled"})
        if state == "failed":
            self.status.add_css_class("baixador-error")
        else:
            self.status.remove_css_class("baixador-error")


class Baixador(Gtk.Application):
    def __init__(self, command=None, destination=None, history_path=None):
        super().__init__(application_id=APP_ID)
        self.destination = destination if destination is not None else default_destination()
        self.queue = DownloadQueue(self.receive_update, command=command)
        self.test_command = command is not None
        self.history_path = history_path
        if history_path is None and not self.test_command:
            self.history_path = Path(GLib.get_user_state_dir()) / "baixador" / "historico.json"
        self.recent_links = []
        self.history_error = ""
        self.history_readable = True
        if self.history_path is not None:
            try:
                self.recent_links = load_history(self.history_path)
            except (OSError, ValueError):
                self.history_readable = False
                self.history_error = "Não foi possível abrir o histórico salvo."
        self.rows = {}
        self.window = None

    def do_activate(self):
        if self.window:
            self.window.present()
            return

        display = Gdk.Display.get_default()
        icon_theme = Gtk.IconTheme.get_for_display(display)
        icon_theme.add_search_path(str(Path(__file__).resolve().parent / "assets"))
        Gtk.Window.set_default_icon_name(APP_ID)
        css = Gtk.CssProvider()
        css.load_from_string(STYLE)
        Gtk.StyleContext.add_provider_for_display(
            display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        self.window = Gtk.ApplicationWindow(
            application=self, title="Baixador", default_width=720, default_height=640
        )
        self.window.set_size_request(380, 500)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_4)
        page.set_margin_top(SPACE_4)
        page.set_margin_bottom(SPACE_4)
        page.set_margin_start(SPACE_4)
        page.set_margin_end(SPACE_4)
        self.window.set_child(page)

        header = Gtk.Box(spacing=SPACE_3)
        header.set_valign(Gtk.Align.CENTER)
        page.append(header)

        logo = Gtk.Image.new_from_icon_name(APP_ID)
        logo.set_pixel_size(48)
        logo.set_valign(Gtk.Align.CENTER)
        header.append(logo)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
        titles.set_valign(Gtk.Align.CENTER)
        titles.set_hexpand(True)
        titles.append(text_label("Baixador", "baixador-title"))
        services = text_label("Bunkr, EroMe, Coomer e MEGA", "dim-label")
        services.set_wrap(True)
        titles.append(services)
        header.append(titles)
        header.append(self.create_history_menu())

        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_3)
        form.add_css_class("baixador-form")
        form.set_margin_top(SPACE_1)
        form.set_margin_start(0)
        form.set_margin_end(0)
        form.set_margin_bottom(0)
        page.append(form)

        form_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        form_content.set_margin_top(SPACE_3)
        form_content.set_margin_bottom(SPACE_3)
        form_content.set_margin_start(SPACE_3)
        form_content.set_margin_end(SPACE_3)
        form.append(form_content)

        label = text_label("_Link para baixar", "baixador-heading")
        label.set_use_underline(True)
        form_content.append(label)

        fields = Gtk.Box(spacing=SPACE_2)
        form_content.append(fields)
        self.entry = Gtk.Entry(placeholder_text="Cole o link aqui", hexpand=True)
        self.entry.set_size_request(-1, 44)
        self.entry.set_input_purpose(Gtk.InputPurpose.URL)
        label.set_mnemonic_widget(self.entry)
        self.entry.connect("activate", self.add_download)
        self.entry.connect("changed", lambda _: self.set_error(""))
        fields.append(self.entry)

        self.download = Gtk.Button(label="Baixar")
        self.download.add_css_class("suggested-action")
        self.download.set_size_request(88, 44)
        self.download.connect("clicked", self.add_download)
        fields.append(self.download)

        self.error = text_label(style="baixador-error")
        self.error.set_wrap(True)
        self.error.set_visible(False)
        form_content.append(self.error)

        folder = Gtk.Box(spacing=SPACE_2)
        folder.set_margin_top(SPACE_2)
        folder.set_valign(Gtk.Align.CENTER)
        form_content.append(folder)
        folder_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
        folder_info.set_hexpand(True)
        folder_info.set_valign(Gtk.Align.CENTER)
        folder.append(folder_info)
        folder_info.append(text_label("Salvar em", "baixador-status"))
        self.path = text_label(style="dim-label", ellipsize=True)
        folder_info.append(self.path)
        self.update_path()

        select = Gtk.Button(label="Escolher pasta")
        select.set_size_request(-1, 40)
        select.set_valign(Gtk.Align.CENTER)
        select.connect("clicked", self.choose_folder)
        folder.append(select)

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        section.set_vexpand(True)
        page.append(section)
        section_header = Gtk.Box(spacing=SPACE_2)
        section_header.set_valign(Gtk.Align.CENTER)
        section.append(section_header)
        section_title = text_label("Fila de downloads", "baixador-heading")
        section_title.set_hexpand(True)
        section_header.append(section_title)

        folder_button = Gtk.Button(label="Abrir pasta")
        folder_button.set_size_request(-1, 40)
        folder_button.connect("clicked", self.open_folder)
        section_header.append(folder_button)

        self.stack = Gtk.Stack()
        self.stack.add_css_class("baixador-queue")
        self.stack.set_vexpand(True)
        section.append(self.stack)

        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        empty.set_halign(Gtk.Align.CENTER)
        empty.set_valign(Gtk.Align.CENTER)
        empty.set_margin_start(SPACE_3)
        empty.set_margin_end(SPACE_3)
        empty_icon = Gtk.Image.new_from_icon_name("folder-download-symbolic")
        empty_icon.set_pixel_size(32)
        empty_icon.add_css_class("dim-label")
        empty.append(empty_icon)
        empty_title = Gtk.Label(label="Nenhum download ainda")
        empty_title.add_css_class("baixador-empty-title")
        empty.append(empty_title)
        empty_hint = Gtk.Label(label="Cole um link acima para começar.")
        empty_hint.set_wrap(True)
        empty_hint.set_justify(Gtk.Justification.CENTER)
        empty_hint.add_css_class("dim-label")
        empty.append(empty_hint)
        self.stack.add_named(empty, "empty")

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.set_show_separators(True)
        scroller.set_child(self.list)
        self.stack.add_named(scroller, "downloads")
        self.stack.set_visible_child_name("empty")

        self.window.present()
        self.entry.grab_focus()

    def create_history_menu(self):
        menu = Gtk.MenuButton(label="Histórico", valign=Gtk.Align.CENTER)
        menu.set_size_request(-1, 40)
        self.history_popover = Gtk.Popover()
        menu.set_popover(self.history_popover)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        content.set_margin_top(SPACE_3)
        content.set_margin_bottom(SPACE_3)
        content.set_margin_start(SPACE_3)
        content.set_margin_end(SPACE_3)
        self.history_popover.set_child(content)
        content.append(text_label("Links baixados", "baixador-heading"))
        self.history_hint = text_label()
        self.history_hint.set_wrap(True)
        self.history_hint.set_max_width_chars(30)
        content.append(self.history_hint)
        self.history_warning = text_label(style="baixador-error")
        self.history_warning.set_wrap(True)
        self.history_warning.set_max_width_chars(30)
        content.append(self.history_warning)
        self.history_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            max_content_height=320,
            propagate_natural_height=True,
        )
        self.history_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
        self.history_scroll.set_child(self.history_list)
        content.append(self.history_scroll)
        self.refresh_history_menu()
        return menu

    def refresh_history_menu(self):
        while child := self.history_list.get_first_child():
            self.history_list.remove(child)
        for url, source in self.recent_links:
            link = visible_url(url, source)
            button = Gtk.Button()
            button.set_size_request(-1, 44)
            button.set_tooltip_text(link)
            button.update_property([Gtk.AccessibleProperty.LABEL], [f"Usar link do {source}: {link}"])
            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
            labels.append(text_label(source, "baixador-source"))
            address = text_label(link, "dim-label", ellipsize=True)
            address.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            address.set_max_width_chars(30)
            labels.append(address)
            button.set_child(labels)
            button.connect("clicked", self.use_history_link, url)
            self.history_list.append(button)
        self.history_hint.set_text(
            "Selecione um link para preencher o campo." if self.recent_links
            else "Os links aparecem aqui após o download."
        )
        self.history_warning.set_text(self.history_error)
        self.history_warning.set_visible(bool(self.history_error))
        self.history_scroll.set_visible(bool(self.recent_links))

    def use_history_link(self, _button, url):
        self.history_popover.popdown()
        self.entry.set_text(url)
        self.entry.grab_focus()

    def record_history(self, job):
        item = (job.url, job.source)
        if self.recent_links and self.recent_links[0] == item and not self.history_error:
            return
        others = [entry for entry in self.recent_links if entry[0] != job.url]
        self.recent_links = [item, *others[:HISTORY_LIMIT - 1]]
        if self.history_path is not None and self.history_readable:
            try:
                save_history(self.history_path, self.recent_links)
                self.history_error = ""
            except OSError:
                self.history_error = "Não foi possível salvar o histórico. Os links ficam disponíveis nesta sessão."
        self.refresh_history_menu()

    def set_error(self, message):
        self.error.set_label(message)
        self.error.set_visible(bool(message))

    def update_path(self):
        shown = str(self.destination)
        if self.destination.is_relative_to(Path.home()):
            shown = str(Path("~") / self.destination.relative_to(Path.home()))
        self.path.set_label(shown)
        self.path.set_tooltip_text(str(self.destination))

    def choose_folder(self, _button):
        dialog = Gtk.FileDialog(title="Escolher pasta dos downloads", modal=True)
        if self.destination.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(self.destination)))
        dialog.select_folder(self.window, None, self.folder_selected)

    def folder_selected(self, dialog, result):
        try:
            selected = dialog.select_folder_finish(result)
        except GLib.Error as error:
            if not error.matches(Gtk.DialogError.quark(), Gtk.DialogError.DISMISSED):
                self.set_error("Não foi possível escolher a pasta.")
            return
        path = selected.get_path()
        if path is None:
            self.set_error("Escolha uma pasta local.")
            return
        self.destination = Path(path)
        self.update_path()
        self.set_error("")

    def open_folder(self, _button):
        try:
            self.destination.mkdir(parents=True, exist_ok=True)
            launcher = Gtk.FileLauncher(file=Gio.File.new_for_path(str(self.destination)))
            launcher.launch(self.window, None, self.folder_opened)
        except OSError as error:
            self.set_error(f"Não foi possível criar a pasta. {error.strerror}.")

    def folder_opened(self, launcher, result):
        try:
            launcher.launch_finish(result)
        except GLib.Error:
            self.set_error("Não foi possível abrir a pasta no gerenciador de arquivos.")

    def add_download(self, _widget):
        try:
            url, source = validate_url(self.entry.get_text())
            if not self.test_command:
                engine_command(source)
            job = self.queue.add(url, source, self.destination)
        except (ValueError, OSError) as error:
            self.set_error(str(error))
            self.entry.grab_focus()
            return
        key = id(job)
        if key not in self.rows:
            self.rows[key] = row = DownloadRow(job, self.queue)
            self.list.prepend(row)
        self.stack.set_visible_child_name("downloads")
        self.entry.set_text("")
        self.entry.grab_focus()

    def receive_update(self, job):
        GLib.idle_add(self.update_row, job)

    def update_row(self, job):
        row = self.rows.get(id(job))
        if row:
            row.update()
            if job.status == "done":
                self.record_history(job)
        return GLib.SOURCE_REMOVE

    def do_shutdown(self):
        self.queue.close()
        Gtk.Application.do_shutdown(self)


if __name__ == "__main__":
    raise SystemExit(Baixador().run())
