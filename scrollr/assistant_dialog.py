"""File → Assistente AI → Come funziona…: guida illustrata per collegare un assistente AI e usarlo."""
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                             QPushButton, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from scrollr.assistant_link import LinkError, add_to_claude_desktop, claude_code_command, config_text
from scrollr.icons import icon_pixmap, make_icon
from scrollr.keys import IS_MAC, kb
from scrollr.theme import THEME, ui_font

EXAMPLES = (
    "In ScrolleR Studio guarda le foto della cartella che ho scelto, prendi le 12 migliori e fanne un carosello di 6 "
    "pagine, con la più bella in copertina.",
    "In ScrolleR Studio scrivi un titolo in copertina e una parola su ogni altra pagina, tutti con lo stesso carattere.",
    "Guarda il carosello aperto in ScrolleR Studio: qual è la pagina più debole? Non cambiare niente, dimmi solo cosa "
    "faresti.",
    "In ScrolleR Studio scrivi la didascalia del post nelle note della prima pagina, poi esporta tutto in JPG.",
)


class StepPicture(QWidget):
    """Il disegno in cima a ogni passo."""

    W, H = 600, 150  # Misure del disegno: si centra nello spazio che c'è

    def __init__(self, step: int, description: str):
        super().__init__()
        self.step = step
        self.on = False  # Collegamento acceso: lo mostra il disegno del passo «Accendi»
        self.setFixedHeight(self.H)
        self.setMinimumWidth(self.W)
        self.setAccessibleName(description)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(THEME["line"]))
        p.setBrush(QColor(THEME["field"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        p.translate((self.width() - self.W) / 2.0, 0)
        (self._draw_idea, self._draw_link, self._draw_switch, self._draw_chat)[self.step](p)
        p.end()

    # ---------- Pezzi ----------
    @staticmethod
    def _card(p: QPainter, r: QRectF, fill: str = "panel", edge: str = "edge", radius: float = 8):
        p.setPen(QPen(QColor(THEME[edge]), 1.2))
        p.setBrush(QColor(THEME[fill]))
        p.drawRoundedRect(r, radius, radius)

    @staticmethod
    def _text(p: QPainter, r: QRectF, text: str, px: int = 12, color: str = "text", bold: bool = False,
              align=Qt.AlignmentFlag.AlignCenter):
        p.setFont(ui_font(px, QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
        p.setPen(QColor(THEME[color]))
        p.drawText(r, int(align) | int(Qt.TextFlag.TextWordWrap), text)

    @staticmethod
    def _icon(p: QPainter, name: str, center: QPointF, size: int, color: str = "accent_text"):
        ratio = p.device().devicePixelRatioF()
        pm = icon_pixmap(name, THEME[color], round(size * ratio))
        p.drawPixmap(QRectF(center.x() - size / 2.0, center.y() - size / 2.0, size, size), pm, QRectF(pm.rect()))

    @staticmethod
    def _arrow(p: QPainter, x0: float, x1: float, y: float, both: bool = False):
        p.setPen(QPen(QColor(THEME["accent_text"]), 2, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x0, y), QPointF(x1, y))
        for x, side in ((x1, -1), (x0, 1)) if both else ((x1, -1),):
            p.drawLine(QPointF(x, y), QPointF(x + side * 6, y - 5))
            p.drawLine(QPointF(x, y), QPointF(x + side * 6, y + 5))

    def _bubble(self, p: QPainter, r: QRectF, text: str, mine: bool):
        self._card(p, r, "accent_fill" if mine else "raised", "accent_fill" if mine else "edge", 10)
        self._text(p, r.adjusted(10, 4, -10, -4), text, 12, "accent_ink" if mine else "text")

    @staticmethod
    def _carousel(p: QPainter, x: float, y: float, w: float, h: float, pages: int = 3):
        """Pagine in piccolo: una copertina a tutta pagina e altre con due o tre foto."""
        layouts = (((0, 0, 1, 1),), ((0, 0, 1, 0.48), (0, 0.52, 1, 0.48)),
                   ((0, 0, 0.48, 1), (0.52, 0, 0.48, 0.48), (0.52, 0.52, 0.48, 0.48)))
        fills = ("accent", "waveform", "accent_hover", "muted", "accent_fill", "outline_hover")
        used = 0
        for k in range(pages):
            page = QRectF(x + k * (w + 6), y, w, h)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(THEME["text"]))
            p.drawRoundedRect(page, 2, 2)
            inner = page.adjusted(3, 3, -3, -3)
            for fx, fy, fw, fh in layouts[k % 3]:
                photo = QRectF(inner.x() + fx * inner.width(), inner.y() + fy * inner.height(),
                               fw * inner.width(), fh * inner.height())
                p.fillRect(photo, QColor(THEME[fills[used % len(fills)]]))
                used += 1
                hill = QPainterPath(QPointF(photo.left(), photo.bottom()))
                hill.lineTo(photo.left(), photo.bottom() - photo.height() * 0.25)
                hill.lineTo(photo.center().x(), photo.bottom() - photo.height() * 0.5)
                hill.lineTo(photo.right(), photo.bottom() - photo.height() * 0.2)
                hill.lineTo(photo.right(), photo.bottom())
                p.fillPath(hill, QColor(THEME["header"]))

    def _window(self, p: QPainter, r: QRectF, title: str = "ScrolleR Studio"):
        self._card(p, r, "backdrop")
        self._text(p, QRectF(r.x(), r.y() + 4, r.width(), 18), title, 11, "muted")

    # ---------- Disegni ----------
    def _draw_idea(self, p: QPainter):
        self._bubble(p, QRectF(10, 47, 160, 56), "«Fanne un carosello di 6 pagine»", True)
        self._arrow(p, 180, 222, 75)
        self._card(p, QRectF(234, 40, 110, 70), "raised")
        self._icon(p, "spark", QPointF(289, 63), 24)
        self._text(p, QRectF(234, 80, 110, 22), "Assistente AI", 12, bold=True)
        self._arrow(p, 356, 398, 75, both=True)
        self._window(p, QRectF(410, 18, 180, 114))
        self._carousel(p, 425, 46, 46, 70)

    def _draw_link(self, p: QPainter):
        for x, name, icon in ((70, "Claude", "spark"), (370, "ScrolleR Studio", "logo")):
            self._card(p, QRectF(x, 38, 160, 74), "raised")
            self._icon(p, icon, QPointF(x + 80, 62), 26)
            self._text(p, QRectF(x, 82, 160, 22), name, 12, bold=True)
        p.setPen(QPen(QColor(THEME["accent_text"]), 2, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(236, 75), QPointF(364, 75))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(THEME["accent_fill"]))
        p.drawEllipse(QPointF(300, 75), 20, 20)
        self._icon(p, "link", QPointF(300, 75), 22, "accent_ink")

    def _draw_switch(self, p: QPainter):
        self._card(p, QRectF(90, 24, 230, 102))
        self._text(p, QRectF(104, 32, 200, 20), "File  ›  Assistente AI", 11, "muted", align=Qt.AlignmentFlag.AlignLeft)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(THEME["accent_fill"]))
        p.drawRoundedRect(QRectF(98, 54, 214, 26), 4, 4)
        self._text(p, QRectF(108, 54, 200, 26), ("✓  " if self.on else "") + "Accendi il collegamento", 12, "accent_ink",
                   align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._icon(p, "folder", QPointF(116, 101), 18, "muted")
        self._text(p, QRectF(134, 90, 170, 22), "Cartella di foto…", 12, "muted",
                   align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._arrow(p, 334, 376, 75)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(THEME["accent" if self.on else "hover"]))
        p.drawRoundedRect(QRectF(396, 55, 78, 40), 20, 20)
        p.setBrush(QColor(THEME["accent_ink" if self.on else "muted"]))
        p.drawEllipse(QPointF(454 if self.on else 416, 75), 16, 16)
        self._text(p, QRectF(484, 60, 80, 30), "Acceso" if self.on else "Spento", 13, bold=True,
                   align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def _draw_chat(self, p: QPainter):
        self._bubble(p, QRectF(40, 20, 250, 44), "«Guarda le foto e fanne un carosello»", True)
        self._bubble(p, QRectF(76, 80, 214, 44), "Fatto: 6 pagine, in copertina il tramonto", False)
        self._arrow(p, 304, 346, 75)
        self._window(p, QRectF(360, 18, 200, 114))
        self._carousel(p, 383, 46, 46, 70)


class AssistantGuide(QDialog):
    """
    Quattro passi: come funziona, collegare Claude, accendere, chiedere. Non è modale: l'assistente non può lavorare con una
    finestra modale aperta, e così in basso si vede arrivare la sua prima richiesta.
    """

    STEPS = ("Come funziona", "1. Collega Claude", "2. Accendi", "3. Chiedi")

    def __init__(self, window):
        super().__init__(window)
        self.window_ = window
        self.setWindowTitle("Assistente AI")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 12)
        outer.setSpacing(12)
        self.tabs, bar = self._segments(self.STEPS, self.show_step)
        outer.addLayout(bar)
        self.stack = QStackedWidget()
        self.pictures = []
        for page in (self._page_idea(), self._page_link(), self._page_switch(), self._page_chat()):
            self.stack.addWidget(page)
        outer.addWidget(self.stack, 1)

        line = QFrame()
        line.setObjectName("Divider")
        line.setFixedHeight(1)
        outer.addWidget(line)
        foot = QHBoxLayout()
        self.lbl_state = QLabel()
        self.lbl_state.setObjectName("SelName")
        foot.addWidget(self.lbl_state, 1)
        self.btn_back = QPushButton("Indietro")
        self.btn_back.clicked.connect(lambda: self.show_step(self.stack.currentIndex() - 1))
        foot.addWidget(self.btn_back)
        self.btn_next = QPushButton("Avanti")
        self.btn_next.setObjectName("Primary")
        self.btn_next.setDefault(True)
        self.btn_next.clicked.connect(self._next)
        foot.addWidget(self.btn_next)
        outer.addLayout(foot)
        self.show_step(0)
        self.refresh()

    # ---------- Costruzione ----------
    def _segments(self, names, slot):
        """Una fila di schede; ritorna (gruppo, riga)."""
        group, row = QButtonGroup(self), QHBoxLayout()
        row.setSpacing(0)
        for i, name in enumerate(names):
            b = QToolButton()
            b.setObjectName("SegTab")
            b.setText(name)
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setFixedHeight(28)
            b.clicked.connect(lambda _c=False, k=i: slot(k))
            group.addButton(b, i)
            row.addWidget(b)
        group.button(0).setChecked(True)
        return group, row

    @staticmethod
    def _label(text: str, name: str = "") -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        if name:
            lbl.setObjectName(name)
        return lbl

    def _page(self, step: int, description: str, title: str, text: str):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.pictures.append(StepPicture(step, description))
        lay.addWidget(self.pictures[-1])
        lay.addWidget(self._label(title, "EmptyTitle"))
        lay.addWidget(self._label(text))
        return page, lay

    def _copy_button(self, text) -> QPushButton:
        """«Copia», che per un momento diventa «Copiato». `text` è una funzione."""
        b = QPushButton("Copia")
        b.setIcon(make_icon("duplicate", THEME["text"], 14))
        b.setFixedWidth(104)

        back = QTimer(b)
        back.setSingleShot(True)
        back.setInterval(1500)
        back.timeout.connect(lambda: b.setText("Copia"))

        def copy():
            QApplication.clipboard().setText(text())
            b.setText("Copiato")
            back.start()

        b.clicked.connect(copy)
        return b

    def _page_idea(self) -> QWidget:
        page, lay = self._page(
            0, "Tu chiedi, l'assistente lavora dentro ScrolleR Studio", "Tu chiedi, le pagine cambiano",
            "Scrivi a un assistente AI, per esempio Claude, che carosello vuoi. Lui guarda le foto, le dispone, scrive i "
            "testi e controlla il risultato, mentre tu vedi cambiare le pagine qui.")
        for text in (kb("Ogni sua modifica si annulla con Ctrl+Z, una richiesta alla volta."),
                     "Non tocca ciò che hai bloccato, le foto originali e le immagini già esportate.",
                     "Prende foto ed esporta solo nelle cartelle che scegli tu.",
                     "Le foto e i testi che guarda vengono inviati al servizio dell'assistente."):
            lay.addWidget(self._label("•  " + text))
        lay.addWidget(self._label("Ti serve un assistente installato su questo computer, con il suo account. È una funzione "
                                  "in prova.", "Hint"))
        lay.addStretch()
        return page

    def _page_link(self) -> QWidget:
        page, lay = self._page(1, "Claude e ScrolleR Studio collegati", "Si fa una volta sola",
                               "Scegli il programma che usi. Se non sai quale, è Claude Desktop: l'app di Claude installata su "
                               "questo computer (si scarica da claude.ai/download). Il sito nel browser non basta.")
        self.apps, bar = self._segments(("Claude Desktop", "Claude Code", "Altri"), self._show_app)
        lay.addLayout(bar)
        self.app_stack = QStackedWidget()

        desktop = QWidget()
        d = QVBoxLayout(desktop)
        d.setContentsMargins(0, 4, 0, 0)
        d.setSpacing(8)
        d.addWidget(self._label("1.  Premi il pulsante: aggiunge ScrolleR Studio alle impostazioni di Claude, senza cambiare "
                                "il resto."))
        self.btn_desktop = QPushButton("Aggiungi a Claude Desktop")
        self.btn_desktop.clicked.connect(self._add_to_desktop)
        d.addWidget(self.btn_desktop, 0, Qt.AlignmentFlag.AlignLeft)
        self.lbl_desktop = self._label("", "SelName")
        self.lbl_desktop.hide()
        d.addWidget(self.lbl_desktop)
        d.addWidget(self._label("2.  Chiudi Claude del tutto e riaprilo. " + (
            "Usa Claude → Esci: chiudere la finestra non basta." if IS_MAC else
            "Chiudere la finestra non basta: clic destro sulla sua icona vicino all'orologio, poi Esci.")))
        d.addStretch()

        code = QWidget()
        c = QVBoxLayout(code)
        c.setContentsMargins(0, 4, 0, 0)
        c.setSpacing(8)
        c.addWidget(self._label("1.  Copia questo comando e incollalo nel terminale. Se non usi il terminale, incollalo in "
                                "una sessione di Claude Code e chiedi di eseguirlo."))
        c.addLayout(self._code_row(claude_code_command()))
        c.addWidget(self._label("2.  Apri una sessione nuova di Claude Code: quelle già aperte non vedono il collegamento."))
        c.addStretch()

        other = QWidget()
        o = QVBoxLayout(other)
        o.setContentsMargins(0, 4, 0, 0)
        o.setSpacing(8)
        o.addWidget(self._label("Va bene ogni programma che accetta server MCP avviati sul computer. Di solito basta "
                                "aggiungere questo testo alla sua configurazione:"))
        o.addLayout(self._code_row(config_text()))
        o.addStretch()
        for w in (desktop, code, other):
            self.app_stack.addWidget(w)
        lay.addWidget(self.app_stack, 1)
        return page

    def _code_row(self, text: str) -> QHBoxLayout:
        row = QHBoxLayout()
        field = self._label(text.replace("\\", "\\\u200b"), "CodeBox")  # I percorsi lunghi vanno a capo dopo una barra
        field.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(field, 1)
        row.addWidget(self._copy_button(lambda: text), 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _page_switch(self) -> QWidget:
        page, lay = self._page(2, "Il collegamento si accende dal menu File, Assistente AI", "Si fa ogni volta che apri l'app",
                               "Il collegamento parte sempre spento, così decidi tu quando un assistente può lavorare.")
        self.btn_switch = QPushButton()
        self.btn_switch.clicked.connect(self.window_.act_assistant.trigger)
        lay.addWidget(self.btn_switch, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self._label("Se vuoi, scegli anche (spegnendo il collegamento si dimenticano):", "FieldLabel"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        self.choices = []
        for r, (name, action) in enumerate((("Cartella di foto", self.window_.act_assistant_photos),
                                            ("Cartella in cui esportare", self.window_.act_assistant_export),
                                            ("Progetto modello", self.window_.act_assistant_model))):
            value = QLabel()
            value.setObjectName("Hint")
            b = QPushButton("Scegli…")
            b.setAccessibleName(f"{name}: scegli")
            b.clicked.connect(action.trigger)
            grid.addWidget(QLabel(name), r, 0)
            grid.addWidget(value, r, 1)
            grid.addWidget(b, r, 2)
            self.choices.append((value, b))
        lay.addLayout(grid)
        lay.addStretch()
        return page

    def _page_chat(self) -> QWidget:
        page, lay = self._page(3, "Scrivi una richiesta e il carosello compare in ScrolleR Studio", "Scrivi come parleresti",
                               "Nomina sempre ScrolleR Studio, così l'assistente sa dove lavorare. Per iniziare:")
        for text in EXAMPLES:
            row = QHBoxLayout()
            row.addWidget(self._label(text), 1)
            row.addWidget(self._copy_button(lambda t=text: t), 0, Qt.AlignmentFlag.AlignTop)
            lay.addLayout(row)
        lay.addStretch()
        return page

    # ---------- Uso ----------
    def show_step(self, step: int):
        self.stack.setCurrentIndex(step)
        self.tabs.button(step).setChecked(True)
        self.btn_back.setEnabled(step > 0)
        self.btn_next.setText("Chiudi" if step == len(self.STEPS) - 1 else "Avanti")

    def _next(self):
        if self.stack.currentIndex() == len(self.STEPS) - 1:
            self.close()
        else:
            self.show_step(self.stack.currentIndex() + 1)

    def _show_app(self, i: int):
        self.app_stack.setCurrentIndex(i)
        self.apps.button(i).setChecked(True)

    def _add_to_desktop(self):
        try:
            added = add_to_claude_desktop()
        except LinkError as e:
            QMessageBox.warning(self, "Claude Desktop non collegato", str(e))
            return
        self.lbl_desktop.setText("✓  Aggiunto. Ora chiudi e riapri Claude." if added else "✓  Era già stato aggiunto.")
        self.lbl_desktop.show()

    def refresh(self):
        """Riporta com'è adesso il collegamento: acceso o no, cartelle scelte, ultima richiesta arrivata."""
        w = self.window_
        on = w._assistant_server is not None
        if not on:
            state = "○  Collegamento spento"
        elif w._assistant_last is None:
            state = "●  Acceso: aspetta la prima richiesta"
        else:
            state = f"✓  L'assistente è collegato (ultima richiesta alle {time.strftime('%H:%M', w._assistant_last)})"
        self.lbl_state.setText(state)
        self.btn_switch.setText("Spegni il collegamento" if on else "Accendi il collegamento")
        self.btn_switch.setObjectName("" if on else "Primary")
        self.btn_switch.style().unpolish(self.btn_switch)
        self.btn_switch.style().polish(self.btn_switch)
        self.pictures[2].on = on
        self.pictures[2].update()
        self.choices[0][1].setText("Aggiungi…" if w._assistant_folders else "Scegli…")  # Le cartelle di foto si sommano
        for (value, button), names in zip(self.choices, w._assistant_chosen()):
            text = ", ".join(names) or ("Nessuna scelta" if on else "Prima accendi il collegamento")
            value.setText(value.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 300))
            value.setToolTip(text if names else "")
            button.setEnabled(on)
