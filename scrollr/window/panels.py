"""Pannello sinistro (libreria, layout, pagina) e Inspector."""
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QComboBox, QSlider, QListWidget,
    QGridLayout, QToolButton, QButtonGroup, QStackedWidget, QListView, QSizePolicy, QPlainTextEdit,
    QFontComboBox, QSpinBox, QAbstractSpinBox, QLineEdit, QMenu
)

from scrollr.icons import icon_pixmap, make_icon, swatch_icon
from scrollr.imaging import PRESETS
from scrollr.keys import kb
from scrollr.config import VIDEO_SUPPORTED
from scrollr.shapes import SHAPE_KINDS
from scrollr.theme import THEME
from scrollr.widgets import ColorSwatchRow, DropZone, LibraryCheckDelegate, LibraryListWidget, ToggleSwitch


class PanelsMixin:
    """Pannello sinistro (libreria, layout, pagina) e Inspector."""

    def _build_left_panel(self) -> QWidget:
        panel = QWidget()
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(12, 10, 12, 12)
        outer.setSpacing(8)

        # --- Foto ---
        self.lbl_library_count = self._label("", "Hint")
        _btn, lay = self._fold_section(outer, "library", "Foto e video" if VIDEO_SUPPORTED else "Foto",
                                       (None, self.lbl_library_count), stretch=1)

        add_row = QHBoxLayout()
        add_row.setSpacing(6)
        add_row.addWidget(self._button("Aggiungi foto e video" if VIDEO_SUPPORTED else "Aggiungi foto",
                                       self.open_file_dialog, "plus",
                                       tooltip=kb("Ctrl+O — puoi anche trascinarli sulla tela")), 1)
        self.btn_link_folder = self._button("Cartella…", lambda *_: self.link_library_folder(), "folder",
                                            tooltip="Collega una cartella: nella libreria compaiono tutte le sue "
                                                    "foto e i suoi video,\ne quelli che ci aggiungi dopo arrivano "
                                                    "da soli (solo in libreria, non sulla tela)")
        add_row.addWidget(self.btn_link_folder)
        lay.addLayout(add_row)
        # Cartella collegata: nome (percorso nel suggerimento) e Scollega
        self.folder_box = QWidget()
        fb = QHBoxLayout(self.folder_box)
        fb.setContentsMargins(2, 0, 0, 0)
        fb.setSpacing(6)
        folder_icon = QLabel()
        folder_icon.setPixmap(icon_pixmap("folder", THEME["accent"], 16))
        fb.addWidget(folder_icon)
        self.lbl_folder = self._label("", "FieldLabel")
        self.lbl_folder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        fb.addWidget(self.lbl_folder, 1)
        btn_unlink = self._button("Scollega", lambda *_: self.unlink_library_folder(), obj="Ghost",
                                  tooltip="La libreria resta com'è, ma non segue più la cartella")
        fb.addWidget(btn_unlink)
        self.folder_box.setVisible(False)
        lay.addWidget(self.folder_box)

        self.library_stack = QStackedWidget()
        drop = DropZone()
        drop.clicked.connect(self.open_file_dialog)
        self.library_stack.addWidget(drop)

        self.list_library = LibraryListWidget()
        # Griglia di miniature riordinabile trascinandole
        self.list_library.setViewMode(QListView.ViewMode.ListMode)
        self.list_library.setFlow(QListView.Flow.LeftToRight)
        self.list_library.setWrapping(True)
        self.list_library.setIconSize(QSize(80, 80))
        self.list_library.setGridSize(QSize(86, 86))
        self.list_library.setResizeMode(QListView.ResizeMode.Adjust)
        self.list_library.setUniformItemSizes(True)
        self.list_library.setDragDropMode(QListView.DragDropMode.InternalMove)
        self.list_library.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list_library.model().rowsMoved.connect(self._on_library_reordered)
        # Un clic seleziona/deseleziona la foto (senza dover tenere premuto Ctrl)
        self.list_library.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self.list_library.setItemDelegate(LibraryCheckDelegate(self.list_library, lambda path: path in self._canvas_paths))
        self.list_library.setMinimumHeight(100)
        self.list_library.setToolTip("Clic su una miniatura per sceglierla (di nuovo per toglierla),\n"
                                     "poi «Aggiungi alla tela».\nTrascina una miniatura per cambiare l'ordine.\n"
                                     "Clic destro per altre opzioni.")
        self.list_library.itemSelectionChanged.connect(self._update_library_selection_ui)
        self.list_library.itemDoubleClicked.connect(self._on_library_item_double_clicked)
        self.list_library.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_library.customContextMenuRequested.connect(self._show_library_context_menu)
        self.library_stack.addWidget(self.list_library)
        lay.addWidget(self.library_stack, 1)

        sel_row = QHBoxLayout()
        sel_row.setSpacing(6)
        self.lbl_library_sel = self._label("Clicca le miniature per sceglierle", "Hint")
        # Va a capo invece di allargare il pannello (che ha larghezza fissa e taglierebbe i pulsanti)
        self.lbl_library_sel.setWordWrap(True)
        self.lbl_library_sel.setMinimumWidth(1)
        sel_row.addWidget(self.lbl_library_sel, 1)
        self.btn_library_sel_all = self._button("Tutto", self.list_library.selectAll, obj="Ghost",
                                                tooltip="Seleziona tutta la libreria")
        self.btn_library_sel_none = self._button("Niente", self.list_library.clearSelection, obj="Ghost",
                                                 tooltip="Togli la selezione")
        sel_row.addWidget(self.btn_library_sel_all)
        sel_row.addWidget(self.btn_library_sel_none)
        self.library_sel_box = QWidget()
        self.library_sel_box.setLayout(sel_row)
        sel_row.setContentsMargins(0, 0, 0, 0)
        self.library_sel_box.setVisible(False)
        lay.addWidget(self.library_sel_box)

        # Azioni sulla selezione: compaiono solo quando c'è almeno una miniatura scelta
        self.library_actions_box = QWidget()
        act_row = QVBoxLayout(self.library_actions_box)
        act_row.setContentsMargins(0, 0, 0, 0)
        act_row.setSpacing(4)
        self.btn_library_add = self._button("Aggiungi alla tela", self._add_selected_library_to_canvas, "plus",
                                            "Primary",
                                            tooltip="Aggiunge la selezione a quello che c'è già sulla tela e ridispone tutto")
        self.btn_library_remove = self._button("Rimuovi dalla libreria", self._remove_selected_from_library, "trash",
                                               "Danger", tooltip="Toglie la selezione dalla libreria\n"
                                                                 "(quello che è già sulla tela resta)")
        act_row.addWidget(self.btn_library_add)
        act_row.addWidget(self.btn_library_remove)
        self.library_actions_box.setVisible(False)
        lay.addWidget(self.library_actions_box)

        lib_btns = QHBoxLayout()
        lib_btns.setSpacing(6)
        self.btn_add_all = self._button("Metti tutto sulla tela", self.add_all_library_to_canvas, obj="Ghost")
        self.btn_clear_canvas = self._button("Svuota tela", self.clear_canvas_photos, obj="Ghost")
        lib_btns.addWidget(self.btn_add_all)
        lib_btns.addWidget(self.btn_clear_canvas)
        lay.addLayout(lib_btns)

        outer.addWidget(self._divider())

        # --- Pagina corrente: disposizione, spaziatura e margine valgono solo per lei ---
        self.lbl_page_of = self._label("", "Hint")
        self.btn_page_prev = self._icon_button("chevron_left", "Pagina precedente", lambda: self._step_active_page(-1))
        self.btn_page_next = self._icon_button("chevron_right", "Pagina successiva", lambda: self._step_active_page(1))
        self.btn_page_lock = self._icon_button("lock", "", lambda: self._toggle_page_lock(self._current_page()))
        for b in (self.btn_page_prev, self.btn_page_next, self.btn_page_lock):
            b.setIconSize(QSize(16, 16))
        self.lbl_page_title, lay = self._fold_section(outer, "page", "Pagina 1", (
            self.lbl_page_of, None, self.btn_page_prev, self.btn_page_next, self.btn_page_lock))
        self.lbl_page_note = self._label("", "Hint")
        self.lbl_page_note.setWordWrap(True)
        self.lbl_page_note.setVisible(False)
        lay.addWidget(self.lbl_page_note)

        tiles = QGridLayout()
        tiles.setSpacing(4)
        self.layout_group = QButtonGroup(self)
        self.layout_group.setExclusive(True)
        self.layout_tiles: Dict[str, QToolButton] = {}
        page_modes = [m for m in self.LAYOUTS if m[0] not in self.CROSS_PAGE_MODES]
        for i, (mode, text, tip) in enumerate(page_modes):
            tile = self._layout_tile(mode, text, tip + "\n(Solo per la pagina corrente)")
            tile.clicked.connect(lambda _checked=False, m=mode: self._on_layout_button(m))
            self.layout_group.addButton(tile)
            self.layout_tiles[mode] = tile
            tiles.addWidget(tile, i // 3, i % 3)
        lay.addLayout(tiles)

        self.mosaic_style_box = QWidget()
        ms = QHBoxLayout(self.mosaic_style_box)
        ms.setContentsMargins(0, 2, 0, 0)
        ms.setSpacing(8)
        ms.addWidget(self._label("Stile mosaico", "FieldLabel"))
        self.combo_mosaic = QComboBox()
        self.combo_mosaic.setIconSize(QSize(18, 18))
        for key, text, tip in self.MOSAIC_STYLES:
            self.combo_mosaic.addItem(make_icon("mosaic_" + key, THEME["text"], 18), text, key)
            self.combo_mosaic.setItemData(self.combo_mosaic.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.combo_mosaic.setToolTip("Dove va la foto in evidenza (la prima) e come si dispongono le altre")
        self.combo_mosaic.currentIndexChanged.connect(self._on_mosaic_style_changed)
        ms.addWidget(self.combo_mosaic, 1)
        self.mosaic_style_box.setVisible(False)
        lay.addWidget(self.mosaic_style_box)

        # Pellicola: verso delle strisce
        self.film_style_box = QWidget()
        fs = QHBoxLayout(self.film_style_box)
        fs.setContentsMargins(0, 2, 0, 0)
        fs.setSpacing(8)
        fs.addWidget(self._label("Strisce", "FieldLabel"))
        self.combo_film = QComboBox()
        self.combo_film.setIconSize(QSize(18, 18))
        for key, text, tip in self.FILM_STYLES:
            self.combo_film.addItem(make_icon("film_v" if key == "vertical" else "film", THEME["text"], 18), text, key)
            self.combo_film.setItemData(self.combo_film.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.combo_film.setToolTip("Verso delle strisce di pellicola")
        self.combo_film.currentIndexChanged.connect(self._on_film_style_changed)
        fs.addWidget(self.combo_film, 1)
        self.film_style_box.setVisible(False)
        lay.addWidget(self.film_style_box)

        # Albero: equilibrato o a spirale aurea
        self.tree_style_box = QWidget()
        ts = QHBoxLayout(self.tree_style_box)
        ts.setContentsMargins(0, 2, 0, 0)
        ts.setSpacing(8)
        ts.addWidget(self._label("Stile albero", "FieldLabel"))
        self.combo_tree = QComboBox()
        self.combo_tree.setIconSize(QSize(18, 18))
        for key, text, tip in self.TREE_STYLES:
            self.combo_tree.addItem(make_icon("tree_" + key, THEME["text"], 18), text, key)
            self.combo_tree.setItemData(self.combo_tree.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.combo_tree.setToolTip("Come si divide la pagina")
        self.combo_tree.currentIndexChanged.connect(self._on_tree_style_changed)
        ts.addWidget(self.combo_tree, 1)
        self.tree_style_box.setVisible(False)
        lay.addWidget(self.tree_style_box)

        # Polaroid: ombra sullo sfondo e rilievo 3D dei cartoncini
        self.polaroid_box = QWidget()
        pl = QVBoxLayout(self.polaroid_box)
        pl.setContentsMargins(0, 2, 0, 0)
        pl.setSpacing(6)
        self.slider_polaroid_shadow = self._make_slider(pl, "Ombra delle Polaroid", 0, 100, 0, resettable=True)
        self.slider_polaroid_shadow.setToolTip("Ombra morbida dei cartoncini sullo sfondo")
        self.slider_polaroid_shadow.valueChanged.connect(self._on_polaroid_look_changed)
        self.slider_polaroid_depth = self._make_slider(pl, "Rilievo 3D", 0, 100, 0, resettable=True)
        self.slider_polaroid_depth.setToolTip("Riflesso lucido sulla foto, foto incassata nel cartoncino e\n"
                                              "spessore della carta: le Polaroid sembrano vere")
        self.slider_polaroid_depth.valueChanged.connect(self._on_polaroid_look_changed)
        self.polaroid_box.setVisible(False)
        lay.addWidget(self.polaroid_box)

        lay.addSpacing(4)
        self.slider_gap = self._make_slider(lay, "Spaziatura", 0, 80, 16, " px", resettable=True)
        self.slider_gap.valueChanged.connect(self._on_page_spacing_changed)
        self.slider_margin = self._make_slider(lay, "Margine", 0, 120, 24, " px", resettable=True)
        self.slider_margin.valueChanged.connect(self._on_page_spacing_changed)

        self.chk_page_join = ToggleSwitch("A cavallo con la pagina dopo")
        self.chk_page_join.setToolTip("Unisce questa pagina alla successiva: ognuna tiene le sue foto e la sua\n"
                                      "disposizione, e quelle sul bordo passano un po' nella pagina accanto")
        self.chk_page_join.toggled.connect(self._on_page_join_toggled)
        lay.addWidget(self.chk_page_join)

        # Sfondo della pagina (la finestra ha «Applica a tutte le pagine»)
        bg_row = QHBoxLayout()
        bg_row.setSpacing(8)
        bg_row.addWidget(self._label("Sfondo", "FieldLabel"))
        bg_row.addStretch()
        self.btn_bg_color = QToolButton()
        self.btn_bg_color.setObjectName("IconButton")
        self.btn_bg_color.setText("Cambia…")
        self.btn_bg_color.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_bg_color.setToolTip("Sfondo della pagina corrente: tinta unita, sfumatura o foto sfocata\n"
                                     "(nella finestra: «Applica a tutte le pagine»)")
        self.btn_bg_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bg_color.clicked.connect(self._open_background_dialog)
        bg_row.addWidget(self.btn_bg_color)
        lay.addLayout(bg_row)

        page_btns = QHBoxLayout()
        page_btns.setSpacing(6)
        self.btn_shuffle = self._button("Rimescola", self.shuffle_canvas_photos, "shuffle", obj="Ghost",
                                        tooltip="Cambia a caso quale foto va in quale posizione, in questa pagina")
        self.btn_clear_page = self._button("Svuota pagina", lambda: self._clear_page(), "trash", obj="Ghost",
                                           tooltip="Toglie foto, testi e forme di questa pagina (Ctrl+Z li riporta)")
        page_btns.addWidget(self.btn_shuffle)
        page_btns.addWidget(self.btn_clear_page)
        lay.addLayout(page_btns)
        self.btn_apply_all = self._button("Applica a tutte le pagine", self._apply_page_to_all, obj="Ghost",
                                          tooltip="Disposizione, spaziatura e margine di questa pagina\n"
                                                  "per tutte le pagine (non quelle bloccate)")
        lay.addWidget(self.btn_apply_all)

        outer.addWidget(self._divider())

        # --- Tutto il progetto: disposizioni che attraversano le pagine e ridistribuzione delle foto ---
        _btn, lay = self._fold_section(outer, "project", "Tutto il progetto")
        lay.addWidget(self._label("Su tutta la tela, attraverso le pagine", "FieldLabel"))
        cross = QHBoxLayout()
        cross.setSpacing(4)
        self.canvas_mode_tiles: Dict[str, QToolButton] = {}
        for mode, text, tip in self.LAYOUTS:
            if mode not in self.CROSS_PAGE_MODES:
                continue
            tile = self._layout_tile(mode, text, tip + "\n(Per tutte le pagine; di nuovo per tornare alle "
                                                      "pagine separate)")
            tile.clicked.connect(lambda _checked=False, m=mode: self._on_canvas_mode_button(m))
            self.canvas_mode_tiles[mode] = tile
            cross.addWidget(tile)
        cross.addStretch()
        lay.addLayout(cross)

        # Ridistribuisci: tutte le foto di nuovo divise tra le pagine (Auto = parti uguali)
        self.per_page_box = QWidget()
        pp = QHBoxLayout(self.per_page_box)
        pp.setContentsMargins(0, 0, 0, 0)
        pp.setSpacing(2)
        pp.addWidget(self._label("Foto per pagina", "FieldLabel"))
        pp.addStretch()
        self.spin_per_page = QSpinBox()
        self.spin_per_page.setRange(0, 20)
        self.spin_per_page.setSpecialValueText("Auto")
        self.spin_per_page.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.spin_per_page.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_per_page.setFixedWidth(56)
        self.spin_per_page.setToolTip(
            "Auto = le foto si dividono in parti uguali tra le pagine che ci sono.\n"
            "Un numero = ogni pagina ne contiene tante e le pagine si calcolano da sole."
        )
        pp.addWidget(self._icon_button("minus", "Una foto in meno per pagina", lambda: self.spin_per_page.stepBy(-1)))
        pp.addWidget(self.spin_per_page)
        pp.addWidget(self._icon_button("plus", "Una foto in più per pagina", lambda: self.spin_per_page.stepBy(1)))
        lay.addWidget(self.per_page_box)
        self.btn_redistribute = self._button("Ridistribuisci le foto tra le pagine", self.redistribute_photos,
                                             obj="Ghost",
                                             tooltip="Tutte le foto, nell'ordine, di nuovo divise tra le pagine.\n"
                                                     "Le pagine bloccate restano come sono (Ctrl+Z per annullare)")
        lay.addWidget(self.btn_redistribute)

        outer.addWidget(self._divider())
        self._build_overlay_block(outer)
        outer.addStretch()  # Con la libreria chiusa le altre sezioni restano in alto
        return panel

    def _layout_tile(self, mode: str, text: str, tip: str) -> QToolButton:
        """Riquadro con icona e nome di una disposizione."""
        tile = QToolButton()
        tile.setObjectName("LayoutTile")
        tile.setText(text)
        tile.setToolTip(tip)
        icon_name = "seam" if mode == "scrl_seam" else mode
        tile.setIcon(make_icon(icon_name, THEME["muted"], 22, on_color=THEME["text"]))
        tile.setIconSize(QSize(22, 22))
        tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        tile.setCheckable(True)
        tile.setCursor(Qt.CursorShape.PointingHandCursor)
        tile.setFixedHeight(50)
        tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return tile

    def _build_overlay_block(self, outer: QVBoxLayout):
        """Numero di pagina e indicatore «scorri»: si aggiornano da soli quando cambiano le pagine."""
        self.lbl_overlay_state = self._label("", "Hint")  # «attivi»: si capisce anche con la sezione chiusa
        _btn, lay = self._fold_section(outer, "numbers", "Numeri di pagina e «scorri»",
                                       (None, self.lbl_overlay_state))

        def combo(items, tip):
            c = QComboBox()
            for key, text in items:
                c.addItem(text, key)
            c.setToolTip(tip)
            c.currentIndexChanged.connect(self._on_overlay_changed)
            return c

        def field_row(label, widget):
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(self._label(label))
            row.addWidget(widget, 1)
            lay.addLayout(row)

        self.chk_page_numbers = ToggleSwitch("Numero di pagina")
        self.chk_page_numbers.setToolTip("Scrive «1/5», «2/5»… su ogni pagina, anche nell'esportazione.\n"
                                         "Si aggiorna da solo quando aggiungi, togli o riordini le pagine.")
        self.chk_page_numbers.toggled.connect(self._on_overlay_changed)
        lay.addWidget(self.chk_page_numbers)
        self.combo_pn_format = combo([("slash", "1/5"), ("of", "1 di 5"), ("padded", "01/05"), ("plain", "1")],
                                     "Come si scrive il numero")
        field_row("Formato", self.combo_pn_format)
        self.combo_pn_pos = combo([("bc", "In basso al centro"), ("br", "In basso a destra"), ("bl", "In basso a sinistra"),
                                   ("tc", "In alto al centro"), ("tr", "In alto a destra"), ("tl", "In alto a sinistra")],
                                  "Dove va il numero nella pagina")
        field_row("Posizione", self.combo_pn_pos)

        self.chk_swipe = ToggleSwitch("Indicatore «scorri»")
        self.chk_swipe.setToolTip("Invita a scorrere il carosello: compare su tutte le pagine tranne l'ultima")
        self.chk_swipe.toggled.connect(self._on_overlay_changed)
        lay.addWidget(self.chk_swipe)
        self.edit_swipe_text = QLineEdit()
        self.edit_swipe_text.setObjectName("TextField")
        self.edit_swipe_text.setPlaceholderText("Scorri →")
        self.edit_swipe_text.setToolTip("Testo dell'indicatore, per esempio «Scorri →» o «Swipe →»")
        self.edit_swipe_text.textEdited.connect(self._on_overlay_changed)
        field_row("Testo", self.edit_swipe_text)
        self.combo_swipe_pos = combo([("br", "In basso a destra"), ("cr", "Al centro a destra")],
                                     "Dove va l'indicatore nella pagina")
        field_row("Posizione", self.combo_swipe_pos)

        self.combo_overlay_style = combo([("dark", "Etichetta scura"), ("light", "Etichetta chiara"), ("plain", "Solo testo")],
                                         "Aspetto del numero e dell'indicatore")
        field_row("Stile", self.combo_overlay_style)
        self._sync_overlay_widgets()

    def _tab_page(self) -> Tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(6)
        return page, lay

    def _seg_tabs(self, tabs: List[Tuple[str, str]], stack: QStackedWidget) -> QWidget:
        """Schede a segmenti (come i pannelli a schede di Photoshop) che cambiano la pagina di `stack`."""
        bar = QWidget()
        hl = QHBoxLayout(bar)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        group = QButtonGroup(bar)
        group.setExclusive(True)
        for i, (name, tip) in enumerate(tabs):
            b = QToolButton()
            b.setObjectName("SegTab")
            b.setText(name)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setFixedHeight(26)
            b.clicked.connect(lambda _c=False, k=i: stack.setCurrentIndex(k))
            group.addButton(b)
            hl.addWidget(b)
        bar._group = group  # Mantiene vivo il gruppo
        # Se la pagina cambia da codice (es. doppio clic su un testo) la scheda giusta si accende
        stack.currentChanged.connect(lambda i: group.buttons()[i].setChecked(True) if 0 <= i < len(group.buttons()) else None)
        return bar

    def _soft_toggle(self, text: str, tooltip: str, slot, icon: Optional[str] = None) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("SoftButton")
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if icon:
            btn.setIcon(make_icon(icon, THEME["text"]))
            btn.setIconSize(QSize(16, 16))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        else:
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        btn.clicked.connect(slot)
        return btn

    def _build_align_block(self, lay: QVBoxLayout):
        """Allinea / distribuisci / raggruppa / blocca: usato per foto, testi e forme."""
        self._section_header(lay, "Allinea")
        hint = self._label("", "Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self._align_hints.append(hint)
        for caption, buttons in (
            ("In orizzontale", [("A sinistra", "left"), ("Al centro", "hcenter"), ("A destra", "right")]),
            ("In verticale", [("In alto", "top"), ("Al centro", "vcenter"), ("In basso", "bottom")]),
        ):
            lay.addWidget(self._label(caption))
            row = QHBoxLayout()
            row.setSpacing(4)
            for text, how in buttons:
                b = self._button(text, lambda _c=False, h=how: self._align_selected(h), obj="Ghost")
                b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                row.addWidget(b)
            lay.addLayout(row)
        self._section_header(lay, "Distribuisci a spazi uguali")
        row = QHBoxLayout()
        row.setSpacing(4)
        for text, horiz in (("In orizzontale", True), ("In verticale", False)):
            b = self._button(text, lambda _c=False, h=horiz: self._distribute_selected(h), obj="Ghost",
                             tooltip="Stessa distanza tra 3 o più elementi selezionati")
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._distribute_buttons.append(b)
            row.addWidget(b)
        lay.addLayout(row)
        self._section_header(lay, "Gruppo")
        row = QHBoxLayout()
        row.setSpacing(4)
        group = self._icon_button("group", kb("Unisci gli elementi selezionati: si selezionano e si spostano insieme "
                                              "(Ctrl+G)"), self._group_selected, "Raggruppa", "SoftButton")
        ungroup = self._icon_button("ungroup", kb("Separa il gruppo: gli elementi tornano indipendenti (Ctrl+Shift+G)"),
                                    self._ungroup_selected, "Separa", "SoftButton")
        self._group_buttons.append(group)
        self._ungroup_buttons.append(ungroup)
        row.addWidget(group)
        row.addWidget(ungroup)
        lay.addLayout(row)
        lay.addSpacing(4)
        lock = ToggleSwitch("Blocca posizione e dimensioni")
        lock.setToolTip(kb("L'elemento non si sposta né si ridimensiona per sbaglio (Ctrl+L).\n"
                           "Puoi sempre modificarne colori e stile."))
        lock.toggled.connect(self._set_lock_selected)
        lay.addWidget(lock)
        self._lock_switches.append(lock)

    def _build_inspector(self) -> QWidget:
        panel = QWidget()
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(12, 6, 12, 6)
        outer.setSpacing(0)
        self._align_hints: List[QLabel] = []
        self._distribute_buttons: List[QPushButton] = []
        self._lock_switches: List[ToggleSwitch] = []
        self._group_buttons: List[QToolButton] = []
        self._ungroup_buttons: List[QToolButton] = []

        self.insp_stack = QStackedWidget()
        outer.addWidget(self.insp_stack)

        # Pagina 0: nessuna selezione
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setContentsMargins(4, 40, 4, 0)
        el.setSpacing(10)
        empty_icon = QLabel()
        empty_icon.setPixmap(icon_pixmap("image", THEME["faint"], 40))
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        el.addWidget(empty_icon)
        title = self._label("Nessun elemento selezionato", "EmptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        el.addWidget(title)
        body = self._label(kb("Clicca una foto, un testo o una forma sulla tela per modificarli.\n\n"
                              "Ctrl+clic per selezionarne più di uno: le modifiche valgono per tutti."), "Hint")
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        el.addWidget(body)
        el.addStretch()
        self.insp_stack.addWidget(empty)

        # Pagina 1: foto
        self.insp_controls = QWidget()
        lay = QVBoxLayout(self.insp_controls)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(12)
        self.lbl_selection_thumb = QLabel()
        self.lbl_selection_thumb.setFixedSize(40, 40)
        head.addWidget(self.lbl_selection_thumb)
        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        self.lbl_selection_name = self._label("", "SelName")
        self.lbl_selection_info = self._label("", "Hint")
        self.lbl_selection_info.setWordWrap(True)
        head_text.addWidget(self.lbl_selection_name)
        head_text.addWidget(self.lbl_selection_info)
        head.addLayout(head_text, 1)
        lay.addLayout(head)

        self.photo_tabs = QStackedWidget()
        # La scheda Video c'è solo con un video selezionato
        self.photo_tab_bar = self._seg_tabs([
            ("Foto", "Riempimento, inquadratura, rotazione e specchio"),
            ("Colore", "Luminosità, contrasto, saturazione, calore, bianco e nero"),
            ("Stile", "Angoli, bordo, opacità, ombra, copia e incolla stile"),
            ("Disponi", "Allinea, distribuisci, blocca"),
            ("Video", "Inizio, fine, copertina, audio e sottotitoli del video"),
        ], self.photo_tabs)
        self.photo_tab_bar._group.buttons()[4].setVisible(False)
        lay.addWidget(self.photo_tab_bar)
        lay.addWidget(self.photo_tabs)
        self.photo_tabs.addWidget(self._build_photo_tab_frame())
        self.photo_tabs.addWidget(self._build_photo_tab_color())
        self.photo_tabs.addWidget(self._build_photo_tab_style())
        page, pl = self._tab_page()
        self._build_align_block(pl)
        pl.addStretch()
        self.photo_tabs.addWidget(page)
        page, pl = self._tab_page()
        pl.addWidget(self._video_inspector_box())
        pl.addStretch()
        self.photo_tabs.addWidget(page)
        lay.addStretch()
        self.insp_stack.addWidget(self.insp_controls)

        # Pagina 2: testo
        self.insp_stack.addWidget(self._build_text_inspector())
        # Pagina 3: forma
        self.insp_stack.addWidget(self._build_shape_inspector())
        outer.addStretch()
        # Il pannello è alto quanto la scheda aperta (non quanto la più lunga): si scorre solo se serve
        for stack in (self.insp_stack, self.photo_tabs, self.text_tabs, self.shape_tabs):
            self._fit_stack_to_current(stack)
        return panel

    @staticmethod
    def _fit_stack_to_current(stack: QStackedWidget):
        """Le pagine nascoste di `stack` non contano per la sua altezza."""
        def refresh(current: int):
            for i in range(stack.count()):
                w = stack.widget(i)
                policy = QSizePolicy.Policy.Preferred if i == current else QSizePolicy.Policy.Ignored
                w.setSizePolicy(QSizePolicy.Policy.Preferred, policy)
            stack.updateGeometry()
            stack.adjustSize()

        stack.currentChanged.connect(refresh)
        refresh(stack.currentIndex())

    def _build_photo_tab_frame(self) -> QWidget:
        page, lay = self._tab_page()
        self._section_header(lay, "Riempimento")
        fit_row = QHBoxLayout()
        fit_row.setSpacing(6)
        self.btn_fit_cover = self._soft_toggle("Riempi riquadro", "La foto riempie tutto il riquadro:\n"
                                               "i bordi in eccesso vengono tagliati", lambda: self._set_fit_mode("cover"), "fit_cover")
        self.btn_fit_contain = self._soft_toggle("Foto intera", "Mostra tutta la foto senza tagli:\n"
                                                 "attorno resta visibile lo sfondo", lambda: self._set_fit_mode("contain"), "fit_contain")
        fit_group = QButtonGroup(page)
        fit_group.setExclusive(True)
        for b in (self.btn_fit_cover, self.btn_fit_contain):
            fit_group.addButton(b)
            fit_row.addWidget(b)
        page._fit_group = fit_group
        lay.addLayout(fit_row)

        self._section_header(lay, "Inquadratura")
        lay.addWidget(self._icon_button("crop", kb("Ritaglia la foto e scegli le sue proporzioni, oppure disegna la\n"
                                                   "sagoma del soggetto per togliere lo sfondo (Ctrl+Shift+R).\n"
                                                   "Anche con un doppio clic sulla foto."),
                                        self._crop_photo, "Ritaglia o scontorna…", "SoftButton"))
        self.btn_save_cutout = self._icon_button("download", "Salva il soggetto scontornato come immagine PNG\n"
                                                 "con lo sfondo trasparente, alla risoluzione originale",
                                                 self._save_cutout_png, "Salva sagoma come PNG…", "SoftButton")
        self.btn_save_cutout.setVisible(False)
        lay.addWidget(self.btn_save_cutout)
        self.slider_inner_zoom = self._make_slider(lay, "Zoom", 100, 400, 100, "%", resettable=True)
        self.slider_inner_zoom.valueChanged.connect(lambda v: self._on_inspector_slider("zoom", v))
        self.slider_pan_x = self._make_slider(lay, "Orizzontale", -100, 100, 0, signed=True, resettable=True)
        self.slider_pan_x.valueChanged.connect(lambda v: self._on_inspector_slider("pan_x", v))
        self.slider_pan_y = self._make_slider(lay, "Verticale", -100, 100, 0, signed=True, resettable=True)
        self.slider_pan_y.valueChanged.connect(lambda v: self._on_inspector_slider("pan_y", v))
        self.slider_inner_rot = self._make_slider(lay, "Ruota contenuto", -180, 180, 0, "°", signed=True, resettable=True)
        self.slider_inner_rot.setToolTip("Ruota la foto dentro il riquadro, senza ruotare il riquadro.\n"
                                         "Lo zoom si adatta da solo per non lasciare angoli vuoti.")
        self.slider_inner_rot.valueChanged.connect(lambda v: self._on_inspector_slider("inner_rotation", v))
        frame_btns = QHBoxLayout()
        frame_btns.setSpacing(6)
        frame_btns.addWidget(self._icon_button("reset", kb("Reimposta zoom, posizione e rotazione del contenuto (Ctrl+R):\n"
                                                           "zoom al 100%, foto centrata e dritta nel riquadro"),
                                               self._reset_selected_framing, "Reimposta", "SoftButton"))
        self.btn_ratio = self._icon_button("ratio", "", self._restore_selected_original_ratio, "Proporzioni foto", "SoftButton")
        frame_btns.addWidget(self.btn_ratio)
        lay.addLayout(frame_btns)

        self._section_header(lay, "Rotazione e specchio")
        self.slider_rotation = self._make_slider(lay, "Angolo", -180, 180, 0, "°", signed=True, resettable=True)
        self.slider_rotation.valueChanged.connect(lambda v: self._on_inspector_slider("rotation", v))
        flip_row = QHBoxLayout()
        flip_row.setSpacing(6)
        flip_row.addWidget(self._icon_button("flip_h", "Specchia la foto da sinistra a destra", lambda: self._flip_selected("h"),
                                             "Specchia orizz.", "SoftButton"))
        flip_row.addWidget(self._icon_button("flip_v", "Capovolgi la foto dall'alto in basso", lambda: self._flip_selected("v"),
                                             "Specchia vert.", "SoftButton"))
        lay.addLayout(flip_row)
        lay.addStretch()
        return page

    def _build_photo_tab_color(self) -> QWidget:
        page, lay = self._tab_page()
        # Filtri pronti: miniature della foto selezionata con ogni filtro applicato
        self._section_header(lay, "Filtri")
        presets = QGridLayout()
        presets.setSpacing(4)
        self.preset_buttons: Dict[str, QToolButton] = {}
        for i, (key, name, _values) in enumerate(PRESETS):
            b = QToolButton()
            b.setObjectName("LayoutTile")
            b.setText(name)
            b.setToolTip(f"Filtro «{name}»: poi puoi ritoccare le singole regolazioni" if key != "original"
                         else "Toglie filtri e regolazioni: la foto torna com'era")
            b.setIconSize(QSize(54, 54))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setFixedHeight(82)
            b.clicked.connect(lambda _c=False, k=key: self._apply_preset(k))
            presets.addWidget(b, i // 3, i % 3)
            self.preset_buttons[key] = b
        lay.addLayout(presets)

        self._section_header(lay, "Regolazioni")
        self.chk_auto = ToggleSwitch("Miglioramento automatico")
        self.chk_auto.setToolTip("Sistema da solo contrasto e colori (livelli automatici): un buon punto di partenza")
        self.chk_auto.toggled.connect(lambda c: self._set_adjust_flag("auto", c))
        lay.addWidget(self.chk_auto)
        self.adjust_sliders: Dict[str, QSlider] = {}

        def adjust_slider(key, title, tip, lo=-100):
            slider = self._make_slider(lay, title, lo, 100, 0, signed=lo < 0, resettable=True)
            slider.setToolTip(tip)
            slider.valueChanged.connect(lambda v, k=key: self._on_inspector_slider(k, v))
            # Trascinando, l'anteprima si calcola veloce su una copia piccola; al rilascio a piena qualità
            slider.sliderPressed.connect(self._begin_color_draft)
            slider.sliderReleased.connect(self._end_color_draft)
            self.adjust_sliders[key] = slider

        for key, title, tip in (
            ("brightness", "Luminosità", "Schiarisci (+) o scurisci (−) la foto"),
            ("contrast", "Contrasto", "Più (+) o meno (−) differenza tra chiari e scuri"),
            ("shadows", "Ombre", "Schiarisci (+) le zone scure senza toccare il cielo: utile per le foto in controluce"),
            ("highlights", "Luci", "Recupera (−) le zone troppo chiare, come un cielo bruciato, o schiariscile (+)"),
            ("saturation", "Saturazione", "Colori più vivi (+) o più spenti (−)"),
            ("warmth", "Calore", "Toni più caldi, verso l'arancio (+), o più freddi, verso il blu (−)"),
            ("tint", "Tinta", "Corregge le dominanti: verso il magenta (+) o verso il verde (−)"),
        ):
            adjust_slider(key, title, tip)
        self.chk_bw = ToggleSwitch("Bianco e nero")
        self.chk_bw.setToolTip("Converte la foto in bianco e nero (con Calore ottieni un viraggio seppia o freddo)")
        self.chk_bw.toggled.connect(self._set_bw)
        lay.addWidget(self.chk_bw)

        self._section_header(lay, "Effetti")
        adjust_slider("sharpness", "Nitidezza", "Rende più definiti i dettagli delle foto un po' morbide", 0)
        adjust_slider("vignette", "Vignettatura",
                      "Bordi più scuri (−) per portare l'occhio al centro, o più chiari (+)")
        adjust_slider("fade", "Sbiadito", "Neri più morbidi e opachi, effetto pellicola", 0)
        adjust_slider("grain", "Grana", "Leggera grana da pellicola", 0)

        self.btn_before_after = self._icon_button(
            "compare", "Tieni premuto per vedere le foto senza filtri e regolazioni, poi rilascia",
            lambda: None, "Prima / dopo (tieni premuto)", "SoftButton")
        self.btn_before_after.pressed.connect(lambda: self._show_original(True))
        self.btn_before_after.released.connect(lambda: self._show_original(False))
        lay.addWidget(self.btn_before_after)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self._icon_button("reset", "Riporta tutte le regolazioni colore a zero", self._reset_colors,
                                        "Reimposta colori", "SoftButton"))
        row.addWidget(self._apply_to_button(
            self._apply_colors_to_all, "Copia queste regolazioni colore sulle foto di questa pagina\n"
            "o su tutte le foto del progetto (non quelle delle pagine bloccate)"))
        lay.addLayout(row)
        lay.addStretch()
        return page

    def _apply_to_button(self, slot, tooltip: str) -> QPushButton:
        """Pulsante «Applica a…»: alle foto della pagina della foto selezionata o a tutto il progetto."""
        btn = self._button("Applica a…", lambda: None, obj="Ghost", tooltip=tooltip)
        menu = QMenu(btn)
        menu.addAction("Foto di questa pagina", lambda: slot("page"))
        menu.addAction("Tutte le foto del progetto", lambda: slot("all"))
        btn.setMenu(menu)
        return btn

    def _build_photo_tab_style(self) -> QWidget:
        page, lay = self._tab_page()
        self._section_header(lay, "Cornice")
        self.slider_radius = self._make_slider(lay, "Angoli arrotondati", 0, 200, 0, " px")
        self.slider_radius.valueChanged.connect(lambda v: self._on_inspector_slider("radius", v))
        self.slider_border = self._make_slider(lay, "Spessore bordo", 0, 40, 0, " px")
        self.slider_border.valueChanged.connect(lambda v: self._on_inspector_slider("border", v))
        self.btn_border_color = self._icon_button("plus", "Colore del bordo", self._pick_photo_border_color, "Colore bordo", "SoftButton")
        self.btn_border_color.setIcon(swatch_icon(QColor("#FFFFFF")))
        lay.addWidget(self.btn_border_color)

        self._section_header(lay, "Trasparenza e ombra")
        self.slider_opacity = self._make_slider(lay, "Opacità", 5, 100, 100, "%", resettable=True)
        self.slider_opacity.setToolTip("Rendi la foto trasparente (100% = piena)")
        self.slider_opacity.valueChanged.connect(lambda v: self._on_inspector_slider("opacity", v))
        self.slider_shadow = self._make_slider(lay, "Ombra", 0, 100, 0, "%", resettable=True)
        self.slider_shadow.setToolTip("Ombra morbida sotto la foto, per staccarla dallo sfondo")
        self.slider_shadow.valueChanged.connect(lambda v: self._on_inspector_slider("shadow", v))

        self._section_header(lay, "Copia lo stile su altre foto")
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self._icon_button("duplicate", kb("Copia angoli, bordo, opacità, ombra e colori di questa foto (Ctrl+Shift+C)"),
                                        self._copy_style, "Copia stile", "SoftButton"))
        self.btn_paste_style = self._icon_button("plus", kb("Incolla lo stile copiato sulle foto selezionate (Ctrl+Shift+V)"),
                                                 self._paste_style, "Incolla stile", "SoftButton")
        row.addWidget(self.btn_paste_style)
        lay.addLayout(row)
        lay.addWidget(self._apply_to_button(
            self._apply_style_to_all_photos, "Copia angoli, bordo, colore del bordo, opacità e ombra sulle foto di\n"
            "questa pagina o su tutte le foto del progetto (non quelle delle pagine bloccate)"))
        lay.addStretch()
        return page

    def _build_text_inspector(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(12)
        icon = QLabel()
        icon.setPixmap(icon_pixmap("text", THEME["text"], 28))
        icon.setFixedSize(40, 40)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(icon)
        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        self.lbl_text_title = self._label("Testo", "SelName")
        head_text.addWidget(self.lbl_text_title)
        sub = self._label("Doppio clic sul testo per scriverci", "Hint")
        sub.setWordWrap(True)
        head_text.addWidget(sub)
        head.addLayout(head_text, 1)
        lay.addLayout(head)

        self.text_tabs = QStackedWidget()
        lay.addWidget(self._seg_tabs([
            ("Testo", "Contenuto, carattere, colore"),
            ("Disponi", "Allinea, distribuisci, blocca"),
        ], self.text_tabs))
        lay.addWidget(self.text_tabs)

        tp, tl = self._tab_page()
        tl.addWidget(self._caption_inspector_box())
        self.edit_text = QPlainTextEdit()
        self.edit_text.setPlaceholderText("Scrivi qui il testo… (Invio per andare a capo)")
        self.edit_text.setFixedHeight(72)
        self.edit_text.textChanged.connect(self._on_text_content_changed)
        tl.addWidget(self.edit_text)

        self._section_header(tl, "Carattere")
        self.combo_font = QFontComboBox()
        self.combo_font.setToolTip("Tipo di carattere")
        self.combo_font.currentFontChanged.connect(lambda f: self._on_text_prop("font", f.family()))
        tl.addWidget(self.combo_font)
        self.slider_text_size = self._make_slider(tl, "Dimensione", 12, 400, 72, " px")
        self.slider_text_size.valueChanged.connect(lambda v: self._on_text_prop("size", v))
        style_row = QHBoxLayout()
        style_row.setSpacing(6)
        self.btn_text_bold = self._soft_toggle("Grassetto", "Testo in grassetto", lambda c: self._on_text_prop("bold", c))
        self.btn_text_italic = self._soft_toggle("Corsivo", "Testo in corsivo", lambda c: self._on_text_prop("italic", c))
        style_row.addWidget(self.btn_text_bold)
        style_row.addWidget(self.btn_text_italic)
        tl.addLayout(style_row)
        tl.addWidget(self._label("Allineamento delle righe"))
        align_row = QHBoxLayout()
        align_row.setSpacing(4)
        self.text_align_buttons: Dict[str, QToolButton] = {}
        align_group = QButtonGroup(tp)
        align_group.setExclusive(True)
        for key, text in (("left", "Sinistra"), ("center", "Centro"), ("right", "Destra")):
            b = self._soft_toggle(text, f"Righe allineate a {text.lower()}", lambda _c=False, k=key: self._on_text_prop("align", k))
            align_group.addButton(b)
            align_row.addWidget(b)
            self.text_align_buttons[key] = b
        tp._align_group = align_group
        tl.addLayout(align_row)
        self.slider_line_height = self._make_slider(tl, "Interlinea", 60, 250, 100, "%", resettable=True)
        self.slider_line_height.setToolTip("Distanza tra le righe (100% = normale)")
        self.slider_line_height.valueChanged.connect(lambda v: self._on_text_prop("line_height", v))
        self.slider_letter_spacing = self._make_slider(tl, "Spaziatura lettere", -10, 60, 0, "%",
                                                       signed=True, resettable=True)
        self.slider_letter_spacing.setToolTip("Lettere più distanziate (+) o più strette (−)")
        self.slider_letter_spacing.valueChanged.connect(lambda v: self._on_text_prop("letter_spacing", v))

        self._section_header(tl, "Colore ed effetti")
        self.btn_text_color = self._icon_button("plus", "Colore del testo", lambda: self._pick_text_color("color"),
                                                "Colore testo", "SoftButton")
        tl.addWidget(self.btn_text_color)
        self.slider_text_outline = self._make_slider(tl, "Contorno", 0, 40, 0, " px", resettable=True)
        self.slider_text_outline.setToolTip("Bordo attorno alle lettere: rende il testo leggibile sopra qualsiasi foto")
        self.slider_text_outline.valueChanged.connect(lambda v: self._on_text_prop("outline", v))
        self.btn_outline_color = self._icon_button("plus", "Colore del contorno delle lettere",
                                                   lambda: self._pick_text_color("outline"), "Colore contorno", "SoftButton")
        tl.addWidget(self.btn_outline_color)
        self.chk_text_shadow = ToggleSwitch("Ombra dietro al testo")
        self.chk_text_shadow.setToolTip("Rende il testo leggibile anche sopra le foto")
        self.chk_text_shadow.toggled.connect(lambda c: self._on_text_prop("shadow", c))
        tl.addWidget(self.chk_text_shadow)
        box_row = QHBoxLayout()
        box_row.setSpacing(6)
        self.chk_text_box = ToggleSwitch("Etichetta")
        self.chk_text_box.setToolTip("Riquadro colorato dietro al testo")
        self.chk_text_box.toggled.connect(lambda c: self._on_text_prop("box", c))
        box_row.addWidget(self.chk_text_box)
        self.btn_box_color = self._icon_button("plus", "Colore e trasparenza dell'etichetta", lambda: self._pick_text_color("box"),
                                               "Colore etichetta", "SoftButton")
        box_row.addWidget(self.btn_box_color)
        tl.addLayout(box_row)
        self.slider_text_opacity = self._make_slider(tl, "Opacità", 5, 100, 100, "%", resettable=True)
        self.slider_text_opacity.valueChanged.connect(lambda v: self._on_text_prop("opacity", v))
        tl.addStretch()
        self.text_tabs.addWidget(tp)

        dp, dl = self._tab_page()
        self._build_align_block(dl)
        dl.addStretch()
        self.text_tabs.addWidget(dp)
        lay.addStretch()
        return page

    def _build_shape_inspector(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(12)
        self.lbl_shape_icon = QLabel()
        self.lbl_shape_icon.setFixedSize(40, 40)
        self.lbl_shape_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(self.lbl_shape_icon)
        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        self.lbl_shape_title = self._label("Forma", "SelName")
        head_text.addWidget(self.lbl_shape_title)
        self.lbl_shape_info = self._label("", "Hint")
        self.lbl_shape_info.setWordWrap(True)
        head_text.addWidget(self.lbl_shape_info)
        head.addLayout(head_text, 1)
        lay.addLayout(head)

        self.shape_tabs = QStackedWidget()
        lay.addWidget(self._seg_tabs([
            ("Forma", "Tipo, riempimento, bordo, opacità e rotazione"),
            ("Disponi", "Allinea, distribuisci, blocca"),
        ], self.shape_tabs))
        lay.addWidget(self.shape_tabs)

        fp, fl = self._tab_page()
        kind_row = QHBoxLayout()
        kind_row.setSpacing(8)
        kind_row.addWidget(self._label("Tipo"))
        self.combo_shape_kind = QComboBox()
        self.combo_shape_kind.setIconSize(QSize(16, 16))
        for kind, name in SHAPE_KINDS:
            self.combo_shape_kind.addItem(make_icon("shape_" + kind, THEME["text"], 16), name, kind)
        self.combo_shape_kind.setToolTip("Cambia la forma tenendo colori e posizione")
        self.combo_shape_kind.currentIndexChanged.connect(
            lambda i: self._on_shape_prop("kind", self.combo_shape_kind.itemData(i)))
        kind_row.addWidget(self.combo_shape_kind, 1)
        fl.addLayout(kind_row)

        # Riempimento (non per linee e frecce)
        self.shape_fill_box = QWidget()
        fb = QVBoxLayout(self.shape_fill_box)
        fb.setContentsMargins(0, 0, 0, 0)
        fb.setSpacing(6)
        self._section_header(fb, "Riempimento")
        self.shape_fill_row = ColorSwatchRow(allow_none=True)
        self.shape_fill_row.setToolTip("Il primo campione toglie il riempimento: resta solo il bordo")
        self.shape_fill_row.color_picked.connect(lambda c: self._set_shape_color("fill", c))
        self.shape_fill_row.custom_requested.connect(lambda: self._pick_shape_color("fill"))
        fb.addWidget(self.shape_fill_row)
        fl.addWidget(self.shape_fill_box)

        stroke_head = QHBoxLayout()
        stroke_head.setContentsMargins(0, 0, 0, 0)
        self.lbl_shape_stroke = self._label("Bordo", "SectionTitle")
        stroke_head.addWidget(self.lbl_shape_stroke)
        stroke_head.addStretch()
        fl.addLayout(stroke_head)
        self.shape_stroke_row = ColorSwatchRow()
        self.shape_stroke_row.color_picked.connect(lambda c: self._set_shape_color("stroke", c))
        self.shape_stroke_row.custom_requested.connect(lambda: self._pick_shape_color("stroke"))
        fl.addWidget(self.shape_stroke_row)
        self.slider_shape_stroke = self._make_slider(fl, "Spessore", 0, 80, 0, " px")
        self.slider_shape_stroke.setToolTip("Spessore del bordo (0 = senza bordo) o della linea")
        self.slider_shape_stroke.valueChanged.connect(lambda v: self._on_shape_prop("stroke_width", v))
        dash_row = QHBoxLayout()
        dash_row.setSpacing(8)
        dash_row.addWidget(self._label("Tratto"))
        self.combo_shape_dash = QComboBox()
        for key, text in (("solid", "Continuo"), ("dash", "Tratteggiato"), ("dot", "A puntini")):
            self.combo_shape_dash.addItem(text, key)
        self.combo_shape_dash.currentIndexChanged.connect(
            lambda i: self._on_shape_prop("stroke_style", self.combo_shape_dash.itemData(i)))
        dash_row.addWidget(self.combo_shape_dash, 1)
        fl.addLayout(dash_row)

        self.shape_radius_box = QWidget()
        rb = QVBoxLayout(self.shape_radius_box)
        rb.setContentsMargins(0, 0, 0, 0)
        self.slider_shape_radius = self._make_slider(rb, "Angoli arrotondati", 0, 300, 0, " px")
        self.slider_shape_radius.valueChanged.connect(lambda v: self._on_shape_prop("radius", v))
        fl.addWidget(self.shape_radius_box)

        self._section_header(fl, "Trasparenza e rotazione")
        self.slider_shape_opacity = self._make_slider(fl, "Opacità", 5, 100, 100, "%", resettable=True)
        self.slider_shape_opacity.valueChanged.connect(lambda v: self._on_shape_prop("opacity", v))
        self.slider_shape_rotation = self._make_slider(fl, "Angolo", -180, 180, 0, "°", signed=True, resettable=True)
        self.slider_shape_rotation.setToolTip("Puoi ruotare anche col pallino sopra la forma (Shift: scatti di 15°)")
        self.slider_shape_rotation.valueChanged.connect(lambda v: self._on_shape_prop("rotation", v))
        fl.addStretch()
        self.shape_tabs.addWidget(fp)

        dp, dl = self._tab_page()
        self._build_align_block(dl)
        dl.addStretch()
        self.shape_tabs.addWidget(dp)
        lay.addStretch()
        return page
