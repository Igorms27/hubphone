"""Interface gráfica multiplataforma (Windows e Linux) do HubPhone em PySide6."""

import os
import sys
import threading

from PySide6.QtCore import QObject, QRect, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from hubphone import APP_NAME, adb_core, qr_code

QSS = """
QWidget {
    background-color: #18181b;
    color: #f4f4f5;
    font-family: "Segoe UI", "Inter", "Cantarell", "Noto Sans", sans-serif;
    font-size: 13px;
}
QDialog {
    background-color: #18181b;
}
QScrollArea, QScrollArea > QWidget > QWidget {
    background-color: #18181b;
    border: none;
}
QLabel {
    background: transparent;
}
QLabel#title {
    font-size: 21px;
    font-weight: 700;
    color: #ffffff;
}
QLabel#subtitle {
    font-size: 12px;
    color: #a1a1aa;
}
QLabel#sectionTitle {
    font-size: 13px;
    font-weight: 700;
    color: #f4f4f5;
}
QLabel#optsHeader {
    font-size: 10px;
    font-weight: 700;
    color: #71717a;
    letter-spacing: 0.8px;
}
QLabel#fieldLabel {
    font-size: 11px;
    font-weight: 600;
    color: #d4d4d8;
}
QLabel#fieldHint {
    font-size: 10px;
    color: #71717a;
}
QLabel#details {
    font-size: 11px;
    color: #a1a1aa;
}
QLabel#tip {
    font-size: 11px;
    color: #38bdf8;
}
QLabel#status {
    font-size: 11px;
    color: #a1a1aa;
}
QFrame#card {
    background-color: #27272a;
    border: 1px solid #333338;
    border-radius: 12px;
}
QFrame#optsCard {
    background-color: #202024;
    border: 1px solid #2e2e33;
    border-radius: 12px;
}
QFrame#warnBanner {
    background-color: #3b2506;
    border: 1px solid #b45309;
    border-radius: 10px;
}
QFrame#qrFrame {
    background-color: #ffffff;
    border-radius: 14px;
}
QPushButton {
    border: none;
    border-radius: 10px;
    color: #ffffff;
    font-weight: 600;
    padding: 8px 14px;
}
QPushButton:disabled {
    background-color: #2e2e33;
    color: #71717a;
}
QPushButton[variant="green"] {
    background-color: #059669;
}
QPushButton[variant="green"]:hover {
    background-color: #10b981;
}
QPushButton[variant="green"]:pressed {
    background-color: #047857;
}
QPushButton[variant="blue"] {
    background-color: #2563eb;
}
QPushButton[variant="blue"]:hover {
    background-color: #3b82f6;
}
QPushButton[variant="blue"]:pressed {
    background-color: #1d4ed8;
}
QPushButton[variant="gray"] {
    background-color: #3f3f46;
}
QPushButton[variant="gray"]:hover {
    background-color: #52525b;
}
QPushButton[variant="gray"]:pressed {
    background-color: #27272a;
}
QPushButton[variant="amber"] {
    background-color: #b45309;
}
QPushButton[variant="amber"]:hover {
    background-color: #d97706;
}
QPushButton[variant="red"] {
    background-color: #dc2626;
}
QPushButton[variant="red"]:hover {
    background-color: #ef4444;
}
QPushButton#mirrorBtn {
    text-align: left;
    padding: 14px 16px;
    border-radius: 12px;
}
QCheckBox {
    background: transparent;
    color: #e4e4e7;
    font-size: 12px;
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #52525b;
    background-color: #27272a;
}
QCheckBox::indicator:checked {
    background-color: #059669;
    border-color: #059669;
}
QLineEdit, QComboBox {
    background-color: #27272a;
    color: #f4f4f5;
    border: 1px solid #3f3f46;
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 22px;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #10b981;
}
QComboBox QAbstractItemView {
    background-color: #27272a;
    color: #f4f4f5;
    selection-background-color: #059669;
    border: 1px solid #3f3f46;
}
"""

CONN_COLORS = {
    "wait": "#38bdf8",
    "ok": "#4ade80",
    "warn": "#fbbf24",
    "off": "#f87171",
}


class _SignalBridge(QObject):
    """Ponte thread-safe para entregar resultados de threads à UI."""

    finished = Signal(object, object)
    status_text = Signal(str)
    qr_status = Signal(str, str)
    qr_post_pair = Signal(str)
    qr_connected = Signal(str)


class QrWidget(QWidget):
    """Widget que desenha a matriz do QR Code com nitidez via QPainter."""

    def __init__(self, size_px=196, parent=None):
        super().__init__(parent)
        self._matrix = None
        self.setFixedSize(size_px, size_px)

    def set_matrix(self, matrix):
        self._matrix = matrix
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        if not self._matrix:
            return
        n = len(self._matrix)
        quiet = 3
        total = n + 2 * quiet
        cell = max(1, min(self.width(), self.height()) // total)
        qr_px = total * cell
        ox = (self.width() - qr_px) // 2
        oy = (self.height() - qr_px) // 2
        dark_color = QColor("#000000")
        for r, row in enumerate(self._matrix):
            for c, dark in enumerate(row):
                if dark:
                    painter.fillRect(
                        QRect(ox + (c + quiet) * cell, oy + (r + quiet) * cell, cell, cell),
                        dark_color,
                    )


def _make_button(text, variant="gray", min_height=38, width=None, tooltip=""):
    btn = QPushButton(text)
    btn.setProperty("variant", variant)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if min_height:
        btn.setMinimumHeight(min_height)
    if width:
        btn.setFixedWidth(width)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def _make_field_group(label_text, widget, hint=""):
    box = QWidget()
    box.setStyleSheet("background: transparent;")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    lbl = QLabel(label_text)
    lbl.setObjectName("fieldLabel")
    lay.addWidget(lbl)
    lay.addWidget(widget)
    if hint:
        h = QLabel(hint)
        h.setObjectName("fieldHint")
        h.setWordWrap(True)
        lay.addWidget(h)
    return box


class HelpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Como preparar o celular")
        self.setFixedWidth(440)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        hdr = QLabel("Primeira vez? Siga estes 3 passos no celular")
        hdr.setObjectName("sectionTitle")
        hdr.setWordWrap(True)
        root.addWidget(hdr)

        steps = (
            (
                "1. Ativar as Opções do Desenvolvedor",
                "Abra Configurações → Sobre o telefone → Informações do software e toque "
                "7 vezes seguidas em 'Número de compilação' (confirme seu PIN se pedir).",
            ),
            (
                "2. Ligar a Depuração",
                "Volte para Configurações, role até o final em 'Opções do desenvolvedor' "
                "e ative 'Depuração USB' (e 'Depuração por Wi-Fi' para usar sem cabo).",
            ),
            (
                "3. Conectar ao HubPhone",
                "• Sem cabo: clique em 'Parear Wi-Fi' e escaneie o QR Code na tela.\n"
                "• Com cabo USB: conecte o cabo e toque em 'Permitir' no aviso do celular.",
            ),
        )
        for title_txt, desc_txt in steps:
            card = QFrame()
            card.setObjectName("card")
            c_lay = QVBoxLayout(card)
            c_lay.setContentsMargins(14, 12, 14, 12)
            c_lay.setSpacing(4)
            t = QLabel(title_txt)
            t.setObjectName("sectionTitle")
            t.setWordWrap(True)
            d = QLabel(desc_txt)
            d.setObjectName("details")
            d.setWordWrap(True)
            c_lay.addWidget(t)
            c_lay.addWidget(d)
            root.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_ok = _make_button("Entendi", "blue", min_height=36)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)
        root.addLayout(btn_row)


class SettingsDialog(QDialog):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Configurações")
        self.setFixedWidth(430)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        hdr = QLabel("Preferências de Conexão e Vídeo")
        hdr.setObjectName("sectionTitle")
        root.addWidget(hdr)

        pin_row = QHBoxLayout()
        pin_row.setSpacing(6)
        self.ent_pin = QLineEdit(self.config.get("pin", ""))
        self.ent_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.ent_pin.setPlaceholderText("Opcional")
        self.btn_peek = _make_button("👁", "gray", min_height=34, width=38, tooltip="Mostrar / ocultar PIN")
        self.btn_peek.setCheckable(True)
        self.btn_peek.toggled.connect(self._toggle_pin)
        pin_row.addWidget(self.ent_pin, 1)
        pin_row.addWidget(self.btn_peek)
        pin_wrap = QWidget()
        pin_wrap.setStyleSheet("background: transparent;")
        pin_wrap.setLayout(pin_row)
        root.addWidget(
            _make_field_group(
                "PIN / Senha da tela de bloqueio (opcional)",
                pin_wrap,
                "Usado apenas pelo botão 'Desbloquear' e salvo somente neste PC.",
            )
        )

        net_row = QHBoxLayout()
        net_row.setSpacing(10)
        self.ent_ip = QLineEdit(self.config.get("wifiIp", ""))
        self.ent_ip.setPlaceholderText("Automático via QR / USB")
        self.ent_port = QLineEdit(str(self.config.get("wifiPort", 5555)))
        self.ent_port.setPlaceholderText("5555")
        self.ent_port.setFixedWidth(96)
        net_row.addWidget(_make_field_group("IP Wi-Fi fixo (opcional)", self.ent_ip), 1)
        net_row.addWidget(_make_field_group("Porta ADB", self.ent_port))
        root.addLayout(net_row)

        enc_row = QHBoxLayout()
        enc_row.setSpacing(10)
        self.dd_codec, self.codec_codes = self._make_combo(
            [(c, c.upper()) for c in adb_core.VIDEO_CODECS],
            self.config.get("videoCodec", "h265"),
        )
        self.dd_bitrate, self.br_codes = self._make_combo(
            [(b, b) for b in adb_core.VIDEO_BITRATES],
            self.config.get("videoBitRate", "20M"),
        )
        enc_row.addWidget(_make_field_group("Codec de Vídeo", self.dd_codec), 1)
        enc_row.addWidget(_make_field_group("Bitrate", self.dd_bitrate), 1)
        root.addLayout(enc_row)

        self.dd_render, self.render_codes = self._make_combo(
            adb_core.RENDER_DRIVERS,
            self.config.get("renderDriver", "opengl"),
        )
        root.addWidget(_make_field_group("Driver de Renderização (SDL)", self.dd_render))

        self.lbl_err = QLabel("")
        self.lbl_err.setStyleSheet("color: #f87171; font-size: 11px;")
        self.lbl_err.setWordWrap(True)
        self.lbl_err.hide()
        root.addWidget(self.lbl_err)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = _make_button("Cancelar", "gray", min_height=36)
        btn_cancel.clicked.connect(self.reject)
        btn_save = _make_button("Salvar Alterações", "green", min_height=36)
        btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        root.addLayout(btn_row)

    def _toggle_pin(self, checked):
        self.ent_pin.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password)

    @staticmethod
    def _make_combo(options, current_value):
        combo = QComboBox()
        codes = []
        for code, label in options:
            codes.append(code)
            combo.addItem(label)
        if current_value and current_value not in codes:
            codes.append(current_value)
            combo.addItem(current_value)
        idx = codes.index(current_value) if current_value in codes else 0
        combo.setCurrentIndex(idx)
        return combo, codes

    def _on_save(self):
        port_txt = self.ent_port.text().strip() or "5555"
        try:
            port_val = int(port_txt)
            if not (1 <= port_val <= 65535):
                raise ValueError
        except ValueError:
            self.lbl_err.setText("Porta inválida. Informe um número entre 1 e 65535.")
            self.lbl_err.show()
            return

        self.config["pin"] = self.ent_pin.text().strip()
        self.config["wifiIp"] = self.ent_ip.text().strip()
        self.config["wifiPort"] = port_val
        self.config["videoCodec"] = self.codec_codes[self.dd_codec.currentIndex()]
        self.config["videoBitRate"] = self.br_codes[self.dd_bitrate.currentIndex()]
        self.config["renderDriver"] = self.render_codes[self.dd_render.currentIndex()]
        self.accept()


class WifiDialog(QDialog):
    connected_signal = Signal(str)

    def __init__(self, config, adb_bin, parent=None):
        super().__init__(parent)
        self.config = config
        self.adb_bin = adb_bin
        self.setWindowTitle("Conectar / Parear Wi-Fi")
        self.setFixedWidth(460)
        self.setMaximumHeight(680)
        self.setModal(True)

        self._stop_event = threading.Event()
        self._bridge = _SignalBridge(self)
        self._bridge.qr_status.connect(self._set_qr_status)
        self._bridge.qr_post_pair.connect(self._show_post_pair)
        self._bridge.qr_connected.connect(self._finish_connected)
        self._bridge.finished.connect(self._on_action_done)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)
        scroll.setWidget(container)
        outer.addWidget(scroll)

        fw_msg = adb_core.check_linux_mdns_firewall()
        if fw_msg:
            warn = QFrame()
            warn.setObjectName("warnBanner")
            w_lay = QVBoxLayout(warn)
            w_lay.setContentsMargins(12, 10, 12, 10)
            w_lay.setSpacing(8)
            w_lbl = QLabel(f"⚠ {fw_msg}")
            w_lbl.setStyleSheet("color: #fde68a; font-size: 11px;")
            w_lbl.setWordWrap(True)
            w_lay.addWidget(w_lbl)
            btn_copy = _make_button("📋  Copiar comando de liberação", "amber", min_height=32)

            def copy_cmd():
                QApplication.clipboard().setText(adb_core.FIREWALLD_MDNS_CMD)
                btn_copy.setText("✓  Comando copiado!")

            btn_copy.clicked.connect(copy_cmd)
            w_lay.addWidget(btn_copy, alignment=Qt.AlignmentFlag.AlignLeft)
            root.addWidget(warn)

        # Card 1: QR Code
        qr_card = QFrame()
        qr_card.setObjectName("card")
        qr_lay = QVBoxLayout(qr_card)
        qr_lay.setContentsMargins(14, 14, 14, 14)
        qr_lay.setSpacing(10)

        t1 = QLabel("1. Parear por QR Code (Recomendado — Sem Cabo)")
        t1.setObjectName("sectionTitle")
        t1.setWordWrap(True)
        d1 = QLabel(
            "No celular: Opções do desenvolvedor → Depuração por Wi-Fi → "
            "Parear o dispositivo com um QR code."
        )
        d1.setObjectName("details")
        d1.setWordWrap(True)
        qr_lay.addWidget(t1)
        qr_lay.addWidget(d1)

        qr_frame = QFrame()
        qr_frame.setObjectName("qrFrame")
        qf_lay = QVBoxLayout(qr_frame)
        qf_lay.setContentsMargins(10, 10, 10, 10)
        self.qr_widget = QrWidget(192)
        qf_lay.addWidget(self.qr_widget, alignment=Qt.AlignmentFlag.AlignCenter)
        qr_lay.addWidget(qr_frame, alignment=Qt.AlignmentFlag.AlignCenter)

        self.lbl_qr_status = QLabel("● Aguardando leitura do QR Code...")
        self.lbl_qr_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_qr_status.setWordWrap(True)
        qr_lay.addWidget(self.lbl_qr_status)

        btn_regen = _make_button("↻  Gerar novo QR", "gray", min_height=34)
        btn_regen.clicked.connect(self._start_qr_session)
        qr_lay.addWidget(btn_regen, alignment=Qt.AlignmentFlag.AlignCenter)

        # Painel pós-pareamento (caso precise informar a porta manualmente)
        self.post_pair_box = QWidget()
        self.post_pair_box.setStyleSheet("background: transparent;")
        pp_lay = QVBoxLayout(self.post_pair_box)
        pp_lay.setContentsMargins(0, 4, 0, 0)
        pp_lay.setSpacing(8)
        pp_lbl = QLabel(
            "✓ Pareado! Desligue e religue 'Depuração por Wi-Fi' no celular "
            "(conecta sozinho aqui) ou digite só a porta exibida na tela:"
        )
        pp_lbl.setStyleSheet("color: #4ade80; font-size: 11px;")
        pp_lbl.setWordWrap(True)
        pp_lay.addWidget(pp_lbl)

        pp_row = QHBoxLayout()
        pp_row.setSpacing(8)
        self.lbl_quick_ip = QLabel("")
        self.lbl_quick_ip.setObjectName("fieldLabel")
        self.ent_quick_port = QLineEdit()
        self.ent_quick_port.setPlaceholderText("Porta (ex.: 41234)")
        self.btn_quick_conn = _make_button("Conectar", "green", min_height=34)
        self.btn_quick_conn.clicked.connect(self._on_quick_connect)
        pp_row.addWidget(self.lbl_quick_ip)
        pp_row.addWidget(self.ent_quick_port, 1)
        pp_row.addWidget(self.btn_quick_conn)
        pp_lay.addLayout(pp_row)
        self.post_pair_box.hide()
        qr_lay.addWidget(self.post_pair_box)
        root.addWidget(qr_card)

        # Card 2: Via cabo USB
        usb_card = QFrame()
        usb_card.setObjectName("card")
        usb_lay = QVBoxLayout(usb_card)
        usb_lay.setContentsMargins(14, 14, 14, 14)
        usb_lay.setSpacing(8)
        t2 = QLabel("2. Ativar via Cabo USB (Porta 5555)")
        t2.setObjectName("sectionTitle")
        d2 = QLabel("Conecte o cabo USB uma vez para habilitar o Wi-Fi tradicional.")
        d2.setObjectName("details")
        d2.setWordWrap(True)
        self.btn_usb = _make_button("📶  Ativar Wi-Fi pelo Cabo USB", "blue", min_height=38)
        self.btn_usb.clicked.connect(self._on_usb_wifi)
        usb_lay.addWidget(t2)
        usb_lay.addWidget(d2)
        usb_lay.addWidget(self.btn_usb)
        root.addWidget(usb_card)

        # Opções avançadas recolhíveis
        self.btn_toggle_adv = _make_button("▸  Outras opções (IP:Porta ou código de 6 dígitos)", "gray", min_height=34)
        self.btn_toggle_adv.setCheckable(True)
        self.btn_toggle_adv.toggled.connect(self._toggle_advanced)
        root.addWidget(self.btn_toggle_adv)

        self.adv_card = QFrame()
        self.adv_card.setObjectName("card")
        adv_lay = QVBoxLayout(self.adv_card)
        adv_lay.setContentsMargins(14, 14, 14, 14)
        adv_lay.setSpacing(10)

        lbl_dir = QLabel("Conectar direto (aparelho já pareado)")
        lbl_dir.setObjectName("sectionTitle")
        adv_lay.addWidget(lbl_dir)
        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self.ent_direct = QLineEdit()
        self.ent_direct.setPlaceholderText("Ex.: 192.168.1.50:41234")
        if self.config.get("wifiIp"):
            self.ent_direct.setText(f"{self.config['wifiIp']}:{self.config.get('wifiPort', 5555)}")
        self.btn_direct = _make_button("Conectar", "blue", min_height=34)
        self.btn_direct.clicked.connect(self._on_direct_connect)
        dir_row.addWidget(self.ent_direct, 1)
        dir_row.addWidget(self.btn_direct)
        adv_lay.addLayout(dir_row)

        lbl_code = QLabel("Parear com código de 6 dígitos")
        lbl_code.setObjectName("sectionTitle")
        adv_lay.addWidget(lbl_code)
        self.ent_pair_addr = QLineEdit()
        self.ent_pair_addr.setPlaceholderText("Ex.: 192.168.1.50:37123")
        adv_lay.addWidget(_make_field_group("IP e Porta de Pareamento", self.ent_pair_addr))

        self.ent_pair_code = QLineEdit()
        self.ent_pair_code.setPlaceholderText("Ex.: 482910")
        adv_lay.addWidget(_make_field_group("Código de Pareamento (6 dígitos)", self.ent_pair_code))

        self.ent_conn_addr = QLineEdit()
        self.ent_conn_addr.setPlaceholderText("Opcional — Ex.: 192.168.1.50:41234")
        if self.config.get("wifiIp"):
            self.ent_conn_addr.setText(f"{self.config['wifiIp']}:{self.config.get('wifiPort', 5555)}")
        adv_lay.addWidget(_make_field_group("IP e Porta de Conexão (opcional)", self.ent_conn_addr))

        self.btn_pair = _make_button("🔗  Parear e Conectar", "green", min_height=36)
        self.btn_pair.clicked.connect(self._on_manual_pair)
        adv_lay.addWidget(self.btn_pair)
        self.adv_card.hide()
        root.addWidget(self.adv_card)

        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setWordWrap(True)
        self.lbl_feedback.hide()
        root.addWidget(self.lbl_feedback)

        close_row = QHBoxLayout()
        close_row.addStretch()
        btn_close = _make_button("Fechar", "gray", min_height=34)
        btn_close.clicked.connect(self.reject)
        close_row.addWidget(btn_close)
        root.addLayout(close_row)

        self._pair_ip = ""
        self._start_qr_session()

    def _toggle_advanced(self, checked):
        self.adv_card.setVisible(checked)
        arrow = "▾" if checked else "▸"
        self.btn_toggle_adv.setText(f"{arrow}  Outras opções (IP:Porta ou código de 6 dígitos)")

    def _set_qr_status(self, text, kind="wait"):
        color = CONN_COLORS.get(kind, CONN_COLORS["wait"])
        self.lbl_qr_status.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 600;")
        self.lbl_qr_status.setText(text)

    def _show_feedback(self, text, kind="warn"):
        color = CONN_COLORS.get(kind, CONN_COLORS["warn"])
        self.lbl_feedback.setStyleSheet(f"color: {color}; font-size: 11px;")
        self.lbl_feedback.setText(text)
        self.lbl_feedback.show()

    def _show_post_pair(self, pair_ip):
        self._pair_ip = pair_ip
        self.lbl_quick_ip.setText(f"{pair_ip}:" if pair_ip else "")
        self.post_pair_box.show()

    def _finish_connected(self, msg):
        self._stop_event.set()
        self.connected_signal.emit(msg)
        self.accept()

    def _start_qr_session(self):
        self._stop_event.set()
        self._stop_event = threading.Event()
        stop_ev = self._stop_event

        session = adb_core.make_qr_pairing_session()
        self.qr_widget.set_matrix(qr_code.encode_qr(session["payload"]))
        self.post_pair_box.hide()
        self._set_qr_status("● Aguardando leitura do QR Code...", "wait")

        def poll():
            if not adb_core.mdns_available(adb_bin=self.adb_bin):
                self._bridge.qr_status.emit(
                    "⚠ mDNS do ADB indisponível. Use o cabo USB ou o código de 6 dígitos abaixo.",
                    "warn",
                )
                return

            while not stop_ev.is_set():
                addr = adb_core.find_mdns_pairing_service(session["service_name"], adb_bin=self.adb_bin)
                if addr:
                    self._bridge.qr_status.emit(f"● Celular detectado ({addr}). Pareando...", "wait")
                    res = adb_core.pair_qr_and_connect(
                        self.config,
                        session["service_name"],
                        session["password"],
                        addr,
                        adb_bin=self.adb_bin,
                    )
                    if stop_ev.is_set():
                        return
                    if res["connected"]:
                        self._bridge.qr_connected.emit(res["message"])
                        return
                    if res["paired"]:
                        self._bridge.qr_status.emit("● Pareado! Aguardando conexão automática...", "ok")
                        self._bridge.qr_post_pair.emit(res["pair_ip"])
                        # Continua escutando conexão automática
                        while not stop_ev.is_set():
                            conn_addr = adb_core.find_mdns_connect_service(
                                preferred_ip=res["pair_ip"],
                                adb_bin=self.adb_bin,
                            )
                            if conn_addr:
                                ok, msg = adb_core.connect_wifi_address(
                                    self.config,
                                    conn_addr,
                                    adb_bin=self.adb_bin,
                                )
                                if ok and not stop_ev.is_set():
                                    self._bridge.qr_connected.emit(msg)
                                    return
                            stop_ev.wait(1.0)
                        return
                    self._bridge.qr_status.emit(f"● {res['message']}", "off")
                    return
                stop_ev.wait(0.8)

        threading.Thread(target=poll, daemon=True).start()

    def _run_modal_bg(self, work, on_done):
        for btn in (self.btn_usb, self.btn_direct, self.btn_pair, self.btn_quick_conn):
            btn.setEnabled(False)

        def worker():
            try:
                res = work()
            except Exception as exc:  # noqa: BLE001
                res = (False, str(exc))
            self._bridge.finished.emit(res, on_done)

        threading.Thread(target=worker, daemon=True).start()

    def _on_action_done(self, result, callback):
        for btn in (self.btn_usb, self.btn_direct, self.btn_pair, self.btn_quick_conn):
            btn.setEnabled(True)
        if callback:
            callback(result)

    def _on_usb_wifi(self):
        self._show_feedback("Ativando Wi-Fi pelo cabo USB...", "wait")

        def work():
            status, msg = adb_core.enable_wifi_via_usb(self.config, adb_bin=self.adb_bin)
            return status == "ok", msg

        def done(res):
            ok, msg = res
            if ok:
                self._finish_connected("Wi-Fi ativado! Pode desconectar o cabo USB.")
            else:
                self._show_feedback(msg, "off")

        self._run_modal_bg(work, done)

    def _on_quick_connect(self):
        port = self.ent_quick_port.text().strip()
        if not port:
            self._show_feedback("Informe a porta exibida em 'Depuração por Wi-Fi'.", "warn")
            return
        addr = f"{self._pair_ip}:{port}" if self._pair_ip and ":" not in port else port
        self._connect_direct_addr(addr)

    def _on_direct_connect(self):
        self._connect_direct_addr(self.ent_direct.text().strip())

    def _connect_direct_addr(self, addr):
        self._show_feedback(f"Conectando em {addr}...", "wait")

        def work():
            return adb_core.connect_wifi_address(self.config, addr, adb_bin=self.adb_bin)

        def done(res):
            ok, msg = res
            if ok:
                self._finish_connected(msg)
            else:
                self._show_feedback(msg, "off")

        self._run_modal_bg(work, done)

    def _on_manual_pair(self):
        pair_addr = self.ent_pair_addr.text().strip()
        pair_code = self.ent_pair_code.text().strip()
        conn_addr = self.ent_conn_addr.text().strip()
        self._show_feedback("Pareando aparelho...", "wait")

        def work():
            return adb_core.pair_wifi_device(
                self.config,
                pair_addr,
                pair_code,
                connect_addr=conn_addr,
                adb_bin=self.adb_bin,
            )

        def done(res):
            ok, msg = res
            if ok:
                self._finish_connected(msg)
            else:
                self._show_feedback(msg, "off")

        self._run_modal_bg(work, done)

    def closeEvent(self, event):
        self._stop_event.set()
        super().closeEvent(event)

    def reject(self):
        self._stop_event.set()
        super().reject()


class HubWindow(QWidget):
    def __init__(self, auto_refresh=True):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setFixedWidth(440)

        icon_path = adb_core.get_resource_path("assets", "icon.png")
        if os.path.isfile(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.config = adb_core.load_config()
        self.adb_bin = adb_core.find_adb()
        self.scrcpy_bin = adb_core.find_scrcpy()
        self.busy = False
        self._loading = True

        self._bridge = _SignalBridge(self)
        self._bridge.finished.connect(self._on_bg_finished)
        self._bridge.status_text.connect(self._set_status_text)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 22, 22, 20)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        header.setSpacing(8)
        h_texts = QVBoxLayout()
        h_texts.setSpacing(2)
        self.lbl_title = QLabel(APP_NAME)
        self.lbl_title.setObjectName("title")
        sub = QLabel("Espelhamento rápido via USB e Wi-Fi")
        sub.setObjectName("subtitle")
        h_texts.addWidget(self.lbl_title)
        h_texts.addWidget(sub)
        header.addLayout(h_texts, 1)

        self.btn_help = _make_button("?", "gray", min_height=38, width=38, tooltip="Como preparar o celular")
        self.btn_help.clicked.connect(self.open_help_modal)
        self.btn_settings = _make_button("⚙", "gray", min_height=38, width=38, tooltip="Configurações")
        self.btn_settings.clicked.connect(self.open_settings_modal)
        header.addWidget(self.btn_help)
        header.addWidget(self.btn_settings)
        root.addLayout(header)

        # Status Card
        card = QFrame()
        card.setObjectName("card")
        card_lay = QHBoxLayout(card)
        card_lay.setContentsMargins(16, 14, 14, 14)
        card_lay.setSpacing(10)
        info_lay = QVBoxLayout()
        info_lay.setSpacing(3)
        self.txt_conn = QLabel("● Detectando conexão...")
        self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['wait']}; font-size: 13px; font-weight: 700;")
        self.txt_details = QLabel("Aguarde...")
        self.txt_details.setObjectName("details")
        self.txt_details.setWordWrap(True)
        info_lay.addWidget(self.txt_conn)
        info_lay.addWidget(self.txt_details)
        card_lay.addLayout(info_lay, 1)

        self.btn_refresh = _make_button("↻", "gray", min_height=36, width=36, tooltip="Atualizar status")
        self.btn_refresh.clicked.connect(lambda: self.refresh("Status atualizado!"))
        card_lay.addWidget(self.btn_refresh)
        root.addWidget(card)

        # Primary Mirror Action
        actions = QVBoxLayout()
        actions.setSpacing(10)

        self.btn_mirror = QPushButton()
        self.btn_mirror.setObjectName("mirrorBtn")
        self.btn_mirror.setProperty("variant", "green")
        self.btn_mirror.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mirror.setMinimumHeight(70)
        m_lay = QHBoxLayout(self.btn_mirror)
        m_lay.setContentsMargins(4, 2, 4, 2)
        m_lay.setSpacing(14)
        m_icon = QLabel("📱")
        m_icon.setStyleSheet("font-size: 24px; background: transparent;")
        m_texts = QVBoxLayout()
        m_texts.setSpacing(2)
        m_title = QLabel("Espelhar Tela")
        m_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff; background: transparent;")
        self.lbl_mirror_sub = QLabel(self._mirror_subtitle())
        self.lbl_mirror_sub.setStyleSheet("font-size: 11px; color: #d1fae5; background: transparent;")
        m_texts.addWidget(m_title)
        m_texts.addWidget(self.lbl_mirror_sub)
        m_lay.addWidget(m_icon)
        m_lay.addLayout(m_texts, 1)
        self.btn_mirror.clicked.connect(self.launch_mirror)
        actions.addWidget(self.btn_mirror)

        # Secondary Quick Actions
        sec_row = QHBoxLayout()
        sec_row.setSpacing(10)
        self.btn_unlock = _make_button(
            "🔓  Desbloquear",
            "gray",
            min_height=40,
            tooltip="Acorda a tela e envia o PIN configurado em ⚙ (opcional)",
        )
        self.btn_unlock.clicked.connect(self.on_unlock)
        self.btn_wifi = _make_button(
            "📶  Parear Wi-Fi",
            "blue",
            min_height=40,
            tooltip="Conectar via QR Code, Cabo USB ou IP:Porta",
        )
        self.btn_wifi.clicked.connect(self.open_wifi_modal)
        sec_row.addWidget(self.btn_unlock, 1)
        sec_row.addWidget(self.btn_wifi, 1)
        actions.addLayout(sec_row)

        self.btn_stop = _make_button("⏹  Encerrar Espelhamento Ativo", "red", min_height=38)
        self.btn_stop.clicked.connect(self.on_stop)
        self.btn_stop.hide()
        actions.addWidget(self.btn_stop)
        root.addLayout(actions)

        # Quick Options Card
        opts = QFrame()
        opts.setObjectName("optsCard")
        o_lay = QVBoxLayout(opts)
        o_lay.setContentsMargins(14, 12, 14, 12)
        o_lay.setSpacing(7)
        hdr_opts = QLabel("OPÇÕES RÁPIDAS")
        hdr_opts.setObjectName("optsHeader")
        o_lay.addWidget(hdr_opts)

        self.chk_off = QCheckBox("Apagar a tela física do celular ao iniciar")
        self.chk_off.setChecked(bool(self.config.get("turnScreenOff", True)))
        self.chk_audio = QCheckBox("Transmitir áudio do celular para o PC")
        self.chk_audio.setChecked(bool(self.config.get("enableAudio", True)))
        self.chk_mouse = QCheckBox("Mouse nativo com hover (solte com Alt)")
        self.chk_mouse.setChecked(bool(self.config.get("nativeMouse", False)))
        self.chk_fps = QCheckBox("Modo fluido 120 FPS (desative se vídeos travarem)")
        self.chk_fps.setChecked(bool(self.config.get("fps120", False)))

        for chk in (self.chk_off, self.chk_audio, self.chk_mouse, self.chk_fps):
            chk.toggled.connect(self._on_option_toggled)
            o_lay.addWidget(chk)

        tip = QLabel("💡 Pressione F11 na janela do celular para Tela Cheia")
        tip.setObjectName("tip")
        o_lay.addWidget(tip)
        root.addWidget(opts)

        self.txt_status = QLabel("Clique em 'Espelhar Tela' para começar.")
        self.txt_status.setObjectName("status")
        self.txt_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.txt_status.setWordWrap(True)
        root.addWidget(self.txt_status)

        self._interactive = [
            self.btn_settings,
            self.btn_refresh,
            self.btn_mirror,
            self.btn_unlock,
            self.btn_wifi,
            self.btn_stop,
        ]
        self._loading = False

        if not self.adb_bin or not self.scrcpy_bin:
            self.txt_conn.setText("● Ferramentas não encontradas")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['off']}; font-size: 13px; font-weight: 700;")
            self.txt_details.setText("scrcpy ou adb ausentes. Baixe o executável completo do HubPhone.")
        elif auto_refresh:
            self.refresh()

    def _mirror_subtitle(self):
        codec = str(self.config.get("videoCodec", "h265")).upper()
        bitrate = self.config.get("videoBitRate", "20M")
        fps = "120 FPS" if self.config.get("fps120") else "60 FPS"
        return f"Espelhamento direto • {codec} • {bitrate} • {fps}"

    def _sync_config_from_checkboxes(self):
        self.config["turnScreenOff"] = self.chk_off.isChecked()
        self.config["enableAudio"] = self.chk_audio.isChecked()
        self.config["nativeMouse"] = self.chk_mouse.isChecked()
        self.config["fps120"] = self.chk_fps.isChecked()

    def _on_option_toggled(self):
        if self._loading:
            return
        self._sync_config_from_checkboxes()
        adb_core.save_config(self.config)
        self.lbl_mirror_sub.setText(self._mirror_subtitle())

    def _set_busy(self, busy):
        self.busy = busy
        for w in self._interactive:
            w.setEnabled(not busy)

    def _set_status_text(self, text):
        self.txt_status.setText(text)

    def run_bg(self, work, done=None):
        if self.busy:
            return False
        self._set_busy(True)

        def worker():
            try:
                res = work()
            except Exception as exc:  # noqa: BLE001
                res = ("__error__", str(exc))
            self._bridge.finished.emit(res, done)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _on_bg_finished(self, result, done):
        self._set_busy(False)
        if isinstance(result, tuple) and len(result) == 2 and result[0] == "__error__":
            QMessageBox.warning(self, "Erro inesperado", result[1])
        elif done:
            done(result)

    def apply_info(self, info):
        state = info.get("state", "disconnected")
        if state == "connected":
            self.lbl_title.setText(info.get("device_name") or APP_NAME)
            self.txt_conn.setText(f"● Conectado: {info['conn']}")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['ok']}; font-size: 13px; font-weight: 700;")
            bolt = " ⚡" if info.get("charging") else ""
            run = " • [espelhando]" if info.get("running") else " • Pronto"
            self.txt_details.setText(f"Bateria: {info['battery']}%{bolt}{run}")
        elif state == "unauthorized":
            self.lbl_title.setText(APP_NAME)
            self.txt_conn.setText("● Aguardando autorização USB")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['warn']}; font-size: 13px; font-weight: 700;")
            self.txt_details.setText("Desbloqueie o celular e toque em 'Permitir depuração USB'")
        elif state == "offline":
            self.lbl_title.setText(APP_NAME)
            self.txt_conn.setText("● Dispositivo offline")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['warn']}; font-size: 13px; font-weight: 700;")
            self.txt_details.setText("Reconecte o cabo USB ou reinicie a Depuração USB")
        else:
            self.lbl_title.setText(APP_NAME)
            self.txt_conn.setText("● Desconectado")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['off']}; font-size: 13px; font-weight: 700;")
            self.txt_details.setText("Conecte o cabo USB ou clique em 'Parear Wi-Fi'")
        self.btn_stop.setVisible(bool(info.get("running")))

    def refresh(self, msg=None):
        def work():
            return adb_core.get_connection_info(self.config, adb_bin=self.adb_bin)

        def done(info):
            self.apply_info(info)
            if msg:
                self.txt_status.setText(msg)

        self.run_bg(work, done)

    def launch_mirror(self):
        self._sync_config_from_checkboxes()
        adb_core.save_config(self.config)
        self.txt_status.setText("Iniciando espelhamento...")
        cfg_snapshot = dict(self.config)

        def work():
            return adb_core.start_scrcpy(
                cfg_snapshot,
                adb_bin=self.adb_bin,
                scrcpy_bin=self.scrcpy_bin,
            )

        def done(res):
            ok, msg = res
            if ok:
                self.close()
            else:
                self.txt_status.setText("Não foi possível iniciar o espelhamento.")
                QMessageBox.warning(self, "Atenção", msg)

        self.run_bg(work, done)

    def on_unlock(self):
        pin = self.config.get("pin", "")

        def work():
            info = adb_core.get_connection_info(self.config, adb_bin=self.adb_bin)
            if not info["target"]:
                return info["state"]
            self._bridge.status_text.emit("Enviando comando de desbloqueio...")
            adb_core.unlock_device(info["target"], pin=pin, force=True, adb_bin=self.adb_bin)
            return "ok"

        def done(res):
            if res == "ok":
                if pin:
                    self.txt_status.setText("Comando de desbloqueio enviado!")
                else:
                    self.txt_status.setText("Tela acordada (configure um PIN em ⚙ se necessário).")
            elif res == "unauthorized":
                self.txt_status.setText("Erro: autorize a depuração USB na tela do celular.")
            else:
                self.txt_status.setText("Erro: aparelho não detectado.")

        self.run_bg(work, done)

    def on_stop(self):
        adb_core.kill_scrcpy()
        self.refresh("Espelhamento encerrado.")

    def open_help_modal(self):
        HelpDialog(self).exec()

    def open_settings_modal(self):
        dlg = SettingsDialog(self.config, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._sync_config_from_checkboxes()
            adb_core.save_config(self.config)
            self.lbl_mirror_sub.setText(self._mirror_subtitle())
            self.txt_status.setText("Configurações salvas!")

    def open_wifi_modal(self):
        dlg = WifiDialog(self.config, self.adb_bin, self)
        dlg.connected_signal.connect(lambda msg: self.refresh(msg))
        dlg.exec()


def run_app():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(QSS)
    win = HubWindow()
    win.show()
    return app.exec()
