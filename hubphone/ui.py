"""Interface gráfica minimalista e multiplataforma do HubPhone em PySide6."""

import os
import sys
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hubphone import APP_NAME, adb_core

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
QPushButton[variant="gray"] {
    background-color: #3f3f46;
}
QPushButton[variant="gray"]:hover {
    background-color: #52525b;
}
QPushButton[variant="gray"]:pressed {
    background-color: #27272a;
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
QLineEdit {
    background-color: #27272a;
    color: #f4f4f5;
    border: 1px solid #3f3f46;
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 22px;
}
QLineEdit:focus {
    border-color: #10b981;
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

    poll_result = Signal(dict)
    action_finished = Signal(object, object)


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


class PinDialog(QDialog):
    """Configuração enxuta: apenas PIN/senha para desbloqueio automático."""

    def __init__(self, current_pin="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Desbloqueio Automático")
        self.setFixedWidth(380)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        hdr = QLabel("PIN / Senha da tela de bloqueio")
        hdr.setObjectName("sectionTitle")
        root.addWidget(hdr)

        pin_row = QHBoxLayout()
        pin_row.setSpacing(6)
        self.ent_pin = QLineEdit(current_pin)
        self.ent_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.ent_pin.setPlaceholderText("Deixe vazio para não enviar PIN")
        self.btn_peek = _make_button("👁", "gray", min_height=34, width=38, tooltip="Mostrar / ocultar PIN")
        self.btn_peek.setCheckable(True)
        self.btn_peek.toggled.connect(self._toggle_pin)
        pin_row.addWidget(self.ent_pin, 1)
        pin_row.addWidget(self.btn_peek)
        root.addLayout(pin_row)

        hint = QLabel("Usado automaticamente ao clicar em 'Espelhar Tela'. Salvo apenas neste computador.")
        hint.setObjectName("fieldHint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = _make_button("Cancelar", "gray", min_height=34)
        btn_cancel.clicked.connect(self.reject)
        btn_save = _make_button("Salvar", "green", min_height=34)
        btn_save.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        root.addLayout(btn_row)

        self.ent_pin.setFocus()

    def _toggle_pin(self, checked):
        self.ent_pin.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password)

    def pin_value(self):
        return self.ent_pin.text().strip()


class HubWindow(QWidget):
    POLL_INTERVAL_MS = 1500

    def __init__(self, auto_poll=True):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setFixedWidth(400)

        icon_path = adb_core.get_resource_path("assets", "icon.png")
        if os.path.isfile(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.config = adb_core.load_config()
        self.adb_bin = adb_core.find_adb()
        self.scrcpy_bin = adb_core.find_scrcpy()
        self.busy = False
        self._polling = False
        self._device_connected = False
        self._cached_names = {}

        self._bridge = _SignalBridge(self)
        self._bridge.poll_result.connect(self._apply_info)
        self._bridge.action_finished.connect(self._on_action_finished)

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
        sub = QLabel("Espelhamento rápido via USB")
        sub.setObjectName("subtitle")
        h_texts.addWidget(self.lbl_title)
        h_texts.addWidget(sub)
        header.addLayout(h_texts, 1)

        self.btn_settings = _make_button("⚙", "gray", min_height=38, width=38, tooltip="Configurar PIN de desbloqueio")
        self.btn_settings.clicked.connect(self.open_pin_modal)
        header.addWidget(self.btn_settings)
        root.addLayout(header)

        # Status Card (atualização automática ao plugar o USB)
        card = QFrame()
        card.setObjectName("card")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 14, 16, 14)
        card_lay.setSpacing(3)
        self.txt_conn = QLabel("● Procurando celular no USB...")
        self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['wait']}; font-size: 13px; font-weight: 700;")
        self.txt_details = QLabel("Conecte o cabo USB para começar")
        self.txt_details.setObjectName("details")
        self.txt_details.setWordWrap(True)
        card_lay.addWidget(self.txt_conn)
        card_lay.addWidget(self.txt_details)
        root.addWidget(card)

        # Botão principal de Espelhamento
        self.btn_mirror = QPushButton()
        self.btn_mirror.setObjectName("mirrorBtn")
        self.btn_mirror.setProperty("variant", "green")
        self.btn_mirror.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mirror.setMinimumHeight(72)
        self.btn_mirror.setEnabled(False)
        m_lay = QHBoxLayout(self.btn_mirror)
        m_lay.setContentsMargins(4, 2, 4, 2)
        m_lay.setSpacing(14)
        m_icon = QLabel("📱")
        m_icon.setStyleSheet("font-size: 26px; background: transparent;")
        m_texts = QVBoxLayout()
        m_texts.setSpacing(2)
        m_title = QLabel("Espelhar Tela")
        m_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff; background: transparent;")
        m_sub = QLabel("Áudio no PC • Tela apagada • Desbloqueio automático")
        m_sub.setStyleSheet("font-size: 11px; color: #d1fae5; background: transparent;")
        m_texts.addWidget(m_title)
        m_texts.addWidget(m_sub)
        m_lay.addWidget(m_icon)
        m_lay.addLayout(m_texts, 1)
        self.btn_mirror.clicked.connect(self.launch_mirror)
        root.addWidget(self.btn_mirror)

        # Botão encerrar (só aparece quando há espelhamento ativo)
        self.btn_stop = _make_button("⏹  Encerrar Espelhamento", "red", min_height=38)
        self.btn_stop.clicked.connect(self.on_stop)
        self.btn_stop.hide()
        root.addWidget(self.btn_stop)

        # Dica / status discreto
        self.txt_status = QLabel("💡 Pressione F11 na janela do celular para Tela Cheia")
        self.txt_status.setObjectName("tip")
        self.txt_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.txt_status.setWordWrap(True)
        root.addWidget(self.txt_status)

        self._timer = QTimer(self)
        self._timer.setInterval(self.POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll_usb)

        if not self.adb_bin or not self.scrcpy_bin:
            self.txt_conn.setText("● Ferramentas não encontradas")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['off']}; font-size: 13px; font-weight: 700;")
            self.txt_details.setText("scrcpy ou adb ausentes. Baixe o executável completo do HubPhone.")
        elif auto_poll:
            self._poll_usb()
            self._timer.start()

    def _poll_usb(self):
        if self.busy or self._polling:
            return
        self._polling = True

        def worker():
            try:
                info = adb_core.get_connection_info(
                    adb_bin=self.adb_bin,
                    cached_device_names=self._cached_names,
                )
            except Exception:  # noqa: BLE001
                info = {"state": "disconnected", "running": False}
            self._bridge.poll_result.emit(info)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_info(self, info):
        self._polling = False
        state = info.get("state", "disconnected")
        self._device_connected = state == "connected"

        if state == "connected":
            self.lbl_title.setText(info.get("device_name") or APP_NAME)
            self.txt_conn.setText("● Conectado via USB")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['ok']}; font-size: 13px; font-weight: 700;")
            bolt = " ⚡" if info.get("charging") else ""
            run = " • Espelhando" if info.get("running") else " • Pronto"
            self.txt_details.setText(f"Bateria: {info.get('battery', '?')}%{bolt}{run}")
        elif state == "unauthorized":
            self.lbl_title.setText(APP_NAME)
            self.txt_conn.setText("● Aguardando autorização USB")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['warn']}; font-size: 13px; font-weight: 700;")
            self.txt_details.setText("Desbloqueie o celular e toque em 'Permitir depuração USB'")
        elif state == "offline":
            self.lbl_title.setText(APP_NAME)
            self.txt_conn.setText("● Dispositivo offline")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['warn']}; font-size: 13px; font-weight: 700;")
            self.txt_details.setText("Reconecte o cabo USB")
        else:
            self.lbl_title.setText(APP_NAME)
            self.txt_conn.setText("● Desconectado")
            self.txt_conn.setStyleSheet(f"color: {CONN_COLORS['off']}; font-size: 13px; font-weight: 700;")
            self.txt_details.setText("Plugue o cabo USB no celular — detecta automaticamente")

        if not self.busy:
            self.btn_mirror.setEnabled(self._device_connected)
        self.btn_stop.setVisible(bool(info.get("running")))

    def _set_busy(self, busy):
        self.busy = busy
        self.btn_settings.setEnabled(not busy)
        self.btn_stop.setEnabled(not busy)
        self.btn_mirror.setEnabled((not busy) and self._device_connected)

    def _run_bg(self, work, done=None):
        if self.busy:
            return
        self._set_busy(True)

        def worker():
            try:
                res = work()
            except Exception as exc:  # noqa: BLE001
                res = ("__error__", str(exc))
            self._bridge.action_finished.emit(res, done)

        threading.Thread(target=worker, daemon=True).start()

    def _on_action_finished(self, result, done):
        self._set_busy(False)
        if isinstance(result, tuple) and len(result) == 2 and result[0] == "__error__":
            QMessageBox.warning(self, "Erro inesperado", result[1])
        elif done:
            done(result)

    def launch_mirror(self):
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
                self._timer.stop()
                self.close()
            else:
                self.txt_status.setText("💡 Pressione F11 na janela do celular para Tela Cheia")
                QMessageBox.warning(self, "Atenção", msg)

        self._run_bg(work, done)

    def on_stop(self):
        adb_core.kill_scrcpy()
        self._poll_usb()

    def open_pin_modal(self):
        dlg = PinDialog(self.config.get("pin", ""), self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.config["pin"] = dlg.pin_value()
            adb_core.save_config(self.config)

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)


def run_app():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(QSS)
    win = HubWindow()
    win.show()
    return app.exec()
