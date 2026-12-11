"""Janela GTK do Baixador."""

from pathlib import Path
from urllib.parse import urlsplit

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from engine import MEGA_HOSTS, DownloadQueue, default_destination, engine_command, validate_url
from history import HISTORY_LIMIT, load_history, save_history
from metrics_view import MetricsView
from motion import LayeredLabel, SPRING_RESPONSE, fade_widget
from theme import COMPONENT, SPACE_1, SPACE_2, SPACE_3, SPACE_5, install_theme


APP_ID = "io.github.local.Baixador"
STATUS = {
    "queued": "Na fila",
    "running": "Baixando",
    "done": "Concluído",
    "failed": "Falhou",
    "canceled": "Cancelado",
}


def text_label(text="", style=None, *, ellipsize=False):
    label = Gtk.Label(label=text, xalign=0)
    if style:
        label.add_css_class(style)
    if ellipsize:
        label.set_ellipsize(Pango.EllipsizeMode.END)
    return label


def set_margins(widget, size):
    widget.set_margin_top(size)
    widget.set_margin_bottom(size)
    widget.set_margin_start(size)
    widget.set_margin_end(size)


def visible_url(url, source):
    base, separator, _ = url.partition("#")
    return base + separator + "••••••••" if source == "MEGA" and separator else url


def visible_detail(job):
    detail = job.detail
    if job.source != "MEGA":
        return detail
    parts = urlsplit(job.url)
    fragment = parts.fragment
    if not fragment:
        return detail
    detail = detail.replace(fragment, "••••••••")
    if parts.path == "/":
        key = fragment.split("!", 2)[-1].partition("!")[0].partition("?")[0]
    else:
        key = fragment.partition("/")[0]
    return detail.replace(key, "••••••••") if key else detail


def has_mega_fragment(value):
    value = value.strip()
    if "#" not in value:
        return False
    try:
        parsed = urlsplit(value if "://" in value else "https://" + value)
        return (parsed.hostname or "").removeprefix("www.") in MEGA_HOSTS
    except ValueError:
        return False


class DownloadRow(Gtk.ListBoxRow):
    def __init__(self, job, queue, remove):
        super().__init__(activatable=False, selectable=False)
        self.job = job
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
        body.set_margin_top(SPACE_2)
        body.set_margin_bottom(SPACE_2)
        body.set_margin_start(SPACE_1)
        body.set_margin_end(SPACE_1)
        self.set_child(body)

        line = Gtk.Box(spacing=SPACE_2)
        body.append(line)
        line.append(text_label(job.source, "baixador-source"))
        title = urlsplit(job.url).path.rstrip("/").rsplit("/", 1)[-1] or job.source
        name = text_label(title, "baixador-item-title", ellipsize=True)
        name.set_hexpand(True)
        line.append(name)
        self.status = LayeredLabel(label=STATUS[job.status])
        self.status.add_css_class("baixador-chip")
        self.status_style = ""
        line.append(self.status)

        visible_link = visible_url(job.url, job.source)
        self.link = text_label(visible_link, "baixador-muted", ellipsize=True)
        self.link.add_css_class("baixador-mono")
        self.link.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.link.set_tooltip_text(visible_link)
        self.link.set_selectable(True)
        body.append(self.link)

        self.progress = Gtk.ProgressBar()
        self.progress.set_margin_top(SPACE_2)
        self.progress.set_show_text(False)
        self.progress.update_property([Gtk.AccessibleProperty.LABEL], [f"Progresso de {title}"])
        self.progress.set_visible(False)
        body.append(self.progress)

        footer = Gtk.Box(spacing=SPACE_2, halign=Gtk.Align.END)
        footer.set_margin_top(SPACE_2)

        self.detail = text_label(style="baixador-detail", ellipsize=True)
        self.detail.set_hexpand(True)
        self.detail.set_selectable(True)
        self.detail.set_wrap(True)
        self.detail.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.detail.set_lines(2)
        feedback = Gtk.Box(spacing=SPACE_1)
        self.failure_icon = Gtk.Image.new_from_icon_name("dialog-error-symbolic")
        self.failure_icon.add_css_class("baixador-error")
        feedback.append(self.failure_icon)
        feedback.append(self.detail)
        self.metrics = MetricsView()
        self.metrics.set_hexpand(True)
        feedback.append(self.metrics)
        body.append(feedback)
        body.append(footer)

        self.cancel = Gtk.Button(label="Cancelar", halign=Gtk.Align.END)
        self.cancel.set_size_request(-1, COMPONENT["buttonSmall"]["height"])
        self.cancel.add_css_class("baixador-small")
        self.cancel.connect("clicked", lambda _: queue.cancel(job))
        footer.append(self.cancel)
        self.retry = Gtk.Button(label="Tentar novamente", halign=Gtk.Align.END)
        self.retry.set_size_request(-1, COMPONENT["buttonSmall"]["height"])
        self.retry.add_css_class("baixador-small")
        self.retry.connect("clicked", lambda _: queue.retry(job))
        footer.append(self.retry)
        self.remove = Gtk.Button(label="Remover da fila")
        self.remove.set_size_request(-1, COMPONENT["buttonSmall"]["height"])
        self.remove.add_css_class("baixador-small")
        self.remove.add_css_class("baixador-ghost")
        self.remove.connect("clicked", lambda _: remove(self))
        footer.append(self.remove)
        self.update()

    def update(self):
        state = self.job.status
        self.status.set_text(STATUS[state])
        if state != self.status_style:
            if self.status_style:
                self.status.remove_css_class(self.status_style)
            self.status.add_css_class(state)
            self.status_style = state
        detail = visible_detail(self.job)
        self.detail.set_label(detail)
        self.detail.set_tooltip_text(detail or None)
        self.metrics.set_message(detail if state == "running" else "")
        self.detail.set_visible(bool(detail) and not self.metrics.get_visible())
        self.failure_icon.set_visible(state == "failed")
        progress = self.job.progress
        show_progress = state == "running" and progress is not None
        self.progress.set_visible(show_progress)
        if show_progress:
            self.progress.set_fraction(max(0.0, min(1.0, progress)))
        self.cancel.set_visible(state in {"queued", "running"})
        self.retry.set_visible(state in {"failed", "canceled"})
        self.remove.set_visible(state in {"done", "failed", "canceled"})
        if state == "failed":
            self.detail.add_css_class("baixador-error")
        else:
            self.detail.remove_css_class("baixador-error")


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
        install_theme(display)

        dimensions = COMPONENT["window"]
        self.window = Gtk.ApplicationWindow(
            application=self, title="Baixador",
            default_width=dimensions["width"], default_height=dimensions["height"],
        )
        self.window.add_css_class("baixador-window")
        self.window.set_size_request(dimensions["minWidth"], dimensions["minHeight"])
        self.overlay = Gtk.Overlay()
        self.window.set_child(self.overlay)
        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.root.add_css_class("baixador-root")
        self.overlay.set_child(self.root)
        header_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        header_card.add_css_class("baixador-header")
        self.root.append(header_card)
        header = Gtk.Box(spacing=SPACE_2)
        header_card.append(header)

        logo = Gtk.Image.new_from_icon_name(APP_ID)
        logo.set_pixel_size(COMPONENT["appIcon"]["size"])
        logo.set_valign(Gtk.Align.CENTER)
        header.append(logo)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
        titles.set_valign(Gtk.Align.CENTER)
        titles.set_hexpand(True)
        titles.append(text_label("Baixador", "baixador-title"))
        subtitle = text_label("Um link por vez · salva na pasta escolhida", "baixador-muted")
        subtitle.set_wrap(True)
        titles.append(subtitle)
        header.append(titles)
        self.history_button = Gtk.Button(label="Histórico", valign=Gtk.Align.CENTER)
        self.history_button.set_size_request(-1, COMPONENT["buttonDefault"]["height"])
        self.history_button.connect("clicked", self.show_history)
        header.append(self.history_button)
        services = Gtk.Box(spacing=SPACE_2)
        for name in ("Bunkr", "EroMe", "Coomer", "MEGA"):
            services.append(text_label(name, "baixador-pill"))
        header_card.append(services)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_3)
        set_margins(page, SPACE_3)
        page.set_vexpand(True)
        page_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True,
            vexpand=True,
        )
        page_scroll.set_child(page)
        self.root.append(page_scroll)

        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_3)
        form.add_css_class("baixador-form")
        page.append(form)

        form_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        set_margins(form_content, SPACE_3)
        form.append(form_content)

        label = text_label("_Link do Bunkr, EroMe, Coomer ou MEGA", "baixador-label")
        label.set_use_underline(True)
        form_content.append(label)

        fields = Gtk.Box(spacing=SPACE_2)
        form_content.append(fields)
        self.entry = Gtk.Entry(placeholder_text="Cole o link aqui — Enter envia", hexpand=True)
        self.entry.set_size_request(-1, COMPONENT["urlInput"]["height"])
        self.entry.set_invisible_char("•")
        self.entry.set_input_purpose(Gtk.InputPurpose.URL)
        label.set_mnemonic_widget(self.entry)
        self.entry.connect("activate", self.add_download)
        self.entry.connect("changed", self.entry_changed)
        fields.append(self.entry)

        self.download = Gtk.Button(label="Baixar")
        self.download.add_css_class("suggested-action")
        self.download.set_size_request(88, COMPONENT["buttonSuggested"]["height"])
        self.download.connect("clicked", self.add_download)
        fields.append(self.download)

        self.error = text_label(style="baixador-error")
        self.error.set_accessible_role(Gtk.AccessibleRole.ALERT)
        self.error.set_wrap(True)
        self.error.set_visible(False)
        form_content.append(self.error)
        hint = text_label("A chave do MEGA fica oculta.", "baixador-muted")
        hint.set_wrap(True)
        form_content.append(hint)

        folder = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE,
            min_children_per_line=1, max_children_per_line=2,
            row_spacing=SPACE_2, column_spacing=SPACE_2,
        )
        folder.add_css_class("baixador-destination")
        folder.set_margin_top(SPACE_2)
        form_content.append(folder)
        destination = Gtk.Box(spacing=SPACE_2)
        destination.set_size_request(192, -1)
        destination.set_valign(Gtk.Align.CENTER)
        destination.set_hexpand(True)
        destination.append(text_label("Destino", "baixador-label"))
        self.path = LayeredLabel(ellipsize=True)
        self.path.add_css_class("baixador-path")
        self.path.add_css_class("baixador-mono")
        self.path.set_hexpand(True)
        destination.append(self.path)
        folder.append(self.destination_group(destination))
        self.update_path()

        actions = Gtk.Box(spacing=SPACE_2, halign=Gtk.Align.END)
        folder.append(self.destination_group(actions))
        select = Gtk.Button(label="Escolher pasta")
        select.set_size_request(-1, COMPONENT["buttonDefault"]["height"])
        select.connect("clicked", self.choose_folder)
        actions.append(select)
        folder_button = Gtk.Button(label="Abrir pasta")
        folder_button.set_size_request(-1, COMPONENT["buttonDefault"]["height"])
        folder_button.connect("clicked", self.open_folder)
        actions.append(folder_button)

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        section.add_css_class("baixador-queue")
        section.set_vexpand(True)
        page.append(section)
        section_header = Gtk.Box(spacing=SPACE_2)
        section_header.set_valign(Gtk.Align.CENTER)
        section.append(section_header)
        section_title = text_label("Fila de downloads", "baixador-heading")
        section_title.set_hexpand(True)
        section_header.append(section_title)
        self.queue_count = text_label("0 itens · um por vez", "baixador-muted")
        self.queue_count.add_css_class("baixador-number")
        self.queue_count.set_wrap(True)
        section_header.append(self.queue_count)

        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        section.append(self.stack)

        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        empty.set_halign(Gtk.Align.CENTER)
        empty.set_valign(Gtk.Align.CENTER)
        empty.set_margin_start(SPACE_5)
        empty.set_margin_end(SPACE_5)
        empty_icon = Gtk.Image.new_from_icon_name("folder-download-symbolic")
        empty_icon.set_pixel_size(32)
        empty_icon.add_css_class("baixador-muted")
        empty.append(empty_icon)
        empty_title = Gtk.Label(label="Fila vazia")
        empty_title.add_css_class("baixador-item-title")
        empty.append(empty_title)
        empty_hint = Gtk.Label(label="Cole um link para começar. O resultado e as opções de nova tentativa aparecem aqui.")
        empty_hint.set_wrap(True)
        empty_hint.set_max_width_chars(43)
        empty_hint.set_justify(Gtk.Justification.CENTER)
        empty_hint.add_css_class("baixador-muted")
        empty.append(empty_hint)
        self.stack.add_named(empty, "empty")

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.set_show_separators(False)
        scroller.set_child(self.list)
        self.stack.add_named(scroller, "downloads")
        self.stack.set_visible_child_name("empty")

        self.toast = text_label(style="baixador-toast")
        self.toast.set_halign(Gtk.Align.CENTER)
        self.toast.set_valign(Gtk.Align.END)
        self.toast.set_margin_bottom(SPACE_3)
        self.toast.set_can_target(False)
        self.toast.set_visible(False)
        self.toast_timer = 0
        self.overlay.add_overlay(self.toast)
        self.create_history_panel()
        self.window.present()
        self.entry.grab_focus()

    @staticmethod
    def destination_group(widget):
        child = Gtk.FlowBoxChild(focusable=False)
        child.set_child(widget)
        return child

    def create_history_panel(self):
        self.history_layer = Gtk.Overlay(visible=False)
        self.overlay.add_overlay(self.history_layer)
        scrim = Gtk.Button(focusable=False)
        scrim.add_css_class("baixador-scrim")
        scrim.update_property([Gtk.AccessibleProperty.LABEL], ["Fechar histórico"])
        scrim.connect("clicked", self.hide_history)
        self.history_layer.set_child(scrim)
        self.history_panel = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2, halign=Gtk.Align.END,
        )
        self.history_panel.set_size_request(COMPONENT["historyPanel"]["width"], -1)
        self.history_panel.add_css_class("baixador-panel")
        self.history_layer.add_overlay(self.history_panel)
        header = Gtk.Box(spacing=SPACE_2)
        title = text_label("Histórico", "baixador-heading")
        title.set_hexpand(True)
        header.append(title)
        self.history_close = Gtk.Button(label="Fechar")
        self.history_close.add_css_class("baixador-small")
        self.history_close.set_size_request(-1, COMPONENT["buttonSmall"]["height"])
        self.history_close.connect("clicked", self.hide_history)
        header.append(self.history_close)
        self.history_panel.append(header)
        note = text_label(f"Até {HISTORY_LIMIT} links · mais recentes primeiro", "baixador-muted")
        note.add_css_class("baixador-number")
        self.history_panel.append(note)
        self.history_hint = text_label(style="baixador-meta")
        self.history_hint.set_wrap(True)
        self.history_hint.set_max_width_chars(32)
        self.history_panel.append(self.history_hint)
        self.history_warning = text_label(style="baixador-error")
        self.history_warning.set_wrap(True)
        self.history_warning.set_max_width_chars(30)
        self.history_panel.append(self.history_warning)
        self.history_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vexpand=True,
        )
        self.history_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
        set_margins(self.history_list, SPACE_1)
        self.history_scroll.set_child(self.history_list)
        self.history_panel.append(self.history_scroll)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.history_key_pressed)
        self.history_layer.add_controller(keys)
        self.refresh_history_menu()

    def show_history(self, _button):
        if not self.history_layer.get_visible():
            self.history_layer.set_opacity(0)
        self.history_layer.set_visible(True)
        self.history_layer.set_sensitive(True)
        self.root.set_sensitive(False)
        self.history_close.grab_focus()
        fade_widget(self.history_layer, 1)

    def hide_history(self, _button=None):
        self.history_layer.set_sensitive(False)
        self.root.set_sensitive(True)
        self.history_button.grab_focus()
        fade_widget(self.history_layer, 0, finished=lambda: self.history_layer.set_visible(False))

    def history_key_pressed(self, _controller, keyval, _code, _modifiers):
        if keyval == Gdk.KEY_Escape:
            self.hide_history()
            return True
        return False

    def refresh_history_menu(self):
        while child := self.history_list.get_first_child():
            self.history_list.remove(child)
        for url, source in self.recent_links:
            link = visible_url(url, source)
            button = Gtk.Button()
            button.set_size_request(-1, COMPONENT["historyPanel"]["minItemHeight"])
            button.set_tooltip_text(link)
            button.update_property([Gtk.AccessibleProperty.LABEL], [f"Usar link do {source}: {link}"])
            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
            line = Gtk.Box(spacing=SPACE_2)
            line.append(text_label(source, "baixador-source"))
            title = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] or source
            line.append(text_label(title, "baixador-item-title", ellipsize=True))
            labels.append(line)
            address = text_label(link, "baixador-muted", ellipsize=True)
            address.add_css_class("baixador-mono")
            address.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            address.set_max_width_chars(30)
            labels.append(address)
            button.set_child(labels)
            button.connect("clicked", self.use_history_link, url)
            self.history_list.append(button)
        self.history_hint.set_text(
            "Selecione um link para preencher o campo. A chave do MEGA fica oculta." if self.recent_links
            else "Os links aparecem aqui após o download."
        )
        self.history_warning.set_text(self.history_error)
        self.history_warning.set_visible(bool(self.history_error))
        self.history_scroll.set_visible(bool(self.recent_links))

    def use_history_link(self, _button, url):
        self.hide_history()
        self.entry.set_text(url)
        self.entry.grab_focus()
        self.show_toast("Link preenchido.")

    def show_toast(self, message):
        if self.toast_timer:
            GLib.source_remove(self.toast_timer)
        self.toast.set_text(message)
        if not self.toast.get_visible():
            self.toast.set_opacity(0)
        self.toast.set_visible(True)
        fade_widget(self.toast, 1, SPRING_RESPONSE)
        self.toast_timer = GLib.timeout_add(2400, self.hide_toast)

    def hide_toast(self):
        fade_widget(self.toast, 0, SPRING_RESPONSE, finished=lambda: self.toast.set_visible(False))
        self.toast_timer = 0
        return GLib.SOURCE_REMOVE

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

    def entry_changed(self, entry):
        masked = has_mega_fragment(entry.get_text())
        entry.set_visibility(not masked)
        entry.set_input_purpose(Gtk.InputPurpose.PASSWORD if masked else Gtk.InputPurpose.URL)
        self.set_error("")

    def update_path(self):
        shown = str(self.destination)
        if self.destination.is_relative_to(Path.home()):
            shown = str(Path("~") / self.destination.relative_to(Path.home()))
        self.path.set_text(shown)
        self.path.set_tooltip_text(str(self.destination))

    def choose_folder(self, _button):
        picker = Gtk.Window(
            title="Escolher pasta", transient_for=self.window, modal=True,
            default_width=min(COMPONENT["folderDialog"]["width"], self.window.get_width() - SPACE_5),
            resizable=False,
        )
        picker.add_css_class("baixador-dialog")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_2)
        set_margins(body, SPACE_3)
        picker.set_child(body)
        body.append(text_label("Destino dos próximos downloads", "baixador-heading"))
        options = [(self.destination, "Pasta atual")]
        default = default_destination()
        if default != self.destination:
            options.append((default, "Pasta padrão"))
        buttons = []
        for path, name in options:
            radio = Gtk.CheckButton()
            radio.add_css_class("baixador-folder-option")
            radio.set_size_request(-1, COMPONENT["folderDialog"]["minItemHeight"])
            if buttons:
                radio.set_group(buttons[0][0])
            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACE_1)
            labels.append(text_label(name, "baixador-label"))
            address = text_label(str(path), "baixador-meta", ellipsize=True)
            address.add_css_class("baixador-mono")
            labels.append(address)
            radio.set_child(labels)
            radio.connect("toggled", self.update_folder_option)
            buttons.append((radio, path))
            body.append(radio)
        buttons[0][0].set_active(True)

        browse = Gtk.Button(label="Outra pasta…", halign=Gtk.Align.START)
        browse.set_size_request(-1, COMPONENT["buttonDefault"]["height"])
        browse.connect("clicked", self.browse_folder, picker)
        body.append(browse)
        actions = Gtk.Box(spacing=SPACE_2, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="Cancelar")
        cancel.connect("clicked", lambda _: picker.close())
        use = Gtk.Button(label="Usar esta pasta")
        use.connect("clicked", self.use_folder_option, picker, buttons)
        for button in (cancel, use):
            button.set_size_request(-1, COMPONENT["buttonDefault"]["height"])
            actions.append(button)
        body.append(actions)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _, key, *_rest: self.close_folder_with_escape(picker, key))
        picker.add_controller(keys)
        picker.set_opacity(0)
        picker.present()
        fade_widget(picker, 1)
        buttons[0][0].grab_focus()

    def update_folder_option(self, radio):
        if radio.get_active():
            radio.add_css_class("checked")
        else:
            radio.remove_css_class("checked")

    def close_folder_with_escape(self, picker, key):
        if key == Gdk.KEY_Escape:
            picker.close()
            return True
        return False

    def use_folder_option(self, _button, picker, buttons):
        path = next(path for radio, path in buttons if radio.get_active())
        picker.close()
        self.set_destination(path)

    def browse_folder(self, _button, picker):
        picker.close()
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
        self.set_destination(Path(path))

    def set_destination(self, path):
        self.destination = path
        self.update_path()
        self.set_error("")
        self.show_toast("Pasta de destino atualizada.")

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
            self.rows[key] = row = DownloadRow(job, self.queue, self.remove_row)
            self.list.prepend(row)
            self.update_queue_view()
        self.stack.set_visible_child_name("downloads")
        self.entry.set_text("")
        self.entry.grab_focus()

    def remove_row(self, row):
        if row.job.status in {"done", "failed", "canceled"}:
            self.rows.pop(id(row.job))
            self.list.remove(row)
            self.update_queue_view()
            self.entry.grab_focus()

    def update_queue_view(self):
        count = len(self.rows)
        label = "item" if count == 1 else "itens"
        self.queue_count.set_label(f"{count} {label} · um por vez")
        self.stack.set_visible_child_name("downloads" if count else "empty")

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
