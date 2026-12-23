"""Widget personalizzati dell'interfaccia."""
from PyQt6.QtCore import Qt, QEvent, QObject, QPoint, QRect, QRectF, QPointF, pyqtSignal, QSize
from PyQt6.QtGui import QPainter, QPen, QColor, QFont, QIcon, QPolygonF, QFontMetricsF, QTextCursor, QValidator
from PyQt6.QtWidgets import (
    QFrame, QAbstractButton, QCheckBox, QStyledItemDelegate, QStyleOptionViewItem, QStyle, QListWidget, QWidget, QGridLayout, QToolButton,
    QButtonGroup, QColorDialog, QApplication, QComboBox, QAbstractSlider, QAbstractSpinBox, QScrollBar,
    QAbstractScrollArea, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout
)

from scrollr.config import LIBRARY_MIME, VIDEO_SUPPORTED, is_video

from scrollr.icons import color_wheel_icon, icon_pixmap, no_color_icon, swatch_icon
from scrollr.theme import SWATCHES, THEME, ui_font


# ================= ROTELLA DEL MOUSE =================
class InputGuard(QObject):
    """
    La rotella non cambia menu a tendina, slider e caselle numeriche passandoci sopra (così scorrendo
    il pannello non si cambiano per sbaglio pagine o impostazioni): fa scorrere il pannello che li contiene.
    I valori si cambiano con clic, trascinamento o tastiera.
    I pulsanti raggiunti con la tastiera si segnano (proprietà «kbfocus») e il foglio di stile li contorna di blu:
    con il mouse il contorno non serve.
    """
    KEYBOARD = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)

    @classmethod
    def _mark_focus(cls, button: QAbstractButton, event):
        on = event.type() == QEvent.Type.FocusIn and event.reason() in cls.KEYBOARD
        if bool(button.property("kbfocus")) != on:
            button.setProperty("kbfocus", on)
            button.style().unpolish(button)
            button.style().polish(button)
            button.update()

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            if isinstance(obj, QAbstractButton):
                self._mark_focus(obj, event)
            return False
        if kind != QEvent.Type.Wheel or not isinstance(obj, (QComboBox, QAbstractSlider, QAbstractSpinBox)) \
                or isinstance(obj, QScrollBar):
            return False
        parent = obj.parentWidget()
        while parent is not None and not isinstance(parent, QAbstractScrollArea):
            parent = parent.parentWidget()
        if parent is not None:
            bar = parent.verticalScrollBar()
            if bar.isVisible():
                QApplication.sendEvent(bar, event)
        return True


# ================= WIDGET PERSONALIZZATI =================
class ToggleSwitch(QCheckBox):
    """Casella di spunta compatta in stile pannello Adobe (quadratino blu con segno di spunta)."""
    BOX = 14

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = False

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(self.BOX + 8 + fm.horizontalAdvance(self.text()), max(self.BOX + 6, fm.height() + 6))

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        y = (self.height() - self.BOX) / 2.0
        box = QRectF(0.5, y + 0.5, self.BOX - 1, self.BOX - 1)
        on = self.isChecked()
        if on:
            fill = QColor(THEME["accent_hover"] if self._hover else THEME["accent"])
            border = fill
        else:
            fill = QColor(THEME["field"])
            border = QColor(THEME["text"] if self._hover else THEME["outline_hover"])
        if not self.isEnabled():
            fill.setAlphaF(0.4)
            border.setAlphaF(0.4)
        p.setPen(QPen(border, 1.0))
        p.setBrush(fill)
        p.drawRoundedRect(box, 2, 2)
        if on:
            tick = QPen(QColor(THEME["accent_ink"]), 1.8)
            tick.setCapStyle(Qt.PenCapStyle.RoundCap)
            tick.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(tick)
            p.drawPolyline(QPolygonF([QPointF(3.5, y + 7.2), QPointF(6.0, y + 9.8), QPointF(10.6, y + 4.4)]))
        p.setPen(QColor(THEME["text"] if self.isEnabled() else THEME["faint"]))
        p.drawText(QRectF(self.BOX + 8, 0, self.width() - self.BOX - 8, self.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        if self.hasFocus():
            p.setPen(QPen(QColor(THEME["accent"]), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box.adjusted(-2, -2, 2, 2), 3, 3)
        p.end()


class LibraryListWidget(QListWidget):
    """
    Miniature della libreria: si riordinano trascinandole e si possono trascinare sulla tela.
    Nel trascinamento c'è anche l'elenco dei percorsi (formato interno, non file veri: così
    rilasciandole fuori dall'app non si copiano file per sbaglio).
    """

    CELL = 86      # Misura di partenza di una casella (miniatura + spazio)
    MIN_COLS = 3   # Colonne minime: con poco spazio le caselle si stringono invece di perdere una colonna

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_cells()

    def _fit_cells(self):
        """
        Caselle larghe quanto serve per riempire la riga, con almeno MIN_COLS colonne. Lo spazio della
        barra di scorrimento si tiene sempre da parte: così il numero di colonne non cambia quando la barra
        compare o sparisce (per esempio selezionando una foto, che allunga il pannello).
        """
        # QListView va a capo prima del bordo (tiene da parte lo spazio della barra anche quando non c'è):
        # si lascia il doppio della barra più un pixel, così la terza colonna non va mai a capo
        bar = max(self.verticalScrollBar().sizeHint().width(),
                  self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, self))
        width = self.width() - 2 * self.frameWidth() - 2 * bar - 1
        if width <= 0:
            return
        cols = max(self.MIN_COLS, width // self.CELL)
        cell = max(40, width // cols)
        if self.gridSize().width() != cell:
            self.setGridSize(QSize(cell, cell))
            self.setIconSize(QSize(cell - 6, cell - 6))

    def mimeData(self, items):
        data = super().mimeData(items)
        paths = [it.data(Qt.ItemDataRole.UserRole) for it in items]
        data.setData(LIBRARY_MIME, "\n".join(p for p in paths if p).encode("utf-8"))
        return data


class LibraryCheckDelegate(QStyledItemDelegate):
    """
    Miniatura (libreria, pagine da esportare o riordinare). Quando è scelta ha un contorno blu disegnato sopra
    il suo bordo e, con `badge`, un segno di spunta: lo sfondo della casella resterebbe nascosto dietro la foto.
    """

    def __init__(self, parent=None, on_canvas=None, badge: bool = True):
        super().__init__(parent)
        self._on_canvas = on_canvas
        self._badge = badge

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if not option.text:  # Solo la foto (libreria): al centro della casella, non addossata a sinistra
            option.decorationPosition = QStyleOptionViewItem.Position.Top
            option.decorationAlignment = Qt.AlignmentFlag.AlignCenter

    def sizeHint(self, option, index) -> QSize:
        view = self.parent()
        if isinstance(view, LibraryListWidget):
            return view.gridSize()  # La casella segue la larghezza del pannello, e la foto con lei
        return super().sizeHint(option, index)

    def _photo_rect(self, option, index) -> QRectF:
        """Dove sta la miniatura dentro la casella."""
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        area = style.subElementRect(QStyle.SubElement.SE_ItemViewItemDecoration, opt, opt.widget)
        size = opt.icon.actualSize(opt.decorationSize)
        return QRectF(QStyle.alignedRect(opt.direction, opt.decorationAlignment, size, area))

    def paint(self, painter: QPainter, option, index):
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        plain = QStyleOptionViewItem(option)
        plain.state &= ~(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver)
        super().paint(painter, plain, index)
        r = self._photo_rect(option, index)
        if selected or hover:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            width = 3.0 if selected else 1.5
            painter.setPen(QPen(QColor(THEME["accent"] if selected else THEME["outline_hover"]), width))
            half = width / 2.0
            painter.drawRoundedRect(r.adjusted(half, half, -half, -half), 2, 2)
            if selected:  # Filo scuro tra il contorno e la foto: si stacca anche su un cielo blu
                painter.setPen(QPen(QColor(THEME["field"]), 1.0))
                painter.drawRect(r.adjusted(3.5, 3.5, -3.5, -3.5))
            painter.restore()
        path = index.data(Qt.ItemDataRole.UserRole)
        if not isinstance(path, str):
            path = None  # Elenchi di pagine (Esporta): lì c'è il numero della pagina
        if path and is_video(path):
            # Video: pallino scuro con il triangolo «play» in alto a sinistra
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            dot = QRectF(r.left() + 6, r.top() + 6, 18, 18)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 175))
            painter.drawEllipse(dot)
            painter.setBrush(QColor("#FFFFFF"))
            x, y = dot.x(), dot.y()
            painter.drawPolygon(QPolygonF([QPointF(x + 7, y + 5), QPointF(x + 13.5, y + 9), QPointF(x + 7, y + 13)]))
            painter.restore()
        if self._on_canvas is not None and path and self._on_canvas(path):
            # Etichetta "sulla tela" per le foto già usate nel collage
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            font = ui_font(9, QFont.Weight.DemiBold)
            painter.setFont(font)
            label = "sulla tela"
            w = QFontMetricsF(font).horizontalAdvance(label) + 10
            pill = QRectF(r.left() + 6, r.bottom() - 20, w, 14)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 175))
            painter.drawRoundedRect(pill, 7, 7)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)
            painter.restore()
        if not selected or not self._badge:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        badge = QRectF(r.right() - 23, r.top() + 6, 17, 17)
        painter.setPen(QPen(QColor("#FFFFFF"), 1.5))
        painter.setBrush(QColor(THEME["accent"]))
        painter.drawEllipse(badge)
        tick = QPen(QColor("#FFFFFF"), 2.0)
        tick.setCapStyle(Qt.PenCapStyle.RoundCap)
        tick.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(tick)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        x, y = badge.x(), badge.y()
        painter.drawPolyline(QPolygonF([QPointF(x + 4.5, y + 8.8), QPointF(x + 7.4, y + 11.6), QPointF(x + 12.6, y + 5.8)]))
        painter.restore()


class PanelScroll(QScrollArea):
    """
    Pannello laterale che scorre in verticale. Non diventa mai più stretto del suo contenuto (più la barra di
    scorrimento): così niente resta tagliato a destra, qualunque siano il carattere e lo zoom dello schermo.
    """

    def __init__(self, content: QWidget, width: int, max_width: int, parent=None):
        super().__init__(parent)
        self._base = width
        self.setMaximumWidth(max_width)
        self.setMinimumWidth(width)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(content)
        content.installEventFilter(self)

    def fit_width(self):
        need = self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width()
        width = min(self.maximumWidth(), max(self._base, need))
        if width != self.minimumWidth():
            self.setMinimumWidth(width)

    def eventFilter(self, obj, event):
        if obj is self.widget() and event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Show, QEvent.Type.Resize):
            self.fit_width()
        return super().eventFilter(obj, event)


class OptionsBar(QWidget):
    """Barra in alto. Se la finestra è stretta i pulsanti di `compact` restano con la sola icona, e niente si taglia."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.compact: list = []   # Pulsanti che possono perdere la scritta (il nome resta nel suggerimento)
        self._saved = 0           # Larghezza guadagnata togliendo le scritte (0 = scritte in vista)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def event(self, event):
        done = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            self.fit()
        return done

    def _set_style(self, style: Qt.ToolButtonStyle):
        for b in self.compact:
            b.setToolButtonStyle(style)
        self.layout().invalidate()

    def fit(self):
        if self.layout() is None or not self.compact:
            return
        now = self.layout().sizeHint().width()
        narrow = now + self._saved > self.width()
        if narrow and not self._saved:
            self._set_style(Qt.ToolButtonStyle.ToolButtonIconOnly)
            self._saved = max(1, now - self.layout().sizeHint().width())
        elif not narrow and self._saved:
            self._saved = 0
            self._set_style(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)


class StatusHint(QLabel):
    """
    Suggerimento della barra di stato, fatto di frasi separate da tre spazi: con poco posto si vedono solo le frasi
    che ci stanno per intero, senza parole tagliate. Tutto il testo resta nel suggerimento al passaggio del mouse.
    """
    GAP = "   "

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StatusText")
        self.setMinimumWidth(1)
        self._full = ""

    def setText(self, text: str):
        self._full = text
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        parts = self._full.split(self.GAP)
        fm = self.fontMetrics()
        room = self.width() - 14  # Margini della scritta nella barra (vedi #StatusText)
        while len(parts) > 1 and fm.horizontalAdvance(self.GAP.join(parts)) > room:
            parts.pop()
        shown = fm.elidedText(self.GAP.join(parts), Qt.TextElideMode.ElideRight, max(0, room))
        super().setText(shown)
        self.setToolTip(self._full if shown != self._full else "")


class DropZone(QFrame):
    """Stato vuoto della libreria: area tratteggiata cliccabile che invita a caricare le foto."""
    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(120)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon = icon_pixmap("image", THEME["muted"], 34)
        self._hover = False

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pen = QPen(QColor(THEME["accent"] if self._hover else THEME["edge"]), 1.0, Qt.PenStyle.DashLine)
        pen.setDashPattern([3, 3])
        p.setPen(pen)
        p.setBrush(QColor(THEME["field"]))
        p.drawRoundedRect(r, 3, 3)
        c = r.center()
        p.drawPixmap(QPointF(c.x() - 17, c.y() - 52), self._icon)
        p.setPen(QColor(THEME["text"]))
        p.setFont(ui_font(13, QFont.Weight.DemiBold))
        p.drawText(QRectF(r.left(), c.y() - 12, r.width(), 22), Qt.AlignmentFlag.AlignHCenter, "Trascina qui foto e video" if VIDEO_SUPPORTED else "Trascina qui le foto")
        p.setPen(QColor(THEME["muted"]))
        p.setFont(ui_font(11))
        p.drawText(QRectF(r.left() + 16, c.y() + 12, r.width() - 32, 40),
                   Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
                   "oppure clicca per sceglierle dal PC.\nNessun limite di numero.")
        p.end()


class ColorSwatchRow(QWidget):
    """
    Colori rapidi in griglia, più «Nessuno» (trasparente, se allow_none) e «Altro…» (selettore completo,
    con trasparenza). Il campione del colore attuale resta acceso; emette color_picked(QColor).
    """
    color_picked = pyqtSignal(QColor)
    COLUMNS = 7

    def __init__(self, title: str, allow_none: bool = False, parent=None):
        super().__init__(parent)
        self._title = title
        self._current = QColor("#FFFFFF")
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._chips = []  # (pulsante, colore o None = nessuno)
        entries = ([None] if allow_none else []) + [QColor(c) for c in SWATCHES]
        for i, color in enumerate(entries):
            chip = self._chip(no_color_icon(18) if color is None else swatch_icon(color, 18),
                              "Nessuno (trasparente)" if color is None else color.name().upper())
            chip.setCheckable(True)
            chip.clicked.connect(lambda _c=False, col=color: self._pick(QColor(0, 0, 0, 0) if col is None else QColor(col)))
            self._group.addButton(chip)
            self._chips.append((chip, color))
            grid.addWidget(chip, i // self.COLUMNS, i % self.COLUMNS)
        self._more = self._chip(color_wheel_icon(18), "Altro colore…  (anche semitrasparente)")
        self._more.setCheckable(True)
        self._group.addButton(self._more)
        self._more.clicked.connect(self._pick_custom)
        n = len(entries)
        grid.addWidget(self._more, n // self.COLUMNS, n % self.COLUMNS)
        grid.setColumnStretch(self.COLUMNS, 1)  # Campioni vicini, allineati a sinistra

    @staticmethod
    def _chip(icon, tooltip: str) -> QToolButton:
        chip = QToolButton()
        chip.setObjectName("ColorChip")
        chip.setIcon(icon)
        chip.setIconSize(QSize(18, 18))
        chip.setFixedSize(24, 24)
        chip.setToolTip(tooltip)
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        return chip

    def set_color(self, color: QColor):
        """Mostra il colore attuale (senza emettere segnali)."""
        self._current = QColor(color)
        match = self._more  # Colore scelto col selettore: resta acceso «Altro colore»
        for chip, c in self._chips:
            if (c is None and color.alpha() == 0) or (c is not None and color.alpha() == 255 and c.rgb() == color.rgb()):
                match = chip
                break
        match.setChecked(True)

    def _pick(self, color: QColor):
        self.set_color(color)
        self.color_picked.emit(color)

    def _pick_custom(self):
        start = self._current if self._current.alpha() > 0 else QColor(self._current.red(), self._current.green(),
                                                                       self._current.blue(), 255)
        col = QColorDialog.getColor(start, self, self._title, QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if col.isValid():
            self._pick(col)
        else:
            self.set_color(self._current)  # Annullato: torna acceso il campione di prima


# ================= BARRA SULLA SELEZIONE =================
class PageNotePopup(QFrame):
    """
    Riquadro per scrivere la nota di una pagina. Si chiude cliccando fuori, con «Fatto», Esc o Ctrl+Invio, e in
    ogni caso tiene quello che si è scritto: `finished` porta il testo (vuoto = nota tolta).
    """
    finished = pyqtSignal(str)

    def __init__(self, title: str, text: str, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("NotePopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._done = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        head = QLabel(title)
        head.setObjectName("NoteTitle")
        lay.addWidget(head)
        self.edit = QPlainTextEdit(text)
        self.edit.setPlaceholderText("Es. aggiungere la foto del tramonto, schiarire i colori…")
        self.edit.setTabChangesFocus(True)
        self.edit.setMinimumWidth(300)
        self.edit.setFixedHeight(130)
        lay.addWidget(self.edit)
        row = QHBoxLayout()
        row.setSpacing(8)
        hint = QLabel("Non si esporta")
        hint.setObjectName("NoteHint")
        row.addWidget(hint)
        row.addStretch()
        if text:
            remove = QPushButton("Elimina")
            remove.setObjectName("Danger")
            remove.clicked.connect(self._remove)
            row.addWidget(remove)
        done = QPushButton("Fatto")
        done.setObjectName("Primary")
        done.clicked.connect(self.close)
        row.addWidget(done)
        lay.addLayout(row)

    def show_near(self, anchor: QRect, screen: QRect):
        """Sotto `anchor` (sopra, se sotto non c'è posto), allineato al suo lato destro e dentro lo schermo."""
        self.adjustSize()
        x = max(screen.left() + 8, min(anchor.right() - self.width() + 1, screen.right() - self.width() - 8))
        y = anchor.bottom() + 6
        if y + self.height() > screen.bottom() - 8:
            y = max(screen.top() + 8, anchor.top() - self.height() - 6)
        self.move(QPoint(x, y))
        self.show()
        self.edit.setFocus()
        self.edit.moveCursor(QTextCursor.MoveOperation.End)

    def _remove(self):
        self.edit.clear()
        self.close()

    def keyPressEvent(self, event):
        # Esc e Ctrl+Invio arrivano qui dal campo di testo, che non li usa
        if event.key() == Qt.Key.Key_Escape or (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                                                and event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.close()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):
        super().hideEvent(event)
        if not self._done:
            self._done = True
            self.finished.emit(self.edit.toPlainText())


class SelectionBar(QFrame):
    """
    Barra che compare accanto agli elementi selezionati sulla tela, con le azioni più usate
    (ruota, livello, ritaglia, blocca, duplica, elimina…). La posizione la decide la finestra.
    """
    pointer_released = pyqtSignal()  # Rilasciato un tasto del mouse ovunque: la barra può ricomparire

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SelectionBar")
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(4, 3, 4, 3)
        self._lay.setSpacing(1)
        self.buttons: dict = {}
        self._sequence: list = []  # ("btn", chiave) o ("sep", widget), nell'ordine della barra
        QApplication.instance().installEventFilter(self)
        self.hide()

    def add(self, key: str, icon: QIcon, tip: str, slot, checkable: bool = False) -> QToolButton:
        btn = QToolButton(self)
        btn.setObjectName("SelBarButton")
        btn.setIcon(icon)
        btn.setIconSize(QSize(18, 18))
        btn.setFixedSize(30, 28)
        btn.setToolTip(tip)
        btn.setCheckable(checkable)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # La tastiera resta alla tela (frecce, Canc…)
        btn.clicked.connect(lambda _c=False: slot())
        self._lay.addWidget(btn)
        self.buttons[key] = btn
        self._sequence.append(("btn", key))
        return btn

    def add_separator(self):
        sep = QFrame(self)
        sep.setObjectName("SelBarSep")
        sep.setFixedSize(1, 18)
        self._lay.addSpacing(3)
        self._lay.addWidget(sep)
        self._lay.addSpacing(3)
        self._sequence.append(("sep", sep))

    def show_only(self, keys):
        """Mostra solo i pulsanti indicati; i separatori solo tra due gruppi con pulsanti visibili."""
        keys = set(keys)
        for key, btn in self.buttons.items():
            btn.setVisible(key in keys)
        seen_before = False
        pending = None
        for kind, item in self._sequence:
            if kind == "sep":
                if pending is not None:
                    pending.setVisible(False)
                pending = item if seen_before else None
                item.setVisible(False)
            elif item in keys:
                if pending is not None:
                    pending.setVisible(True)
                    pending = None
                seen_before = True
        self.adjustSize()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonRelease:
            self.pointer_released.emit()
        return False


# ================= VALORE DEGLI SLIDER =================
class ValueSpin(QSpinBox):
    """
    Valore di uno slider che si può anche scrivere: clic, numero, Invio (o clic altrove).
    Ha l'aspetto dell'etichetta del valore; con `signed` i positivi mostrano il «+».
    """

    def __init__(self, lo: int, hi: int, suffix: str = "", signed: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("ValueChip")
        self._signed = signed
        self.setRange(lo, hi)
        self.setSuffix(suffix)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setKeyboardTracking(False)  # Il valore vale con Invio, non a ogni cifra
        self.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setToolTip("Scrivi un valore e premi Invio")
        fm = self.fontMetrics()
        widest = max(fm.horizontalAdvance(self.textFromValue(v) + suffix) for v in (lo, hi))
        self.setFixedWidth(max(44, widest + 18))
        self.editingFinished.connect(self.clearFocus)  # Poi la tastiera torna alla tela

    def textFromValue(self, v: int) -> str:
        return f"{v:+d}" if self._signed and v > 0 else str(v)

    def _number(self, text: str) -> str:
        text = text.strip()
        if self.suffix() and text.endswith(self.suffix().strip()):
            text = text[: -len(self.suffix().strip())]
        return text.strip().replace("−", "-").replace(",", ".")

    def valueFromText(self, text: str) -> int:
        try:
            return int(round(float(self._number(text))))
        except ValueError:
            return self.value()

    def validate(self, text: str, pos: int):
        t = self._number(text)
        if t in ("", "-", "+"):
            return QValidator.State.Intermediate, text, pos
        try:
            float(t)
        except ValueError:
            return QValidator.State.Invalid, text, pos
        return QValidator.State.Acceptable, text, pos


class FollowEnabled(QObject):
    """`dst` si accende e si spegne insieme a `src` (es. il valore scritto insieme al suo slider)."""

    def __init__(self, src: QWidget, dst: QWidget):
        super().__init__(src)
        self._dst = dst
        src.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.EnabledChange:
            self._dst.setEnabled(obj.isEnabled())
        return False
