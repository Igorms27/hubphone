#!/usr/bin/env python3
"""Galaxy Desktop Hub - Interface GTK4 (Linux) usando adb_core."""

import os
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import adb_core  # noqa: E402
import qr_code  # noqa: E402

CSS = """
window.hub, window.hub > *, .hub-root, window.modal-win, .modal-root {
    background-color: #18181b;
    color: #f4f4f5;
}
window.hub, window.modal-win { opacity: 1; }
.hub-root { padding: 22px; }
.modal-root { padding: 20px; }
.title { font-size: 21px; font-weight: bold; color: #ffffff; }
.subtitle { font-size: 12px; color: #a1a1aa; }
.section-title { font-size: 13px; font-weight: bold; color: #f4f4f5; }
.opts-header { font-size: 10px; font-weight: bold; color: #71717a; letter-spacing: 0.8px; }
.field-label { font-size: 11px; font-weight: 600; color: #d4d4d8; }
.field-hint { font-size: 10px; color: #71717a; }
.card {
    background: #27272a;
    border: 1px solid #333338;
    border-radius: 12px;
    padding: 14px 16px;
}
.opts-card {
    background: #202024;
    border: 1px solid #2e2e33;
    border-radius: 12px;
    padding: 12px 14px;
}
.warn-banner {
    background: #3b2506;
    border: 1px solid #b45309;
    border-radius: 10px;
    padding: 10px 12px;
    color: #fde68a;
    font-size: 11px;
}
.qr-frame {
    background: #ffffff;
    border-radius: 14px;
    padding: 10px;
}
expander > title { color: #d4d4d8; font-size: 12px; font-weight: 600; }
.conn { font-size: 13px; font-weight: bold; }
.details { font-size: 11px; color: #a1a1aa; }
.conn-wait { color: #38bdf8; }
.conn-ok { color: #4ade80; }
.conn-warn { color: #fbbf24; }
.conn-off { color: #f87171; }
button.act {
    border-radius: 10px;
    border: none;
    color: #ffffff;
    font-weight: 600;
    background-image: none;
    box-shadow: none;
    padding: 8px 14px;
}
button.act:hover { opacity: 0.90; }
button.act:active { opacity: 0.76; }
button.act:disabled { opacity: 0.50; }
.blue { background-color: #2563eb; }
.green { background-color: #059669; }
.gray { background-color: #3f3f46; }
.amber { background-color: #b45309; }
.red { background-color: #dc2626; }
.btn-icon { font-size: 22px; }
.btn-title { font-size: 15px; font-weight: bold; }
.btn-sub { font-size: 11px; color: #dbeafe; }
.green .btn-sub { color: #d1fae5; }
checkbutton { color: #e4e4e7; font-size: 12px; }
entry, passwordentry {
    background-color: #27272a;
    color: #f4f4f5;
    border: 1px solid #3f3f46;
    border-radius: 8px;
    min-height: 34px;
    padding: 2px 10px;
}
dropdown > button {
    background-color: #27272a;
    background-image: none;
    color: #f4f4f5;
    border: 1px solid #3f3f46;
    border-radius: 8px;
    min-height: 34px;
}
.tip { font-size: 11px; color: #38bdf8; }
.status { font-size: 11px; color: #a1a1aa; }
"""


class Hub(Gtk.ApplicationWindow):
    def __init__(self, app, auto_refresh=True):
        super().__init__(application=app, title="Galaxy Desktop Hub (Portable)")
        self.set_default_size(450, -1)
        self.set_resizable(False)
        self.add_css_class("hub")

        self.config = adb_core.load_config()
        self.adb_bin = adb_core.find_adb()
        self.scrcpy_bin = adb_core.find_scrcpy()
        self.busy = False
        self._loading = True

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, css_classes=["hub-root"])
        root.set_hexpand(True)
        self.set_child(root)

        # Header
        header = Gtk.Box(spacing=10)
        header.set_margin_bottom(14)
        header_texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        self.lbl_title = self._label("Galaxy Desktop Hub", "title")
        sub = self._label("Central de Controle sem Fio e USB", "subtitle")
        header_texts.append(self.lbl_title)
        header_texts.append(sub)
        header.append(header_texts)

        self.btn_help = Gtk.Button(
            label="?",
            css_classes=["act", "gray"],
            tooltip_text="Como preparar o celular (passo a passo)",
        )
        self.btn_help.set_size_request(38, 38)
        self.btn_help.set_valign(Gtk.Align.CENTER)
        self.btn_help.connect("clicked", lambda *_: self.open_help_modal())
        header.append(self.btn_help)

        self.btn_settings = Gtk.Button(label="⚙", css_classes=["act", "gray"], tooltip_text="Configurações")
        self.btn_settings.set_size_request(38, 38)
        self.btn_settings.set_valign(Gtk.Align.CENTER)
        self.btn_settings.connect("clicked", lambda *_: self.open_settings_modal())
        header.append(self.btn_settings)
        root.append(header)

        # Status Card
        card = Gtk.Box(spacing=10, css_classes=["card"])
        card.set_margin_bottom(14)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True, valign=Gtk.Align.CENTER)
        self.txt_conn = self._label("● Detectando conexão...", "conn", "conn-wait")
        self.txt_details = self._label("Aguarde...", "details")
        info.append(self.txt_conn)
        info.append(self.txt_details)
        card.append(info)

        self.btn_refresh = Gtk.Button(label="↻", css_classes=["act", "gray"], tooltip_text="Atualizar Status")
        self.btn_refresh.set_size_request(36, 36)
        self.btn_refresh.set_valign(Gtk.Align.CENTER)
        self.btn_refresh.connect("clicked", lambda *_: self.refresh("Status atualizado!"))
        card.append(self.btn_refresh)
        root.append(card)

        # Main Action Buttons
        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.btn_dex, self.lbl_dex_sub = self._big_button(
            "🖥",
            "Modo Desktop (DeX)",
            self._dex_subtitle(),
            "blue",
            lambda *_: self.launch("dex"),
        )
        actions.append(self.btn_dex)

        self.btn_mirror, _ = self._big_button(
            "📱",
            "Espelhar Tela",
            "Espelhamento direto na resolução nativa do celular",
            "green",
            lambda *_: self.launch("mirror"),
        )
        actions.append(self.btn_mirror)

        # Secondary Quick Actions (side-by-side)
        sec_row = Gtk.Box(spacing=10, homogeneous=True)
        self.btn_unlock = self._small_button("🔓", "Desbloquear", "gray", self.on_unlock)
        self.btn_unlock.set_tooltip_text("Acorda a tela e envia o PIN configurado em ⚙ (opcional)")
        sec_row.append(self.btn_unlock)

        self.btn_wifi = self._small_button("📶", "Parear Wi-Fi", "gray", lambda *_: self.open_wifi_modal())
        self.btn_wifi.set_tooltip_text("Conectar via QR Code, Cabo USB ou IP:Porta")
        sec_row.append(self.btn_wifi)
        actions.append(sec_row)

        self.btn_stop = self._small_button("⏹", "Encerrar Sessão Ativa do scrcpy", "red", self.on_stop)
        self.btn_stop.set_visible(False)
        actions.append(self.btn_stop)
        root.append(actions)

        # Quick Options Card
        opts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, css_classes=["opts-card"])
        opts.set_margin_top(14)
        opts.set_margin_bottom(12)
        hdr_opts = self._label("OPÇÕES RÁPIDAS", "opts-header")
        hdr_opts.set_margin_bottom(2)
        opts.append(hdr_opts)

        self.chk_off = Gtk.CheckButton(
            label="Apagar a tela física do celular ao iniciar",
            active=bool(self.config.get("turnScreenOff", True)),
        )
        self.chk_audio = Gtk.CheckButton(
            label="Transmitir áudio do celular para o PC",
            active=bool(self.config.get("enableAudio", True)),
        )
        self.chk_mouse = Gtk.CheckButton(
            label="Mouse nativo com hover (solte com Alt)",
            active=bool(self.config.get("nativeMouse", False)),
        )
        self.chk_fps = Gtk.CheckButton(
            label="Modo fluido 120 FPS (desative se vídeos travarem)",
            active=bool(self.config.get("fps120", False)),
        )
        for chk, key in (
            (self.chk_off, "turnScreenOff"),
            (self.chk_audio, "enableAudio"),
            (self.chk_mouse, "nativeMouse"),
            (self.chk_fps, "fps120"),
        ):
            chk.connect("toggled", self._on_option_toggled, key)
            opts.append(chk)

        tip = self._label("💡 Pressione F11 na janela do celular para Tela Cheia", "tip")
        tip.set_margin_top(4)
        opts.append(tip)
        root.append(opts)

        self.txt_status = self._label("Selecione um modo acima para iniciar.", "status")
        self.txt_status.set_halign(Gtk.Align.CENTER)
        self.txt_status.set_xalign(0.5)
        root.append(self.txt_status)

        self._interactive_widgets = [
            self.btn_settings,
            self.btn_refresh,
            self.btn_dex,
            self.btn_mirror,
            self.btn_unlock,
            self.btn_wifi,
            self.btn_stop,
        ]
        self._loading = False

        if not self.adb_bin or not self.scrcpy_bin:
            missing = [n for n, p in (("scrcpy", self.scrcpy_bin), ("adb", self.adb_bin)) if not p]
            help_msg = adb_core.get_linux_install_help(missing)
            if auto_refresh:
                GLib.idle_add(self.alert, "Programas faltando", help_msg)
            self.txt_conn.set_label("● Faltam programas")
            self.set_conn_class("conn-off")
            self.txt_details.set_label("Instale scrcpy e adb para continuar")
        elif auto_refresh:
            self.refresh()

    # ---------- helpers de interface ----------
    @staticmethod
    def _label(text, *classes):
        return Gtk.Label(label=text, xalign=0, wrap=True, css_classes=list(classes))

    def _field_group(self, label_text, widget, hint=None):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(self._label(label_text, "field-label"))
        box.append(widget)
        if hint:
            box.append(self._label(hint, "field-hint"))
        return box

    def _big_button(self, icon, title, sub, color, cb):
        box = Gtk.Box(spacing=12)
        ic = Gtk.Label(label=icon, css_classes=["btn-icon"])
        ic.set_size_request(36, -1)
        box.append(ic)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        texts.append(self._label(title, "btn-title"))
        sub_lbl = self._label(sub, "btn-sub")
        texts.append(sub_lbl)
        box.append(texts)
        btn = Gtk.Button(child=box, css_classes=["act", color])
        btn.set_size_request(-1, 64)
        btn.connect("clicked", cb)
        return btn, sub_lbl

    def _small_button(self, icon, text, color, cb):
        btn = Gtk.Button(label=f"{icon}  {text}", css_classes=["act", color])
        btn.set_size_request(-1, 40)
        btn.connect("clicked", cb)
        return btn

    def _dex_subtitle(self):
        res = self.config.get("dexResolution", "1920x1080/192")
        codec = str(self.config.get("videoCodec", "h265")).upper()
        driver = self.config.get("renderDriver", "opengl")
        return f"Área de trabalho {res} • {codec} • {driver}"

    def _sync_config_from_checkboxes(self):
        self.config["turnScreenOff"] = self.chk_off.get_active()
        self.config["enableAudio"] = self.chk_audio.get_active()
        self.config["nativeMouse"] = self.chk_mouse.get_active()
        self.config["fps120"] = self.chk_fps.get_active()

    def _on_option_toggled(self, _chk, _key):
        if self._loading:
            return
        self._sync_config_from_checkboxes()
        adb_core.save_config(self.config)

    def _set_busy(self, busy):
        self.busy = busy
        for widget in self._interactive_widgets:
            widget.set_sensitive(not busy)

    def set_conn_class(self, cls):
        for c in ("conn-wait", "conn-ok", "conn-warn", "conn-off"):
            self.txt_conn.remove_css_class(c)
        self.txt_conn.add_css_class(cls)

    def alert(self, title, msg):
        dlg = Gtk.AlertDialog(message=title, detail=msg)
        dlg.show(self)
        return False

    def status(self, text):
        GLib.idle_add(self.txt_status.set_label, text)

    def run_bg(self, work, done=None):
        """Roda `work` numa thread e chama `done(resultado)` na interface."""
        if self.busy:
            return False
        self._set_busy(True)

        def worker():
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001
                result = ("__error__", str(exc))

            def finish():
                self._set_busy(False)
                if isinstance(result, tuple) and len(result) == 2 and result[0] == "__error__":
                    self.alert("Erro inesperado", result[1])
                elif done:
                    done(result)
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()
        return True

    # ---------- ações ----------
    def apply_info(self, info):
        state = info.get("state", "disconnected")
        if state == "connected":
            self.lbl_title.set_label(info.get("device_name") or "Galaxy Desktop Hub")
            self.txt_conn.set_label(f"● Conectado: {info['conn']}")
            self.set_conn_class("conn-ok")
            bolt = " ⚡" if info.get("charging") else ""
            run = " • [scrcpy em execução]" if info.get("running") else " • Pronto"
            self.txt_details.set_label(f"Bateria: {info['battery']}%{bolt}{run}")
        elif state == "unauthorized":
            self.lbl_title.set_label("Galaxy Desktop Hub")
            self.txt_conn.set_label("● Aguardando autorização USB")
            self.set_conn_class("conn-warn")
            self.txt_details.set_label("Desbloqueie o celular e toque em 'Permitir depuração USB'")
        elif state == "offline":
            self.lbl_title.set_label("Galaxy Desktop Hub")
            self.txt_conn.set_label("● Dispositivo offline")
            self.set_conn_class("conn-warn")
            self.txt_details.set_label("Reconecte o cabo USB ou reinicie a Depuração USB")
        else:
            self.lbl_title.set_label("Galaxy Desktop Hub")
            self.txt_conn.set_label("● Desconectado")
            self.set_conn_class("conn-off")
            self.txt_details.set_label("Conecte o cabo USB ou clique em 'Parear Wi-Fi'")
        self.btn_stop.set_visible(bool(info.get("running")))

    def refresh(self, msg=None):
        def work():
            return adb_core.get_connection_info(self.config, adb_bin=self.adb_bin)

        def done(info):
            self.apply_info(info)
            if msg:
                self.txt_status.set_label(msg)

        self.run_bg(work, done)

    def launch(self, mode):
        self._sync_config_from_checkboxes()
        adb_core.save_config(self.config)
        self.txt_status.set_label("Iniciando Modo DeX..." if mode == "dex" else "Iniciando Espelhamento...")
        cfg_snapshot = dict(self.config)

        def work():
            return adb_core.start_scrcpy(
                mode,
                cfg_snapshot,
                adb_bin=self.adb_bin,
                scrcpy_bin=self.scrcpy_bin,
            )

        def done(res):
            ok, msg = res
            if ok:
                self.close()
            else:
                self.txt_status.set_label("Erro ao iniciar o scrcpy.")
                self.alert("Atenção", msg)

        self.run_bg(work, done)

    def on_unlock(self, *_):
        pin = self.config.get("pin", "")

        def work():
            info = adb_core.get_connection_info(self.config, adb_bin=self.adb_bin)
            if not info["target"]:
                return info["state"]
            self.status("Enviando comando de desbloqueio...")
            adb_core.unlock_device(info["target"], pin=pin, force=True, adb_bin=self.adb_bin)
            return "ok"

        def done(res):
            if res == "ok":
                if pin:
                    self.txt_status.set_label("Comando de desbloqueio enviado!")
                else:
                    self.txt_status.set_label("Tela acordada (configure um PIN em ⚙ se necessário).")
            elif res == "unauthorized":
                self.txt_status.set_label("Erro: autorize a depuração USB na tela do celular.")
            else:
                self.txt_status.set_label("Erro: aparelho não detectado.")

        self.run_bg(work, done)

    def on_stop(self, *_):
        adb_core.kill_scrcpy()
        self.refresh("Sessão do scrcpy encerrada.")

    # ---------- modais ----------
    def _build_modal_shell(self, title, width=420):
        win = Gtk.Window(
            application=self.get_application(),
            transient_for=self,
            modal=True,
            title=title,
            resizable=False,
        )
        win.set_default_size(width, -1)
        win.add_css_class("modal-win")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["modal-root"])
        win.set_child(root)
        return win, root

    @staticmethod
    def _make_dropdown(options, current_value):
        labels = [label for _, label in options]
        codes = [code for code, _ in options]
        if current_value and current_value not in codes:
            codes.append(current_value)
            labels.append(current_value)
        model = Gtk.StringList.new(labels)
        dropdown = Gtk.DropDown(model=model)
        idx = codes.index(current_value) if current_value in codes else 0
        dropdown.set_selected(idx)
        return dropdown, codes

    def open_help_modal(self):
        win, root = self._build_modal_shell("Como preparar o celular", width=440)
        root.append(self._label("Primeira vez? Siga estes 3 passos no celular", "section-title"))

        steps = (
            (
                "1. Ativar as Opções do Desenvolvedor",
                "Abra Configurações → Sobre o telefone → Informações do software e toque "
                "7 vezes seguidas em 'Número de compilação' (confirme seu PIN se pedir).",
            ),
            (
                "2. Ligar a Depuração",
                "Volte para a tela principal de Configurações, role até o final em "
                "'Opções do desenvolvedor' e ative 'Depuração USB' "
                "(e 'Depuração por Wi-Fi' se quiser usar sem cabo).",
            ),
            (
                "3. Conectar ao HubPhone",
                "• Sem cabo: clique em 'Parear Wi-Fi' aqui no app e escaneie o QR Code na tela.\n"
                "• Com cabo USB: conecte o cabo e toque em 'Permitir' no aviso exibido no celular.",
            ),
        )
        for title_txt, desc_txt in steps:
            step_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["card"])
            step_card.append(self._label(title_txt, "section-title"))
            step_card.append(self._label(desc_txt, "details"))
            root.append(step_card)

        btn_ok = Gtk.Button(label="Entendi", css_classes=["act", "blue"], halign=Gtk.Align.END)
        btn_ok.connect("clicked", lambda *_: win.close())
        root.append(btn_ok)

        btn_ok.grab_focus()
        win.present()
        return win

    def open_settings_modal(self):
        win, root = self._build_modal_shell("Configurações", width=430)
        root.append(self._label("Preferências do Dispositivo e Vídeo", "section-title"))

        ent_pin = Gtk.PasswordEntry(show_peek_icon=True)
        ent_pin.set_text(self.config.get("pin", ""))
        root.append(
            self._field_group(
                "PIN / Senha da tela de bloqueio (opcional)",
                ent_pin,
                "Usado apenas pelo botão 'Desbloquear' e salvo somente neste PC.",
            )
        )

        net_row = Gtk.Box(spacing=10)
        ent_ip = Gtk.Entry(placeholder_text="Automático via QR / USB", hexpand=True)
        ent_ip.set_text(self.config.get("wifiIp", ""))
        ip_grp = self._field_group("IP Wi-Fi fixo (opcional)", ent_ip)
        ip_grp.set_hexpand(True)
        net_row.append(ip_grp)

        ent_port = Gtk.Entry(placeholder_text="5555")
        ent_port.set_size_request(100, -1)
        ent_port.set_text(str(self.config.get("wifiPort", 5555)))
        net_row.append(self._field_group("Porta ADB", ent_port))
        root.append(net_row)

        dd_res, res_codes = self._make_dropdown(
            adb_core.DEX_RESOLUTIONS,
            self.config.get("dexResolution", "1920x1080/192"),
        )
        root.append(self._field_group("Resolução do Modo Desktop (DeX)", dd_res))

        enc_row = Gtk.Box(spacing=10, homogeneous=True)
        dd_codec, codec_codes = self._make_dropdown(
            [(c, c.upper()) for c in adb_core.VIDEO_CODECS],
            self.config.get("videoCodec", "h265"),
        )
        enc_row.append(self._field_group("Codec de Vídeo", dd_codec))

        dd_bitrate, br_codes = self._make_dropdown(
            [(b, b) for b in adb_core.VIDEO_BITRATES],
            self.config.get("videoBitRate", "20M"),
        )
        enc_row.append(self._field_group("Bitrate", dd_bitrate))
        root.append(enc_row)

        dd_render, render_codes = self._make_dropdown(
            adb_core.RENDER_DRIVERS,
            self.config.get("renderDriver", "opengl"),
        )
        root.append(self._field_group("Driver de Renderização (SDL)", dd_render))

        lbl_err = self._label("", "details", "conn-off")
        lbl_err.set_visible(False)
        root.append(lbl_err)

        btn_row = Gtk.Box(spacing=10, halign=Gtk.Align.END)
        btn_row.set_margin_top(4)
        btn_cancel = Gtk.Button(label="Cancelar", css_classes=["act", "gray"])
        btn_cancel.connect("clicked", lambda *_: win.close())
        btn_save = Gtk.Button(label="Salvar Alterações", css_classes=["act", "blue"])

        def on_save(*_):
            port_txt = ent_port.get_text().strip() or "5555"
            try:
                port_val = int(port_txt)
                if not (1 <= port_val <= 65535):
                    raise ValueError
            except ValueError:
                lbl_err.set_label("Porta inválida. Informe um número entre 1 e 65535.")
                lbl_err.set_visible(True)
                return

            self.config["pin"] = ent_pin.get_text().strip()
            self.config["wifiIp"] = ent_ip.get_text().strip()
            self.config["wifiPort"] = port_val
            self.config["dexResolution"] = res_codes[dd_res.get_selected()]
            self.config["videoCodec"] = codec_codes[dd_codec.get_selected()]
            self.config["videoBitRate"] = br_codes[dd_bitrate.get_selected()]
            self.config["renderDriver"] = render_codes[dd_render.get_selected()]
            self._sync_config_from_checkboxes()
            adb_core.save_config(self.config)

            self.lbl_dex_sub.set_label(self._dex_subtitle())
            self.txt_status.set_label("Configurações salvas!")
            win.close()

        btn_save.connect("clicked", on_save)
        btn_row.append(btn_cancel)
        btn_row.append(btn_save)
        root.append(btn_row)

        btn_save.grab_focus()
        win.present()
        return win

    def open_wifi_modal(self, firewall_warning=None):
        win = Gtk.Window(
            application=self.get_application(),
            transient_for=self,
            modal=True,
            title="Conectar / Parear Wi-Fi",
            resizable=False,
        )
        win.set_default_size(455, -1)
        win.add_css_class("modal-win")

        scroller = Gtk.ScrolledWindow(
            propagate_natural_height=True,
            max_content_height=680,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
        )
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["modal-root"])
        scroller.set_child(root)
        win.set_child(scroller)

        fw_msg = adb_core.check_linux_mdns_firewall() if firewall_warning is None else firewall_warning
        if fw_msg:
            warn_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["warn-banner"])
            warn_box.append(Gtk.Label(label=f"⚠ {fw_msg}", xalign=0, wrap=True))
            btn_copy_fw = Gtk.Button(
                label="📋  Copiar comando de liberação",
                css_classes=["act", "amber"],
                halign=Gtk.Align.START,
            )

            def on_copy_fw(*_):
                display = Gdk.Display.get_default()
                if display is not None:
                    display.get_clipboard().set(adb_core.FIREWALLD_MDNS_CMD)
                    btn_copy_fw.set_label("✓  Comando copiado!")

            btn_copy_fw.connect("clicked", on_copy_fw)
            warn_box.append(btn_copy_fw)
            root.append(warn_box)

        # Card 1: QR Code (Android 11+)
        qr_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["card"])
        qr_card.append(self._label("1. Parear por QR Code (Recomendado — Sem Cabo)", "section-title"))
        qr_card.append(
            self._label(
                "No celular: Opções do desenvolvedor → Depuração por Wi-Fi → "
                "Parear o dispositivo com um QR code.",
                "details",
            )
        )

        qr_state = {"session": None, "matrix": None, "stop": threading.Event(), "thread": None}

        drawing = Gtk.DrawingArea()
        drawing.set_content_width(195)
        drawing.set_content_height(195)

        def draw_qr(_area, cr, width, height):
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.paint()
            mat = qr_state["matrix"]
            if not mat:
                return
            n = len(mat)
            quiet = 3
            total = n + 2 * quiet
            cell = max(1, min(width, height) // total)
            qr_px = total * cell
            ox = (width - qr_px) // 2
            oy = (height - qr_px) // 2
            cr.set_source_rgb(0.0, 0.0, 0.0)
            for r, row in enumerate(mat):
                for c, dark in enumerate(row):
                    if dark:
                        cr.rectangle(ox + (c + quiet) * cell, oy + (r + quiet) * cell, cell, cell)
            cr.fill()

        drawing.set_draw_func(draw_qr)
        qr_frame = Gtk.Box(halign=Gtk.Align.CENTER, css_classes=["qr-frame"])
        qr_frame.append(drawing)
        qr_card.append(qr_frame)

        lbl_qr_status = self._label("● Aguardando leitura do QR Code...", "details", "conn-wait")
        lbl_qr_status.set_halign(Gtk.Align.CENTER)
        lbl_qr_status.set_xalign(0.5)
        qr_card.append(lbl_qr_status)

        btn_regen = Gtk.Button(
            label="↻  Gerar novo QR",
            css_classes=["act", "gray"],
            halign=Gtk.Align.CENTER,
        )
        qr_card.append(btn_regen)

        # Painel exibido quando o QR pareia, mas o celular ainda não anunciou a porta de conexão
        post_pair_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        post_pair_box.set_visible(False)
        post_pair_box.append(
            self._label(
                "✓ Pareado! Desligue e religue 'Depuração por Wi-Fi' no celular "
                "(conecta sozinho aqui) ou digite só a porta exibida na tela:",
                "details",
                "conn-ok",
            )
        )
        port_quick_row = Gtk.Box(spacing=8)
        lbl_quick_ip = self._label("", "field-label")
        lbl_quick_ip.set_valign(Gtk.Align.CENTER)
        ent_quick_port = Gtk.Entry(placeholder_text="Porta (ex.: 41234)", hexpand=True)
        btn_quick_conn = Gtk.Button(label="Conectar", css_classes=["act", "green"])
        port_quick_row.append(lbl_quick_ip)
        port_quick_row.append(ent_quick_port)
        port_quick_row.append(btn_quick_conn)
        post_pair_box.append(port_quick_row)
        qr_card.append(post_pair_box)
        root.append(qr_card)

        # Card 2: Via cabo USB
        usb_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["card"])
        usb_card.append(self._label("2. Ativar via Cabo USB (Porta 5555)", "section-title"))
        usb_card.append(
            self._label(
                "Conecte o cabo USB uma vez para habilitar o Wi-Fi tradicional.",
                "details",
            )
        )
        btn_usb = Gtk.Button(label="📶  Ativar Wi-Fi pelo Cabo USB", css_classes=["act", "blue"])
        usb_card.append(btn_usb)
        root.append(usb_card)

        # Opções avançadas recolhíveis
        exp_manual = Gtk.Expander(label="Outras opções (conectar IP:Porta ou código de 6 dígitos)")
        adv_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["card"])
        adv_box.set_margin_top(6)

        adv_box.append(self._label("Conectar direto (aparelho já pareado)", "section-title"))
        direct_row = Gtk.Box(spacing=8)
        ent_direct = Gtk.Entry(placeholder_text="Ex.: 192.168.1.50:41234", hexpand=True)
        if self.config.get("wifiIp"):
            ent_direct.set_text(f"{self.config['wifiIp']}:{self.config.get('wifiPort', 5555)}")
        btn_direct = Gtk.Button(label="Conectar", css_classes=["act", "blue"])
        direct_row.append(ent_direct)
        direct_row.append(btn_direct)
        adv_box.append(direct_row)

        adv_box.append(self._label("Parear com código de 6 dígitos", "section-title"))
        ent_pair_addr = Gtk.Entry(placeholder_text="Ex.: 192.168.1.50:37123")
        adv_box.append(self._field_group("IP e Porta de Pareamento", ent_pair_addr))

        ent_pair_code = Gtk.Entry(placeholder_text="Ex.: 482910")
        adv_box.append(self._field_group("Código de Pareamento (6 dígitos)", ent_pair_code))

        ent_conn_addr = Gtk.Entry(placeholder_text="Opcional — Ex.: 192.168.1.50:41234")
        if self.config.get("wifiIp"):
            ent_conn_addr.set_text(f"{self.config['wifiIp']}:{self.config.get('wifiPort', 5555)}")
        adv_box.append(self._field_group("IP e Porta de Conexão (opcional)", ent_conn_addr))

        btn_pair = Gtk.Button(label="🔗  Parear e Conectar", css_classes=["act", "green"])
        adv_box.append(btn_pair)
        exp_manual.set_child(adv_box)
        root.append(exp_manual)

        lbl_feedback = self._label("", "details", "conn-warn")
        lbl_feedback.set_visible(False)
        root.append(lbl_feedback)

        btn_close = Gtk.Button(label="Fechar", css_classes=["act", "gray"], halign=Gtk.Align.END)
        root.append(btn_close)

        def stop_qr_polling(*_):
            qr_state["stop"].set()
            return False

        def set_qr_status(text, color_cls="conn-wait"):
            for cls in ("conn-wait", "conn-ok", "conn-warn", "conn-off"):
                lbl_qr_status.remove_css_class(cls)
            lbl_qr_status.add_css_class(color_cls)
            lbl_qr_status.set_label(text)
            return False

        def finish_wifi_connected(msg):
            stop_qr_polling()
            self.txt_status.set_label("Dispositivo conectado via Wi-Fi!")
            win.close()
            self.alert("Wi-Fi Conectado!", msg)
            self.refresh()
            return False

        def poll_connect_after_pair(pair_ip, evt):
            while not evt.is_set():
                parsed = adb_core.parse_adb_devices(adb_core.adb("devices", "-l", adb_bin=self.adb_bin))
                if parsed["wifi"]:
                    serial = adb_core.promote_wifi_to_tcpip(self.config, parsed["wifi"][0], adb_bin=self.adb_bin)
                    if not evt.is_set():
                        GLib.idle_add(finish_wifi_connected, f"Pareado e conectado com sucesso ({serial})!")
                    return

                conn_addr = adb_core.find_mdns_connect_service(preferred_ip=pair_ip, adb_bin=self.adb_bin)
                if conn_addr and not evt.is_set():
                    ok_c, msg_c = adb_core.connect_wifi_address(self.config, conn_addr, adb_bin=self.adb_bin)
                    if ok_c and not evt.is_set():
                        GLib.idle_add(finish_wifi_connected, msg_c)
                        return
                evt.wait(0.8)

        def on_qr_done(res, evt):
            if evt.is_set() or not win.get_visible():
                return False
            evt.set()
            if res["connected"]:
                return finish_wifi_connected(res["message"])
            if res["paired"]:
                qr_frame.set_visible(False)
                btn_regen.set_visible(False)
                ip_txt = res["pair_ip"] or self.config.get("wifiIp") or ""
                lbl_quick_ip.set_label(f"{ip_txt} :" if ip_txt else "IP:Porta:")
                post_pair_box.set_visible(True)
                set_qr_status("● Aguardando conexão da Depuração por Wi-Fi...", "conn-wait")
                wait_evt = threading.Event()
                qr_state["stop"] = wait_evt
                t_wait = threading.Thread(target=poll_connect_after_pair, args=(ip_txt, wait_evt), daemon=True)
                qr_state["thread"] = t_wait
                win._qr_stop_event = wait_evt
                win._qr_thread = t_wait
                t_wait.start()
            else:
                set_qr_status(res["message"], "conn-off")
            return False

        def poll_qr_worker(session, evt):
            if not self.adb_bin:
                GLib.idle_add(set_qr_status, "ADB não encontrado para escutar QR Code.", "conn-off")
                return
            if not adb_core.mdns_available(adb_bin=self.adb_bin):
                if not evt.is_set():
                    GLib.idle_add(
                        set_qr_status,
                        "mDNS indisponível no ADB. Use o código manual ou cabo USB abaixo.",
                        "conn-warn",
                    )
                return

            while not evt.is_set():
                addr = adb_core.find_mdns_pairing_service(session["service_name"], adb_bin=self.adb_bin)
                if addr and not evt.is_set():
                    GLib.idle_add(set_qr_status, "● Dispositivo detectado! Pareando e conectando...", "conn-ok")
                    res = adb_core.pair_qr_and_connect(
                        self.config,
                        session["service_name"],
                        session["password"],
                        addr,
                        adb_bin=self.adb_bin,
                    )
                    GLib.idle_add(on_qr_done, res, evt)
                    return
                evt.wait(0.8)

        def start_qr_polling(*_):
            qr_state["stop"].set()
            qr_frame.set_visible(True)
            btn_regen.set_visible(True)
            post_pair_box.set_visible(False)
            evt = threading.Event()
            session = adb_core.make_qr_pairing_session()
            qr_state["stop"] = evt
            qr_state["session"] = session
            qr_state["matrix"] = qr_code.encode_qr(session["payload"])
            drawing.queue_draw()
            set_qr_status("● Aguardando leitura do QR Code...", "conn-wait")
            t = threading.Thread(target=poll_qr_worker, args=(session, evt), daemon=True)
            qr_state["thread"] = t
            win._qr_stop_event = evt
            win._qr_thread = t
            t.start()

        def set_modal_busy(state):
            for widget in (btn_regen, btn_quick_conn, btn_usb, btn_direct, btn_pair, btn_close):
                widget.set_sensitive(not state)

        def on_quick_port_connect(*_):
            raw = ent_quick_port.get_text().strip()
            ip_base = self.config.get("wifiIp", "").strip()
            target_addr = raw if ":" in raw else (f"{ip_base}:{raw}" if ip_base and raw else "")
            set_qr_status(f"Conectando em {target_addr}...", "conn-wait")
            set_modal_busy(True)

            def work():
                return adb_core.connect_wifi_address(self.config, target_addr, adb_bin=self.adb_bin)

            def done(res):
                set_modal_busy(False)
                ok, msg = res
                if ok:
                    finish_wifi_connected(msg)
                else:
                    set_qr_status(msg, "conn-off")

            if not self.run_bg(work, done):
                set_modal_busy(False)

        def on_usb_wifi(*_):
            lbl_feedback.set_label("Ativando porta TCP/IP pelo cabo USB...")
            lbl_feedback.set_visible(True)
            set_modal_busy(True)

            def work():
                return adb_core.enable_wifi_via_usb(self.config, adb_bin=self.adb_bin)

            def done(res):
                set_modal_busy(False)
                kind, out = res
                if kind == "nousb":
                    lbl_feedback.set_label(out)
                    self.alert(
                        "Conecte o Cabo USB",
                        "Conecte o cabo USB no computador e no celular, e tente novamente.",
                    )
                    return
                if kind == "noip":
                    lbl_feedback.set_label(out)
                    return
                if kind == "ok":
                    stop_qr_polling()
                    ip = self.config.get("wifiIp", "")
                    self.txt_status.set_label(f"Wi-Fi pronto ({ip}). Pode desplugar o cabo!")
                    win.close()
                    self.alert(
                        "Wi-Fi Ativado!",
                        f"Pareado via Wi-Fi no IP {ip}.\n\nVocê já pode desplugar o cabo USB!",
                    )
                else:
                    lbl_feedback.set_label(f"Resposta do ADB: {out}")
                self.refresh()

            if not self.run_bg(work, done):
                set_modal_busy(False)

        def on_direct_connect(*_):
            c_addr = ent_direct.get_text().strip()
            lbl_feedback.set_label(f"Conectando em {c_addr}...")
            lbl_feedback.set_visible(True)
            set_modal_busy(True)

            def work():
                return adb_core.connect_wifi_address(self.config, c_addr, adb_bin=self.adb_bin)

            def done(res):
                set_modal_busy(False)
                ok, msg = res
                if ok:
                    stop_qr_polling()
                    self.txt_status.set_label(f"Conectado em {c_addr}!")
                    win.close()
                    self.refresh()
                else:
                    lbl_feedback.set_label(msg)

            if not self.run_bg(work, done):
                set_modal_busy(False)

        def on_pair_wifi(*_):
            p_addr = ent_pair_addr.get_text().strip()
            p_code = ent_pair_code.get_text().strip()
            c_addr = ent_conn_addr.get_text().strip()
            lbl_feedback.set_label("Pareando via Wi-Fi...")
            lbl_feedback.set_visible(True)
            set_modal_busy(True)

            def work():
                return adb_core.pair_wifi_device(
                    self.config,
                    p_addr,
                    p_code,
                    connect_addr=c_addr,
                    adb_bin=self.adb_bin,
                )

            def done(res):
                set_modal_busy(False)
                ok, msg = res
                if ok:
                    stop_qr_polling()
                    self.txt_status.set_label("Dispositivo pareado via Wi-Fi!")
                    win.close()
                    self.alert("Pareamento concluído", msg)
                    self.refresh()
                else:
                    lbl_feedback.set_label(msg)

            if not self.run_bg(work, done):
                set_modal_busy(False)

        btn_regen.connect("clicked", start_qr_polling)
        btn_quick_conn.connect("clicked", on_quick_port_connect)
        ent_quick_port.connect("activate", on_quick_port_connect)
        btn_usb.connect("clicked", on_usb_wifi)
        btn_direct.connect("clicked", on_direct_connect)
        btn_pair.connect("clicked", on_pair_wifi)
        btn_close.connect("clicked", lambda *_: win.close())
        win.connect("close-request", stop_qr_polling)
        win.connect("destroy", stop_qr_polling)

        start_qr_polling()
        win.present()
        return win


def main():
    app = Gtk.Application(application_id="com.portable.HubPhone")

    def on_activate(gtk_app):
        provider = Gtk.CssProvider()
        if hasattr(provider, "load_from_string"):
            provider.load_from_string(CSS)
        else:
            provider.load_from_data(CSS.encode("utf-8"))
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
        Hub(gtk_app).present()

    app.connect("activate", on_activate)
    return app.run(sys.argv[:1])


if __name__ == "__main__":
    sys.exit(main())
