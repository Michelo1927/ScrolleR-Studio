"""Costruzione dell'interfaccia: barre, strumenti, azioni e helper per i widget."""
import os
from typing import Dict, Optional

from PyQt6.QtCore import Qt, QRectF, QSize, QKeyCombination, QUrl
from PyQt6.QtGui import QPixmap, QPainter, QPen, QColor, QAction, QActionGroup, QIcon, QKeySequence, QDesktopServices
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QComboBox, QSpinBox, QSlider, QFrame,
    QMenu, QSplitter, QToolButton, QScrollArea, QAbstractSpinBox, QSizePolicy, QMessageBox, QStackedWidget
)

from scrollr import __version__
from scrollr.config import REPO_URL, VIDEO_SUPPORTED
from scrollr.dialogs import ShortcutsDialog
from scrollr.icons import icon_pixmap, make_icon
from scrollr.keys import HISTORY_KEY, kb
from scrollr.theme import THEME


class UiMixin:
    """Costruzione dell'interfaccia: barre, strumenti, azioni e helper per i widget."""

    # ================= COSTRUZIONE INTERFACCIA =================
    @staticmethod
    def _label(text: str, obj: str = "FieldLabel") -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName(obj)
        return lbl

    @staticmethod
    def _vsep() -> QFrame:
        sep = QFrame()
        sep.setObjectName("VSep")
        sep.setFixedSize(1, 22)
        return sep

    @staticmethod
    def _divider() -> QFrame:
        div = QFrame()
        div.setObjectName("Divider")
        div.setFixedHeight(1)
        return div

    def _icon_button(self, icon: str, tooltip: str, slot, text: str = "", obj: str = "IconButton") -> QToolButton:
        btn = QToolButton()
        btn.setObjectName(obj)
        btn.setIcon(make_icon(icon, THEME["text"]))
        btn.setIconSize(QSize(18, 18))
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if text:
            btn.setText(text)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        if obj == "SoftButton":
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.clicked.connect(slot)
        return btn

    def _button(self, text: str, slot, icon: Optional[str] = None, obj: Optional[str] = None,
                tooltip: str = "") -> QPushButton:
        btn = QPushButton(text)
        if obj:
            btn.setObjectName(obj)
        if icon:
            color = THEME["accent_ink"] if obj == "Primary" else THEME["danger"] if obj == "Danger" else THEME["text"]
            btn.setIcon(make_icon(icon, color, 16))
            btn.setIconSize(QSize(16, 16))
        if tooltip:
            btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _section_header(self, layout, title: str, trailing: Optional[QWidget] = None):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self._label(title, "SectionTitle"))
        row.addStretch()
        if trailing is not None:
            row.addWidget(trailing)
        layout.addLayout(row)

    def _scroll_panel(self, content: QWidget, width: int, max_width: int) -> QScrollArea:
        """Pannello laterale che scorre in verticale; trascinandone il bordo si allarga da `width` a `max_width`."""
        scroll = QScrollArea()
        scroll.setObjectName("PanelScroll")
        scroll.setWidget(content)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(width)
        scroll.setMaximumWidth(max_width)
        scroll.viewport().setAutoFillBackground(False)
        content.setObjectName("Panel")
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        return scroll

    @staticmethod
    def _styled(widget: QWidget, obj: str) -> QWidget:
        widget.setObjectName(obj)
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        return widget

    def _dock(self, title: str, content: QWidget) -> QWidget:
        """Pannello agganciato con intestazione a scheda, come i pannelli di Photoshop."""
        dock = self._styled(QWidget(), "Dock")
        lay = QVBoxLayout(dock)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        header = self._styled(QWidget(), "DockHeader")
        header.setFixedHeight(28)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        tab = self._label(title, "DockTab")
        tab.setFixedHeight(28)
        hl.addWidget(tab)
        hl.addStretch()
        lay.addWidget(header)
        lay.addWidget(content, 1)
        # Il pannello non va oltre il suo contenuto: allargandolo non resta una fascia vuota a lato
        dock.setMinimumWidth(content.minimumWidth())
        dock.setMaximumWidth(content.maximumWidth())
        return dock

    def _build_tool_strip(self) -> QWidget:
        """
        Colonna strumenti a sinistra: tutte le azioni sulle foto della tela, ognuna con icona ED etichetta.
        I pulsanti che richiedono una selezione si spengono quando non servono (vedi _update_tool_states).
        """
        strip = self._styled(QWidget(), "ToolStrip")
        strip.setFixedWidth(76)
        lay = QVBoxLayout(strip)
        lay.setContentsMargins(4, 6, 4, 8)
        lay.setSpacing(1)
        groups = [
            ("Inserisci", [
                ("text", "Testo", kb("Aggiungi un testo sulla tela: titolo, didascalia, numero (Ctrl+T)"), self.add_text),
                ("shape", "Forma", "Aggiungi una forma: rettangolo, cerchio, stella, linea, freccia…", lambda: None),
            ]),
            ("Ordine", [
                ("shuffle", "Rimescola", "Cambia a caso quale foto va in quale posizione", self.shuffle_canvas_photos),
                ("swap", "Scambia", kb("Scambia di posto le 2 foto selezionate\n(Ctrl+clic per selezionare la seconda)"),
                 self.swap_two_selected_photos),
            ]),
            ("Ruota", [
                ("rot_left", "90° sx", "Ruota la foto di 90° a sinistra", lambda: self._rotate_selected_by(-90)),
                ("rot_right", "90° dx", "Ruota la foto di 90° a destra", lambda: self._rotate_selected_by(90)),
                ("level", "Dritta", "Raddrizza la foto (angolo 0°)", lambda: self._set_selected_rotation(0)),
            ]),
            ("Livello", [
                ("front", "Davanti", "Porta la foto sopra le altre", self._bring_to_front),
                ("back", "Dietro", "Manda la foto sotto le altre", self._send_to_back),
            ]),
            ("Foto", [
                ("duplicate", "Duplica", kb("Crea una copia della foto (Ctrl+D)"), self._duplicate_selected),
                ("trash", "Elimina", kb("Togli la foto dalla tela (Canc)"), self._delete_selected),
            ]),
        ]
        self._tool_buttons: Dict[str, QToolButton] = {}
        for gi, (caption, items) in enumerate(groups):
            if gi:
                lay.addSpacing(3)
                sep = self._styled(QFrame(), "ToolSep")
                sep.setFixedHeight(1)
                lay.addWidget(sep)
                lay.addSpacing(2)
            cap = self._label(caption, "ToolCaption")
            cap.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            lay.addWidget(cap)
            for icon, text, tip, slot in items:
                btn = self._icon_button(icon, tip, slot, text, obj="ToolButton")
                color = THEME["danger"] if icon == "trash" else THEME["text"]
                btn.setIcon(make_icon(icon, color, 18))
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                if icon == "trash":
                    btn.setProperty("danger", True)
                btn.setFixedSize(66, 44)
                if icon == "shape":
                    # Un clic apre l'elenco delle forme
                    shape_menu = QMenu(btn)
                    self._fill_shape_menu(shape_menu)
                    btn.setMenu(shape_menu)
                    btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
                lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)
                self._tool_buttons[icon] = btn
        lay.addStretch()
        return strip

    def _update_tool_states(self):
        """Accende solo gli strumenti utilizzabili adesso, e spiega nella barra di stato cosa serve."""
        if not hasattr(self, "_tool_buttons"):
            return
        n_sel = len(self._selected_elements())
        n_photos_sel = len(self._selected_photos())
        n_canvas = len(self.get_canvas_photos())
        for icon, btn in self._tool_buttons.items():
            if icon in ("text", "shape"):
                btn.setEnabled(True)
            elif icon == "shuffle":
                btn.setEnabled(n_canvas >= 2)
            elif icon == "swap":
                btn.setEnabled(n_photos_sel == 2)
            else:
                btn.setEnabled(n_sel > 0)

    def _build_document_area(self) -> QWidget:
        """Finestra documento: scheda col nome del progetto e zoom sopra la tela."""
        area = self._styled(QWidget(), "DocArea")
        lay = QVBoxLayout(area)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        tabs = self._styled(QWidget(), "DocTabBar")
        tabs.setFixedHeight(28)
        tl = QHBoxLayout(tabs)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        self.lbl_doc_tab = self._label("", "DocTab")
        self.lbl_doc_tab.setFixedHeight(28)
        tl.addWidget(self.lbl_doc_tab)
        tl.addStretch()
        lay.addWidget(tabs)
        # In fila (una sola vista sulla striscia) oppure a scacchiera (una vista per pagina)
        self.canvas_stack = QStackedWidget()
        self.canvas_stack.addWidget(self.view)
        self.canvas_stack.addWidget(self.page_grid)
        lay.addWidget(self.canvas_stack, 1)
        return area

    def _update_doc_tab(self):
        if not hasattr(self, "lbl_doc_tab"):
            return
        name = os.path.basename(self.project_path) if self.project_path else "Senza titolo"
        star = "*" if self._history and self._is_dirty() else ""
        zoom = round(self._current_zoom() * 100)
        self.lbl_doc_tab.setText(f"{name} @ {zoom}% (RGB/8){star}")

    def _refresh_bg_swatches(self):
        """Il campione del pulsante Sfondo mostra il tipo di sfondo: colore, sfumatura o foto."""
        size = 16
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.5, 1.5, size - 3, size - 3)
        self.scene.paint_canvas_background(p, rect)
        p.setPen(QPen(QColor("#000000"), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(rect)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1.0))
        p.drawRect(QRectF(2.5, 2.5, size - 5, size - 5))
        p.end()
        self.btn_bg_color.setIcon(QIcon(pm))

    def _build_ui(self):
        central = self._styled(QWidget(), "Root")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        options = self._styled(QWidget(), "OptionsBar")
        options.setLayout(self._build_top_bar())
        root.addWidget(options)

        # Da sinistra: Libreria | colonna strumenti | documento | Proprietà
        workspace = QWidget()
        ws = QHBoxLayout(workspace)
        ws.setContentsMargins(0, 0, 0, 0)
        ws.setSpacing(0)
        ws.addWidget(self._build_tool_strip())
        ws.addWidget(self._build_document_area(), 1)

        # I due pannelli si allargano trascinandone il bordo (la larghezza scelta si ricorda)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(3)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._dock("Libreria", self._scroll_panel(self._build_left_panel(), 296, 640)))
        splitter.addWidget(workspace)
        splitter.addWidget(self._dock("Proprietà", self._scroll_panel(self._build_inspector(), 286, 520)))
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        self.main_splitter = splitter
        self._restore_panel_widths()
        root.addWidget(splitter, 1)
        self._refresh_bg_swatches()

        # Icona dell'app nell'angolo della barra dei menu
        badge = self._styled(QLabel(), "AppBadge")
        badge.setPixmap(icon_pixmap("logo", THEME["accent"], 18))
        badge.setFixedSize(30, 26)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setToolTip("ScrolleR Studio")
        self.menuBar().setCornerWidget(badge, Qt.Corner.TopLeftCorner)

    def _restore_panel_widths(self):
        """Larghezze dei pannelli Libreria e Proprietà dell'ultima volta (altrimenti le minime)."""
        left, right = 296, 286
        try:
            saved = self._settings().value("panel_widths")
            if saved:
                left, right = (int(v) for v in list(saved)[:2])
        except (TypeError, ValueError):
            pass
        left, right = min(max(left, 296), 640), min(max(right, 286), 520)
        # Il documento prende tutto il resto: i pannelli si fermano alle loro misure minima e massima
        self.main_splitter.setSizes([left, 100000, right])

    def _save_panel_widths(self):
        sizes = self.main_splitter.sizes()
        if len(sizes) == 3:
            self._settings().setValue("panel_widths", [sizes[0], sizes[2]])

    def _build_top_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setContentsMargins(10, 4, 10, 4)
        bar.setSpacing(8)

        tool = QLabel()
        tool.setPixmap(icon_pixmap("ratio", THEME["text"], 18))
        tool.setToolTip("Impostazioni del documento")
        bar.addWidget(tool)
        bar.addWidget(self._vsep())

        # Formato della pagina (3:4 di default)
        bar.addWidget(self._label("Formato"))
        self.combo_ratio = QComboBox()
        for label in self.ASPECT_RATIOS.keys():
            self.combo_ratio.addItem(label)
        self.combo_ratio.setCurrentIndex(0)
        self.combo_ratio.currentIndexChanged.connect(self._on_aspect_ratio_changed)
        bar.addWidget(self.combo_ratio)

        # Misure personalizzate L × A (visibili solo con "Personalizzato")
        self.custom_size_box = QWidget()
        custom_l = QHBoxLayout(self.custom_size_box)
        custom_l.setContentsMargins(0, 0, 0, 0)
        custom_l.setSpacing(6)
        self.spin_custom_w = QSpinBox()
        self.spin_custom_h = QSpinBox()
        for spin, val, tip in ((self.spin_custom_w, 1080, "Larghezza della pagina"), (self.spin_custom_h, 1440, "Altezza della pagina")):
            spin.setRange(200, 6000)
            spin.setValue(val)
            spin.setSuffix(" px")
            spin.setToolTip(tip)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setFixedWidth(78)
            spin.valueChanged.connect(lambda _v: self._custom_ratio_timer.start())
        custom_l.addWidget(self.spin_custom_w)
        custom_l.addWidget(self._label("×"))
        custom_l.addWidget(self.spin_custom_h)
        self.custom_size_box.setVisible(False)
        bar.addWidget(self.custom_size_box)

        bar.addSpacing(6)
        # Numero di pagine (1 = collage singolo, 2+ = carosello)
        bar.addWidget(self._label("Pagine"))
        self.spin_frames = QSpinBox()
        self.spin_frames.setRange(1, self.MAX_PAGES)
        self.spin_frames.setValue(1)
        self.spin_frames.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.spin_frames.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_frames.setFixedWidth(44)
        self.spin_frames.setToolTip("1 = un solo collage nel formato scelto.\n2 o più = carosello continuo da pubblicare a pagine.")
        self.spin_frames.valueChanged.connect(self._on_frames_changed)
        stepper = QHBoxLayout()
        stepper.setSpacing(2)
        self.btn_frames_less = self._icon_button("minus", "Una pagina in meno", lambda: self.spin_frames.stepBy(-1))
        self.btn_frames_more = self._icon_button("plus", "Una pagina in più", lambda: self.spin_frames.stepBy(1))
        stepper.addWidget(self.btn_frames_less)
        stepper.addWidget(self.spin_frames)
        stepper.addWidget(self.btn_frames_more)
        bar.addLayout(stepper)

        bar.addSpacing(6)
        self.btn_bg_color = QToolButton()
        self.btn_bg_color.setObjectName("IconButton")
        self.btn_bg_color.setText("Sfondo")
        self.btn_bg_color.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_bg_color.setToolTip("Sfondo della tela: tinta unita, sfumatura o foto sfocata")
        self.btn_bg_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bg_color.clicked.connect(self._open_background_dialog)
        bar.addWidget(self.btn_bg_color)

        bar.addSpacing(4)
        bar.addWidget(self._vsep())
        bar.addSpacing(4)

        # Guide e Snap come interruttori con icona
        self.chk_guides = self._icon_button("guides", "Mostra le linee di centro delle pagine e, sulle pagine 9:16, la zona sicura dei reel", self._toggle_guides, "Guide", "ToggleButton")
        self.chk_snap = self._icon_button("magnet", "Aggancia le foto a bordi e centri mentre le trascini", self._toggle_snap, "Aggancio", "ToggleButton")
        for btn, icon in ((self.chk_guides, "guides"), (self.chk_snap, "magnet")):
            btn.setCheckable(True)
            btn.setChecked(True)
            btn.setIcon(make_icon(icon, THEME["muted"], 18, on_color=THEME["accent"]))
            btn.clicked.disconnect()
        self.chk_guides.toggled.connect(self._toggle_guides)
        self.chk_snap.toggled.connect(self._toggle_snap)
        bar.addWidget(self.chk_guides)
        bar.addWidget(self.chk_snap)

        # Pagine in fila (come sempre) oppure a scacchiera, in griglia
        self.chk_grid_pages = self._icon_button(
            "grid", "Mostra le pagine a scacchiera, in righe e colonne, invece che tutte in fila.\n"
            "Cambia solo la vista: la tela e l'esportazione restano uguali.", lambda: None, "Scacchiera", "ToggleButton")
        self.chk_grid_pages.setCheckable(True)
        self.chk_grid_pages.setIcon(make_icon("grid", THEME["muted"], 18, on_color=THEME["accent"]))
        self.chk_grid_pages.toggled.connect(lambda on: self._set_page_view(on))
        bar.addWidget(self.chk_grid_pages)

        bar.addStretch()

        btn_preview = self._icon_button("phone", "Guarda le pagine una alla volta, come nel carosello (F5)",
                                        self.show_carousel_preview, "Anteprima")
        bar.addWidget(btn_preview)
        bar.addSpacing(4)

        # Formato file, qualità ed esportazione
        self.combo_format = QComboBox()
        self.combo_format.addItems(["PNG (massima qualità)", "JPG (file leggeri)"])
        self.combo_format.setToolTip("Tipo di file esportato.\nJPG pesa molto meno ed è ideale per Instagram.")
        bar.addWidget(self.combo_format)
        # Qualità JPG: compare solo scegliendo JPG (più alta = più dettagli e file più pesante)
        self.combo_jpg_quality = QComboBox()
        for value, text in ((100, "JPG massimo (100%)"), (95, "JPG molto alto (95%)"), (92, "JPG alto (92%)"),
                            (85, "JPG medio (85%)"), (75, "JPG leggero (75%)")):
            self.combo_jpg_quality.addItem(text, value)
        saved = self._settings().value("jpg_quality", 92, type=int)
        self.combo_jpg_quality.setCurrentIndex(min(range(self.combo_jpg_quality.count()),
                                                   key=lambda i: abs(self.combo_jpg_quality.itemData(i) - saved)))
        self.combo_jpg_quality.setToolTip("Qualità dei file JPG: più alta = più dettagli e file più pesanti.\n"
                                          "Alto (92%) va bene quasi sempre; con Leggero si possono vedere difetti.")
        self.combo_jpg_quality.currentIndexChanged.connect(
            lambda _i: self._settings().setValue("jpg_quality", self.combo_jpg_quality.currentData()))
        self.combo_format.currentIndexChanged.connect(lambda i: self.combo_jpg_quality.setVisible(i == 1))
        self.combo_jpg_quality.setVisible(False)
        bar.addWidget(self.combo_jpg_quality)
        self.combo_quality = QComboBox()
        self.combo_quality.addItems(["Qualità standard (1×)", "Alta definizione (2×)"])
        self.combo_quality.setCurrentIndex(1)  # 2× di default per massima nitidezza
        self.combo_quality.setToolTip("Risoluzione dei file esportati rispetto al formato scelto")
        bar.addWidget(self.combo_quality)

        btn_export = self._button("Esporta", lambda: None, "export", "Primary")
        export_menu = QMenu(btn_export)
        export_menu.addAction(kb("Collage intero, in un'unica immagine…  (Ctrl+E)"), self.export_full_collage)
        export_menu.addAction(kb("Pagine separate, una immagine per pagina…  (Ctrl+Shift+E)"), lambda *_: self.export_split_frames())
        btn_export.setMenu(export_menu)
        bar.addWidget(btn_export)
        return bar

    def _build_status_bar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.lbl_hint = self._label("", "StatusText")
        sb.addWidget(self.lbl_hint, 1)

        # Stato del salvataggio: «Salvato», «Modifiche non salvate», ... (vedi _update_save_status)
        self.lbl_save_status = self._label("", "StatusText")
        sb.addPermanentWidget(self.lbl_save_status)
        sb.addPermanentWidget(self._vsep())
        self.lbl_count = self._label("", "StatusText")
        sb.addPermanentWidget(self.lbl_count)
        sb.addPermanentWidget(self._vsep())
        sb.addPermanentWidget(self._icon_button("history", kb("Cronologia: l'elenco delle modifiche, per tornare indietro "
                                                             f"di più passi in una volta ({HISTORY_KEY})"),
                                                self.show_history_panel, "Cronologia"))
        sb.addPermanentWidget(self._vsep())
        sb.addPermanentWidget(self._icon_button("minus", "Riduci zoom", lambda: self._zoom_view(1 / 1.25)))
        self.lbl_zoom = self._label("100%", "StatusText")
        self.lbl_zoom.setFixedWidth(44)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb.addPermanentWidget(self.lbl_zoom)
        sb.addPermanentWidget(self._icon_button("plus", "Aumenta zoom", lambda: self._zoom_view(1.25)))
        sb.addPermanentWidget(self._icon_button("fit", kb("Adatta la tela alla finestra (Ctrl+0)"), self.fit_canvas_in_view, "Adatta"))

    def _make_slider(self, layout, title: str, lo: int, hi: int, value: int, suffix: str = "",
                     signed: bool = False, resettable: bool = False, fmt=None) -> QSlider:
        """Riga con titolo e valore corrente (a destra), seguita dallo slider.
        Con resettable=True compare un'icona che riporta lo slider al valore iniziale.
        `fmt` (facoltativo) trasforma il valore nel testo mostrato (es. secondi «0:12»)."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self._label(title))
        row.addStretch()
        slider = QSlider(Qt.Orientation.Horizontal)
        if resettable:
            reset = self._icon_button("reset", f"Ripristina il valore iniziale ({value}{suffix})",
                                      lambda: slider.setValue(value))
            reset.setIconSize(QSize(14, 14))
            row.addWidget(reset)
        chip = self._label("", "ValueChip")
        row.addWidget(chip)
        slider.setRange(lo, hi)
        slider.setValue(value)
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        if signed:
            # Lo zero è al centro: niente riempimento da sinistra che suggerirebbe un "livello"
            slider.setObjectName("Signed")

        def refresh(v):
            if fmt is not None:
                chip.setText(fmt(v))
                return
            chip.setText(f"{v:+d}{suffix}" if signed and v != 0 else f"{v}{suffix}")

        refresh(value)
        slider.valueChanged.connect(refresh)
        block = QVBoxLayout()
        block.setContentsMargins(0, 0, 0, 0)
        block.setSpacing(0)
        block.addLayout(row)
        block.addWidget(slider)
        layout.addLayout(block)
        return slider

    def _build_actions(self):
        menubar = self.menuBar()

        def make(text, slot, shortcut=None, menu=None, target=None):
            act = QAction(text, self)
            if shortcut:
                act.setShortcuts(shortcut if isinstance(shortcut, list) else [shortcut])
            act.triggered.connect(slot)
            if menu is not None:
                menu.addAction(act)
            if target is not None:
                # Scorciatoie attive solo quando la tela ha il focus (non rubano tasti a slider/campi)
                act.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                for widget in (target if isinstance(target, list) else [target]):
                    widget.addAction(act)
            return act

        m_file = menubar.addMenu("&File")
        make("Nuovo progetto", self.new_project, QKeySequence.StandardKey.New, m_file)
        self.act_convert_type = make("Converti in reel", self.toggle_project_type, None, m_file)
        make("Aggiungi foto e video…" if VIDEO_SUPPORTED else "Aggiungi foto…", self.open_file_dialog, QKeySequence.StandardKey.Open, m_file)
        m_file.addSeparator()
        make("Apri progetto…", self.open_project, QKeySequence("Ctrl+Shift+O"), m_file)
        self.menu_recent = m_file.addMenu("Apri recenti")
        self.menu_recent.aboutToShow.connect(self._rebuild_recent_menu)
        make("Salva progetto", self.save_project, QKeySequence.StandardKey.Save, m_file)
        make("Salva progetto con nome…", self.save_project_as, QKeySequence("Ctrl+Shift+S"), m_file)
        self.act_autosave = make("Salvataggio automatico", self._set_project_autosave, None, m_file)
        self.act_autosave.setCheckable(True)
        self.act_autosave.setChecked(self._project_autosave_enabled())
        self.act_autosave.setToolTip("Il progetto si salva da solo nel suo file pochi secondi dopo ogni modifica.\n"
                                     "Un progetto nuovo si salva da solo dopo il primo «Salva progetto».")
        m_file.setToolTipsVisible(True)
        make("Raccogli progetto in una cartella…", self.collect_project, None, m_file)
        make("Ricollega foto mancanti…", self.relink_missing_photos, None, m_file)
        m_file.addSeparator()
        make("Esporta collage intero…", self.export_full_collage, QKeySequence("Ctrl+E"), m_file)
        make("Esporta pagine separate…", lambda *_: self.export_split_frames(), QKeySequence("Ctrl+Shift+E"), m_file)
        m_file.addSeparator()
        make("Esci", self.close, QKeySequence.StandardKey.Quit, m_file)

        m_edit = menubar.addMenu("&Modifica")
        self.act_undo = make("Annulla", self.undo, QKeySequence.StandardKey.Undo, m_edit)
        self.act_redo = make("Ripeti", self.redo, [QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")], m_edit)
        m_edit.addSeparator()
        # Taglia/Copia/Incolla valgono sulla tela: nei campi di testo restano quelli normali del campo
        canvas_views = [self.view, self.page_grid]
        make("Taglia", self._cut_selected, QKeySequence.StandardKey.Cut, m_edit, target=canvas_views)
        make("Copia", self._copy_selected, QKeySequence.StandardKey.Copy, m_edit, target=canvas_views)
        make("Incolla", self._paste_elements, QKeySequence.StandardKey.Paste, m_edit, target=canvas_views)
        make("Duplica", self._duplicate_selected, QKeySequence("Ctrl+D"), m_edit)
        make("Reimposta zoom e posizione", self._reset_selected_framing, QKeySequence("Ctrl+R"), m_edit)
        make("Ritaglia foto…", self._crop_photo, QKeySequence("Ctrl+Shift+R"), m_edit)
        make("Seleziona tutte", self._select_all, QKeySequence.StandardKey.SelectAll, m_edit)
        m_edit.addSeparator()
        make("Copia stile", self._copy_style, QKeySequence("Ctrl+Shift+C"), m_edit)
        make("Incolla stile", self._paste_style, QKeySequence("Ctrl+Shift+V"), m_edit)
        make("Blocca / sblocca posizione", self._toggle_lock_selected, QKeySequence("Ctrl+L"), m_edit)
        make("Raggruppa", self._group_selected, QKeySequence("Ctrl+G"), m_edit)
        make("Separa il gruppo", self._ungroup_selected, QKeySequence("Ctrl+Shift+G"), m_edit)
        make("Foto libera / nella disposizione", self._toggle_free_selected, None, m_edit)
        m_edit.addSeparator()
        make("Specchia orizzontalmente", lambda: self._flip_selected("h"), None, m_edit)
        make("Specchia verticalmente", lambda: self._flip_selected("v"), None, m_edit)
        m_edit.addSeparator()
        make("Rimescola ordine foto", self.shuffle_canvas_photos, None, m_edit)
        make("Scambia 2 selezionate", self.swap_two_selected_photos, None, m_edit)

        m_insert = menubar.addMenu("&Inserisci")
        make("Testo", self.add_text, QKeySequence("Ctrl+T"), m_insert)
        self._fill_shape_menu(m_insert.addMenu(make_icon("shape", THEME["text"], 16), "Forma"))
        make("Foto…", self.open_file_dialog, None, m_insert)

        m_pages = menubar.addMenu("&Pagine")
        make("Aggiungi una pagina all'inizio", lambda: self._insert_page_at(0), None, m_pages)
        make("Aggiungi una pagina prima di quella corrente", lambda: self._insert_page_at(self._current_page()), None, m_pages)
        make("Aggiungi una pagina dopo quella corrente", lambda: self._insert_page_after(self._current_page()), None, m_pages)
        make("Aggiungi una pagina alla fine", lambda: self._insert_page_after(self.scene.num_frames - 1), None, m_pages)
        m_pages.addSeparator()
        make("Sposta la pagina corrente a sinistra", lambda: self._move_page(self._current_page(), -1), None, m_pages)
        make("Sposta la pagina corrente a destra", lambda: self._move_page(self._current_page(), 1), None, m_pages)
        make("Riordina le pagine…", self.reorder_pages_dialog, None, m_pages)
        make("Duplica la pagina corrente", lambda: self._duplicate_page(self._current_page()), None, m_pages)
        m_pages.addSeparator()
        make("Blocca / sblocca la pagina corrente", lambda: self._toggle_page_lock(self._current_page()), None, m_pages)
        make("Unisci o separa «a cavallo» con la pagina successiva",
             lambda: self._toggle_page_joined(self._current_page()), None, m_pages)
        self.menu_page_layout = m_pages.addMenu("Disposizione della pagina corrente")
        self.menu_page_layout.aboutToShow.connect(self._rebuild_current_page_layout_menu)
        self.menu_page_count = m_pages.addMenu("Foto nella pagina corrente")
        self.menu_page_count.aboutToShow.connect(self._rebuild_current_page_count_menu)
        m_pages.addSeparator()
        make("Elimina la pagina corrente…", lambda: self._delete_page(self._current_page()), None, m_pages)
        hint = m_pages.addAction("(Pagina corrente = quella dell'elemento selezionato o al centro della vista)")
        hint.setEnabled(False)

        m_view = menubar.addMenu("&Vista")
        make("Anteprima carosello", self.show_carousel_preview, QKeySequence("F5"), m_view)
        make("Cronologia…", self.show_history_panel, QKeySequence(HISTORY_KEY), m_view)
        self.act_grid_pages = make("Pagine a scacchiera", lambda on: self._set_page_view(on), None, m_view)
        self.act_grid_pages.setCheckable(True)
        m_view.addSeparator()
        make("Zoom avanti", lambda: self._zoom_view(1.25), [QKeySequence("Ctrl++"), QKeySequence("Ctrl+=")], m_view)
        make("Zoom indietro", lambda: self._zoom_view(1 / 1.25), QKeySequence("Ctrl+-"), m_view)
        make("Dimensioni reali (100%)", self._zoom_actual_size, QKeySequence("Ctrl+1"), m_view)
        make("Adatta alla finestra", self.fit_canvas_in_view, QKeySequence("Ctrl+0"), m_view)
        m_view.addSeparator()
        m_wheel = m_view.addMenu("Rotella del mouse")
        wheel_group = QActionGroup(self)
        current = self._settings().value("wheel_mode", "auto", type=str)
        for mode, text in (("auto", "Automatico: rotella zoom, trackpad sposta la vista (consigliato)"),
                           ("zoom", "Sempre zoom"),
                           ("pan", "Sempre sposta la vista (zoom con Ctrl + rotella o pizzico)")):
            act = m_wheel.addAction(kb(text))
            act.setCheckable(True)
            act.setChecked(mode == current)
            act.triggered.connect(lambda _c=False, m=mode: self._set_wheel_mode(m))
            wheel_group.addAction(act)
        self.scene.wheel_mode = current if current in ("auto", "zoom", "pan") else "auto"

        m_help = menubar.addMenu("&Guida")
        make("Scorciatoie da tastiera e mouse…", self.show_shortcuts, QKeySequence("F1"), m_help)
        m_help.addSeparator()
        make("Pagina del progetto su GitHub", lambda *_: QDesktopServices.openUrl(QUrl(REPO_URL)), None, m_help)
        make("Scarica l'ultima versione", lambda *_: QDesktopServices.openUrl(QUrl(REPO_URL + "/releases/latest")),
             None, m_help)
        make("Controlla aggiornamenti…", self.check_updates_now, None, m_help)
        act_auto = make("Controlla aggiornamenti all'avvio", self._set_auto_update, None, m_help)
        act_auto.setCheckable(True)
        act_auto.setChecked(self._auto_update_enabled())
        m_help.addSeparator()
        about = make("Informazioni su ScrolleR Studio", self.show_about, None, m_help)
        about.setMenuRole(QAction.MenuRole.AboutRole)  # Su Mac va nel menu dell'app, come si aspetta l'utente

        # Scorciatoie solo-tela: Elimina e spostamento fine con le frecce (Shift = 10 px)
        make("Elimina", self._delete_selected, [QKeySequence(Qt.Key.Key_Delete), QKeySequence(Qt.Key.Key_Backspace)], target=[self.view, self.page_grid])
        for key, dx, dy in ((Qt.Key.Key_Left, -1, 0), (Qt.Key.Key_Right, 1, 0), (Qt.Key.Key_Up, 0, -1), (Qt.Key.Key_Down, 0, 1)):
            make("", lambda _c=False, a=dx, b=dy: self._nudge_selected(a, b), QKeySequence(key), target=[self.view, self.page_grid])
            make("", lambda _c=False, a=dx, b=dy: self._nudge_selected(a * 10, b * 10),
                 QKeySequence(QKeyCombination(Qt.KeyboardModifier.ShiftModifier, key)), target=[self.view, self.page_grid])
        self._update_undo_actions()

    def _set_wheel_mode(self, mode: str):
        """Vista → Rotella del mouse: cosa fanno rotella e scorrimento con due dita sulla tela."""
        self.scene.wheel_mode = mode
        self._settings().setValue("wheel_mode", mode)

    def show_shortcuts(self):
        """Guida → Scorciatoie (F1): tutti i tasti e i gesti del mouse."""
        ShortcutsDialog(self).exec()

    def show_about(self):
        """Versione, link al progetto e licenza."""
        link = THEME["accent_hover"]
        QMessageBox.about(
            self, "Informazioni su ScrolleR Studio",
            f"<h3>ScrolleR Studio {__version__}</h3>"
            "<p>Collage e caroselli di foto per i social.</p>"
            f"<p><a style='color:{link}' href='{REPO_URL}'>{REPO_URL.removeprefix('https://')}</a></p>"
            "<p>Licenza MIT · © 2026 Michelo1927</p>")
