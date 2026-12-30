"""Costruzione dell'interfaccia: barre, strumenti, azioni e helper per i widget."""
import os
from typing import Optional

from PyQt6.QtCore import Qt, QPoint, QPointF, QRect, QRectF, QSize, QKeyCombination, QTimer, QUrl
from PyQt6.QtGui import QPixmap, QPainter, QPen, QColor, QAction, QActionGroup, QIcon, QKeySequence, QDesktopServices
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QComboBox, QSpinBox, QSlider, QFrame,
    QMenu, QSplitter, QToolButton, QScrollArea, QAbstractSpinBox, QSizePolicy, QMessageBox, QStackedWidget,
    QApplication
)

from scrollr import __version__
from scrollr.config import REPO_URL, VIDEO_SUPPORTED
from scrollr.canvas.frame_meter import FrameMeter
from scrollr.canvas.photo_item import PhotoItem
from scrollr.dialogs import ShortcutsDialog
from scrollr.icons import icon_pixmap, make_icon
from scrollr.keys import HISTORY_KEY, kb
from scrollr.theme import THEME
from scrollr.widgets import FollowEnabled, OptionsBar, PanelScroll, SelectionBar, StatusHint, ValueSpin


class UiMixin:
    """Costruzione dell'interfaccia: barre, strumenti, azioni e helper per i widget."""

    # ================= COSTRUZIONE INTERFACCIA =================
    @staticmethod
    def _label(text: str, obj: str = "FieldLabel") -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName(obj)
        if obj == "SectionTitle":
            lbl.setIndent(0)  # Il foglio di stile la rientrerebbe di qualche pixel rispetto al resto del pannello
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
            color = THEME["accent_ink"] if obj == "Primary" else THEME["danger_text"] if obj == "Danger" else THEME["text"]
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

    # Sezioni del pannello sinistro chiuse la prima volta (poi restano come le lascia l'utente)
    CLOSED_SECTIONS = ("numbers",)

    def _fold_section(self, layout: QVBoxLayout, key: str, title: str, trailing=(), stretch: int = 0):
        """
        Sezione del pannello che si chiude e si riapre con un clic sul titolo (lo stato si ricorda).
        `trailing`: widget a destra del titolo, sempre in vista; None = da lì in poi allineati a destra.
        Ritorna (pulsante del titolo, layout del contenuto).
        """
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(2)
        btn = QPushButton(title)
        btn.setObjectName("FoldButton")
        btn.setIconSize(QSize(12, 12))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        head.addWidget(btn)
        for w in trailing or (None,):
            if w is None:
                head.addStretch()
            else:
                head.addWidget(w)
        layout.addLayout(head)
        body = QWidget()
        inner = QVBoxLayout(body)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(8)
        layout.addWidget(body, stretch)
        if not hasattr(self, "_folds"):
            self._folds = {}
        self._folds[key] = (btn, body)
        btn.clicked.connect(lambda: self._set_section_open(key, not self._section_open(key), save=True))
        self._set_section_open(key, key not in self._closed_sections())
        return btn, inner

    def _closed_sections(self) -> list:
        saved = self._settings().value("panel_closed")
        if saved is None:
            return list(self.CLOSED_SECTIONS)
        return [k for k in ([saved] if isinstance(saved, str) else list(saved)) if k]

    def _section_open(self, key: str) -> bool:
        return not self._folds[key][1].isHidden()

    def _set_section_open(self, key: str, on: bool, save: bool = False):
        btn, body = self._folds[key]
        body.setVisible(on)
        btn.setIcon(make_icon("chevron_down" if on else "chevron_right", THEME["muted"], 12))
        btn.setToolTip("Clic per chiudere la sezione" if on else "Clic per aprire la sezione")
        if save:
            # Una stringa vuota al posto dell'elenco vuoto: QSettings lo rileggerebbe come «mai salvato»
            self._settings().setValue("panel_closed", [k for k in self._folds if not self._section_open(k)] or "")

    def _scroll_panel(self, content: QWidget, width: int, max_width: int) -> QScrollArea:
        """Pannello laterale che scorre in verticale; trascinandone il bordo si allarga da `width` a `max_width`."""
        scroll = PanelScroll(content, width, max_width)
        scroll.setObjectName("PanelScroll")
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
        # Il pannello non va oltre il suo contenuto: allargandolo non resta una fascia vuota a lato.
        # La larghezza minima la dà il contenuto (vedi PanelScroll)
        dock.setMaximumWidth(content.maximumWidth())
        return dock

    # ================= BARRA SULLA SELEZIONE =================
    def _build_selection_bar(self, parent: QWidget):
        """
        Barra che compare sopra (o sotto) gli elementi selezionati, con le azioni su foto, testi e forme.
        I comandi stanno dove si guarda; tutti si trovano anche nei menu Modifica e Inserisci.
        """
        bar = SelectionBar(parent)
        t = THEME["text"]
        bar.add("rot_left", make_icon("rot_left", t), "Ruota di 90° a sinistra", lambda: self._rotate_selected_by(-90))
        bar.add("rot_right", make_icon("rot_right", t), "Ruota di 90° a destra", lambda: self._rotate_selected_by(90))
        bar.add("level", make_icon("level", t), "Raddrizza (angolo 0°)", lambda: self._set_selected_rotation(0))
        bar.add_separator()
        bar.add("front", make_icon("front", t), "Porta davanti, sopra gli altri elementi", self._bring_to_front)
        bar.add("back", make_icon("back", t), "Manda dietro, sotto gli altri elementi", self._send_to_back)
        bar.add_separator()
        bar.add("crop", make_icon("crop", t), kb("Ritaglia o scontorna la foto… (Ctrl+Shift+R)"), self._crop_photo)
        bar.add("free", make_icon("scatter", t, on_color=THEME["accent"]), "",
                lambda: (self._toggle_free_selected(), self._update_tool_states()), checkable=True)
        bar.add("swap", make_icon("swap", t), kb("Scambia di posto le 2 foto selezionate\n"
                                                 "(Ctrl+clic per selezionare la seconda)"),
                self.swap_two_selected_photos)
        bar.add_separator()
        bar.add("lock", make_icon("unlock", t), "",
                lambda: (self._toggle_lock_selected(), self._update_tool_states()), checkable=True)
        bar.add("duplicate", make_icon("duplicate", t), kb("Duplica (Ctrl+D)"), self._duplicate_selected)
        bar.add("trash", make_icon("trash", THEME["danger_text"]), kb("Elimina dalla tela (Canc)"), self._delete_selected)
        bar.pointer_released.connect(self._queue_selection_bar)
        self.sel_bar = bar
        self._selbar_timer = QTimer(self)
        self._selbar_timer.setSingleShot(True)
        self._selbar_timer.setInterval(0)
        self._selbar_timer.timeout.connect(self._place_selection_bar)
        # La barra segue la selezione quando la vista scorre o cambia zoom
        for view in (self.view, self.page_grid):
            view.horizontalScrollBar().valueChanged.connect(self._queue_selection_bar)
            view.verticalScrollBar().valueChanged.connect(self._queue_selection_bar)
            view.zoom_changed.connect(self._queue_selection_bar)

    def _queue_selection_bar(self, *_):
        timer = getattr(self, "_selbar_timer", None)
        if timer is not None:
            timer.start()

    def _update_tool_states(self):
        """Pulsanti della barra sulla selezione adatti a ciò che è selezionato, poi la barra si riposiziona."""
        bar = getattr(self, "sel_bar", None)
        if bar is None:
            return
        elements = self._selected_elements()
        photos = self._selected_photos()
        keys = ["rot_left", "rot_right", "level", "front", "back", "lock", "duplicate", "trash"]
        if photos:
            keys += ["crop", "free"]
            if len(photos) == 2:
                keys.append("swap")
        bar.show_only(keys)
        self._update_props_panel()
        locked = bool(elements) and all(it.locked for it in elements)
        lock = bar.buttons["lock"]
        lock.setChecked(locked)
        lock.setIcon(make_icon("lock" if locked else "unlock", THEME["accent"] if locked else THEME["text"]))
        lock.setToolTip("Sblocca la posizione" if locked else
                        kb("Blocca la posizione: l'elemento non si sposta più trascinandolo (Ctrl+L)"))
        free = bar.buttons["free"]
        is_free = bool(photos) and all(p.free for p in photos)
        free.setChecked(is_free)
        free.setToolTip("Rimetti nella disposizione della pagina" if is_free else
                        "Rendi libera: esce dalla disposizione e resta dove la metti")
        bar.buttons["crop"].setEnabled(len(photos) == 1)
        self._queue_selection_bar()

    def _selection_scene_rect(self) -> QRectF:
        """Riquadro sulla tela degli elementi selezionati (le foto senza maniglie né ombra)."""
        rect = QRectF()
        for it in self._selected_elements():
            r = it.mapRectToScene(QRectF(0, 0, it.cell_w, it.cell_h)) if isinstance(it, PhotoItem) \
                else it.sceneBoundingRect()
            rect = rect.united(r)
        return rect

    # Quanto «costa» alla barra stare sopra un'altra foto, in pixel di distanza dalla selezione: sotto questa
    # distanza preferisce uscire dalla pagina
    BAR_ON_PAGE_COST = 120

    def _page_areas(self, area: QWidget):
        """Pagine e comandi delle pagine (nome, pulsanti, «+» e catena) nei pixel di `area`."""
        sc = self.scene
        pages, controls = [], []
        views = self.page_grid.tiles if self._grid_mode() else [self.view] * sc.num_frames
        for k, view in enumerate(views[:sc.num_frames]):
            page = QRectF(k * sc.frame_w, 0, sc.frame_w, sc.frame_h)
            a, b = (view.viewport().mapTo(area, view.mapFromScene(pt)) for pt in (page.topLeft(), page.bottomRight()))
            r = QRect(a, b)
            pages.append(r)
            controls.append(QRect(r.left(), r.top() - 28, r.width(), 26))
            if not self._grid_mode():
                controls += [QRect(x - 13, r.bottom() + 4, 26, 48) for x in (r.left(), r.right())]
        return pages, controls

    def _place_selection_bar(self):
        """
        Mette la barra accanto alla selezione, nel posto che copre meno: mai sui nomi e sui pulsanti delle
        pagine e, se basta spostarla di poco, fuori dalla pagina invece che sulle altre foto. Nascosta mentre
        si trascina.
        """
        bar = getattr(self, "sel_bar", None)
        if bar is None:
            return
        elements = self._selected_elements()
        area = bar.parentWidget()
        if not elements or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            bar.hide()
            return
        rect = self._selection_scene_rect()
        if self._grid_mode():
            k = max(0, min(self.scene.num_frames - 1, int(rect.center().x() // self.scene.frame_w)))
            tiles = self.page_grid.tiles
            if k >= len(tiles):
                bar.hide()
                return
            view = tiles[k]
            visible = QRect(self.page_grid.viewport().mapTo(area, QPoint(0, 0)), self.page_grid.viewport().size())
        else:
            view = self.view
            visible = QRect(view.viewport().mapTo(area, QPoint(0, 0)), view.viewport().size())

        def to_area(pt: QPointF) -> QPoint:
            return view.viewport().mapTo(area, view.mapFromScene(pt))

        top_left, bottom_right = to_area(rect.topLeft()), to_area(rect.bottomRight())
        sel = QRect(top_left, bottom_right).normalized()
        if not sel.intersects(visible):
            bar.hide()
            return
        bar.adjustSize()
        w, h = bar.width(), bar.height()
        # Le forme hanno il pallino per ruotare sopra: lì la barra sta più in alto
        gap_above = 34 if any(not isinstance(it, PhotoItem) for it in elements) else 14
        x = sel.center().x() - w // 2
        x = max(visible.left() + 6, min(visible.right() - 6 - w, x))
        pages, controls = self._page_areas(area)
        near = [r for r in pages if r.intersects(sel)]
        places = [sel.top() - gap_above - h, sel.bottom() + 14]
        if near:
            places += [min(r.top() for r in near) - 32 - h,
                       max(r.bottom() for r in near) + (8 if self._grid_mode() else 54)]
        best = None
        for y in places:
            if y < visible.top() + 6 or y + h > visible.bottom() - 6:
                continue
            r = QRect(x, y, w, h)
            cost = sel.top() - (y + h) if y < sel.top() else y - sel.bottom()
            if any(r.intersects(c) for c in controls):
                cost += 10000
            if any(r.intersects(p) for p in pages):
                cost += self.BAR_ON_PAGE_COST
            if best is None or cost < best[0]:
                best = (cost, y)
        # Nessun posto (selezione più alta della finestra): in cima alla vista
        bar.move(x, best[1] if best else visible.top() + 6)
        bar.show()
        bar.raise_()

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
        self.lbl_fps = self._label("", "FpsLabel")
        self.lbl_fps.setToolTip("Fotogrammi al secondo e tempo di ogni fotogramma mentre sposti o ingrandisci la tela.\n"
                                "Sotto i 17 ms è fluido. Con movimenti lenti gli fps scendono perché c'è meno da\n"
                                "disegnare: in quel caso conta il tempo di ogni fotogramma.")
        self.lbl_fps.hide()
        tl.addWidget(self.lbl_fps)
        self.frame_meter = FrameMeter(self)
        self.frame_meter.text_changed.connect(self.lbl_fps.setText)
        self.scene.frame_meter = self.frame_meter
        lay.addWidget(tabs)
        # In fila (una sola vista sulla striscia) oppure a scacchiera (una vista per pagina)
        self.canvas_stack = QStackedWidget()
        self.canvas_stack.addWidget(self.view)
        self.canvas_stack.addWidget(self.page_grid)
        lay.addWidget(self.canvas_stack, 1)
        self._build_selection_bar(area)
        return area

    def _set_fps_shown(self, on: bool):
        """Contatore di fluidità sopra la tela (menu Vista)."""
        self._settings().setValue("show_fps", bool(on))
        self.lbl_fps.setVisible(bool(on))
        self.frame_meter.set_enabled(bool(on))

    def _update_doc_tab(self):
        if not hasattr(self, "lbl_doc_tab"):
            return
        name = os.path.basename(self.project_path) if self.project_path else "Senza titolo"
        star = "*" if self._history and self._is_dirty() else ""
        zoom = round(self._current_zoom() * 100)
        self.lbl_doc_tab.setText(f"{name} · {zoom}%{star}")

    def _refresh_bg_swatches(self):
        """Il campione del pulsante Sfondo mostra il tipo di sfondo: colore, sfumatura o foto."""
        size = 16
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.5, 1.5, size - 3, size - 3)
        self.scene.paint_canvas_background(p, rect, self._current_page())  # Lo sfondo della pagina corrente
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

        options = self._styled(OptionsBar(), "OptionsBar")
        options.setLayout(self._build_top_bar())
        options.compact = [self.chk_guides, self.chk_snap, self.chk_grid_pages, self.btn_preview]
        root.addWidget(options)

        # Da sinistra: Libreria e pagine | documento | Proprietà. Gli strumenti sugli elementi stanno nella barra
        # che compare sopra la selezione; Testo e Forma nella barra in alto
        workspace = QWidget()
        ws = QHBoxLayout(workspace)
        ws.setContentsMargins(0, 0, 0, 0)
        ws.setSpacing(0)
        ws.addWidget(self._build_document_area(), 1)

        # I due pannelli si allargano trascinandone il bordo (la larghezza scelta si ricorda)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(3)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._dock("Libreria e pagine", self._scroll_panel(self._build_left_panel(), 296, 640)))
        splitter.addWidget(workspace)
        # Proprietà: compare solo quando c'è qualcosa di selezionato (vedi _update_props_panel)
        self.props_dock = self._dock("Proprietà", self._scroll_panel(self._build_inspector(), 286, 520))
        splitter.addWidget(self.props_dock)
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
        self._props_width = right

    def _save_panel_widths(self):
        sizes = self.main_splitter.sizes()
        if len(sizes) == 3:
            right = sizes[2] if self.props_dock.isVisible() and sizes[2] > 0 else self._props_width
            self._settings().setValue("panel_widths", [sizes[0], right])

    def _update_props_panel(self):
        """
        Il pannello Proprietà compare quando si seleziona qualcosa e sparisce quando non c'è selezione.
        Le pagine restano ferme sullo schermo; se l'elemento scelto finisce sotto il pannello, la vista scorre
        quanto basta per mostrarlo. Sparire aspetta un attimo: passando da un elemento all'altro non lampeggia.
        """
        dock = getattr(self, "props_dock", None)
        if dock is None:
            return
        if not hasattr(self, "_props_hide_timer"):
            self._props_hide_timer = QTimer(self)
            self._props_hide_timer.setSingleShot(True)
            self._props_hide_timer.setInterval(150)
            self._props_hide_timer.timeout.connect(lambda: self._set_props_visible(False))
        if self._selected_elements():
            self._props_hide_timer.stop()
            self._set_props_visible(True)
        elif dock.isVisible():
            self._props_hide_timer.start()

    def _set_props_visible(self, on: bool):
        dock = self.props_dock
        if dock.isHidden() == (not on):
            return
        if not on:
            sizes = self.main_splitter.sizes()
            if len(sizes) == 3 and sizes[2] > 0:
                self._props_width = sizes[2]
        self.view.keep_left_on_resize = True
        self.page_grid.keep_left_on_resize = True
        dock.setVisible(on)
        if on:
            sizes = self.main_splitter.sizes()
            if len(sizes) == 3 and sizes[2] != self._props_width:
                total = sum(sizes)
                self.main_splitter.setSizes([sizes[0], total - sizes[0] - self._props_width, self._props_width])
            QTimer.singleShot(0, self._ensure_selection_visible)
        # Vale per tutti i ridimensionamenti dovuti al pannello, poi si spegne: non deve restare per dopo
        if not hasattr(self, "_keep_left_timer"):
            self._keep_left_timer = QTimer(self)
            self._keep_left_timer.setSingleShot(True)
            self._keep_left_timer.setInterval(300)
            self._keep_left_timer.timeout.connect(self._clear_keep_left)
        self._keep_left_timer.start()

    def _clear_keep_left(self):
        self.view.keep_left_on_resize = False
        self.page_grid.keep_left_on_resize = False

    def _ensure_selection_visible(self):
        """
        Scorre la vista quanto basta perché la selezione non resti sotto il pannello appena comparso.
        Se si vede già, o se il pannello non c'entra (sporge da un altro lato), la vista resta ferma.
        """
        if self.scene.mouseGrabberItem() is not None:
            # Tasto ancora premuto sull'elemento: scorrere adesso lo trascinerebbe con la vista
            QTimer.singleShot(50, self._ensure_selection_visible)
            return
        if not self._selected_elements():
            return
        rect = self._selection_scene_rect()
        if self._grid_mode():
            k = max(0, min(self.scene.num_frames - 1, int(rect.center().x() // self.scene.frame_w)))
            if k < len(self.page_grid.tiles):
                tile = self.page_grid.tiles[k]
                r = tile.mapFromScene(rect).boundingRect()
                box = QRect(tile.viewport().mapTo(self.page_grid.widget(), r.topLeft()), r.size())
                in_view = box.translated(self.page_grid.widget().pos())
                if not self._uncover_selection(self.page_grid, in_view):
                    self.page_grid.ensureVisible(box.center().x(), box.center().y(),
                                                 box.width() // 2 + 40, box.height() // 2 + 40)
        elif not self._uncover_selection(self.view, self.view.mapFromScene(rect).boundingRect()):
            self.view.ensureVisible(rect, 40, 40)
        self._queue_selection_bar()

    @staticmethod
    def _uncover_selection(view, box: QRect, margin: int = 40) -> bool:
        """
        Selezione già in vista (`box`, nei pixel della vista): scorre in orizzontale solo se il lato destro è
        coperto, senza far uscire il sinistro. Falso se la selezione è tutta fuori dalla vista.
        """
        area = view.viewport().rect()
        if not box.intersects(area):
            return False
        if box.right() > area.right():
            dx = min(box.right() + margin - area.right(), box.left() - margin)
            if dx > 0:
                view.horizontalScrollBar().setValue(view.horizontalScrollBar().value() + dx)
        return True

    def _build_top_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setContentsMargins(10, 4, 10, 4)
        bar.setSpacing(8)

        tool = QLabel()
        tool.setPixmap(icon_pixmap("ratio", THEME["text"], 18))
        tool.setToolTip("Impostazioni del documento")
        self.btn_undo = self._icon_button("undo", kb("Annulla l'ultima modifica (Ctrl+Z)"), lambda: self.undo())
        self.btn_redo = self._icon_button("redo", kb("Ripeti la modifica annullata (Ctrl+Y)"), lambda: self.redo())
        for b in (self.btn_undo, self.btn_redo):
            b.setEnabled(False)  # Li accende _update_undo_actions
            bar.addWidget(b)
        bar.addWidget(self._vsep())
        bar.addWidget(tool)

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
            spin.setFixedWidth(84)
            spin.valueChanged.connect(lambda _v: self._custom_ratio_timer.start())
        custom_l.addWidget(self.spin_custom_w)
        custom_l.addWidget(self._label("×"))
        custom_l.addWidget(self.spin_custom_h)
        self.custom_size_box.setVisible(False)
        bar.addWidget(self.custom_size_box)

        # Numero di pagine: nascosto, le pagine si aggiungono col «+» sulla tela e si tolgono dal cestino
        # della pagina (resta il valore su cui si basa il resto dell'app)
        self.spin_frames = QSpinBox()
        self.spin_frames.setRange(1, self.MAX_PAGES)
        self.spin_frames.setValue(1)
        self.spin_frames.valueChanged.connect(self._on_frames_changed)
        self.spin_frames.setVisible(False)
        bar.addWidget(self.spin_frames)

        bar.addSpacing(4)
        bar.addWidget(self._vsep())
        bar.addSpacing(4)

        # Inserisci: testo e forme (le altre azioni stanno nella barra sopra la selezione)
        bar.addWidget(self._icon_button("text", kb("Aggiungi un testo sulla tela: titolo, didascalia, numero (Ctrl+T)"),
                                        self.add_text, "Testo"))
        btn_shape = self._icon_button("shape", "Aggiungi una forma: rettangolo, cerchio, stella, linea, freccia…",
                                      lambda: None, "Forma")
        shape_menu = QMenu(btn_shape)
        self._fill_shape_menu(shape_menu)
        btn_shape.setMenu(shape_menu)
        btn_shape.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        bar.addWidget(btn_shape)

        bar.addSpacing(4)
        bar.addWidget(self._vsep())
        bar.addSpacing(4)

        # Guide e Snap come interruttori con icona
        self.chk_guides = self._icon_button("guides", "Guide: mostra le linee di centro delle pagine e, sulle pagine 9:16, la zona sicura dei reel", self._toggle_guides, "Guide", "ToggleButton")
        self.chk_snap = self._icon_button("magnet", "Aggancio: porta le foto su bordi e centri mentre le trascini", self._toggle_snap, "Aggancio", "ToggleButton")
        for btn, icon in ((self.chk_guides, "guides"), (self.chk_snap, "magnet")):
            btn.setCheckable(True)
            btn.setChecked(True)
            btn.setIcon(make_icon(icon, THEME["muted"], 18, on_color=THEME["accent"]))
            btn.clicked.disconnect()
        # Le guide restano come le si è lasciate all'ultimo utilizzo
        self.scene.show_guides = self._settings().value("show_guides", True, type=bool)
        self.chk_guides.setChecked(self.scene.show_guides)
        self.chk_guides.toggled.connect(self._toggle_guides)
        self.chk_snap.toggled.connect(self._toggle_snap)
        bar.addWidget(self.chk_guides)
        bar.addWidget(self.chk_snap)

        # Pagine in fila (come sempre) oppure a scacchiera, in griglia
        self.chk_grid_pages = self._icon_button(
            "grid", "Scacchiera: mostra le pagine in griglia, in righe e colonne, invece che tutte in fila.\n"
            "Cambia solo la vista: la tela e l'esportazione restano uguali.", lambda: None, "Scacchiera", "ToggleButton")
        self.chk_grid_pages.setCheckable(True)
        self.chk_grid_pages.setIcon(make_icon("grid", THEME["muted"], 18, on_color=THEME["accent"]))
        self.chk_grid_pages.toggled.connect(lambda on: self._set_page_view(on))
        bar.addWidget(self.chk_grid_pages)

        bar.addStretch()

        self.btn_preview = self._icon_button("phone", "Anteprima: guarda le pagine una alla volta, come nel "
                                                      "carosello (F5)", self.show_carousel_preview, "Anteprima")
        bar.addWidget(self.btn_preview)
        bar.addSpacing(4)

        # Formato, qualità, pagine e cartella si scelgono tutti nella finestra Esporta
        bar.addWidget(self._button("Esporta…", lambda *_: self.export(), "export", "Primary",
                                   tooltip=kb("Pagine separate o collage intero, formato, risoluzione e cartella "
                                              "(Ctrl+E)")))
        return bar

    def _build_status_bar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.lbl_hint = StatusHint()
        sb.addWidget(self.lbl_hint, 1)

        # Finché il collegamento è acceso un assistente può cambiare il progetto: si vede sempre (_sync_assistant_menu)
        self.btn_assistant = QToolButton()
        self.btn_assistant.setObjectName("SoftButton")
        self.btn_assistant.setIcon(make_icon("spark", THEME["accent_text"], 16))
        self.btn_assistant.setText("Assistente AI acceso")
        self.btn_assistant.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_assistant.setToolTip("Un assistente AI può leggere e cambiare il progetto.\nClicca per aprire la guida, "
                                      "dove si può spegnere.")
        self.btn_assistant.clicked.connect(self.show_assistant_guide)
        self.btn_assistant.hide()
        sb.addPermanentWidget(self.btn_assistant)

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
        Il valore si può anche scrivere a mano (clic, numero, Invio).
        Con resettable=True compare un'icona che riporta lo slider al valore iniziale.
        `fmt` (facoltativo) trasforma il valore nel testo mostrato (es. secondi «0:12»): lì resta solo da leggere."""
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
            FollowEnabled(slider, reset)
        slider.setRange(lo, hi)
        slider.setValue(value)
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        if signed:
            # Lo zero è al centro: niente riempimento da sinistra che suggerirebbe un "livello"
            slider.setObjectName("Signed")
        if fmt is not None:
            chip = self._label(fmt(value), "ValueChip")
            slider.valueChanged.connect(lambda v: chip.setText(fmt(v)))
            # Il valore mostrato cambia anche col solo intervallo (es. durata di un altro video)
            slider.rangeChanged.connect(lambda *_: chip.setText(fmt(slider.value())))
        else:
            chip = ValueSpin(lo, hi, suffix, signed)
            chip.setValue(value)

            def from_slider(v):
                chip.blockSignals(True)
                chip.setValue(v)
                chip.blockSignals(False)

            def from_range(a, b):
                chip.blockSignals(True)
                chip.setRange(a, b)
                chip.setValue(slider.value())
                chip.blockSignals(False)

            slider.valueChanged.connect(from_slider)
            slider.rangeChanged.connect(from_range)
            chip.valueChanged.connect(slider.setValue)
            FollowEnabled(slider, chip)
        slider.value_chip = chip  # Per chi deve spegnerlo o leggerlo insieme allo slider
        row.addWidget(chip)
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
        make("Collega una cartella alla libreria…", lambda *_: self.link_library_folder(), None, m_file)
        make("Esporta…", lambda *_: self.export(), QKeySequence("Ctrl+E"), m_file)
        m_assistant = m_file.addMenu("Assistente AI (in prova)")
        make("Come funziona e come si collega…", self.show_assistant_guide, None, m_assistant)
        m_assistant.addSeparator()
        self.act_assistant = make("Accendi il collegamento", self._toggle_assistant, None, m_assistant)
        self.act_assistant.setCheckable(True)
        m_assistant.addSeparator()
        self.act_assistant_photos = make("Cartella di foto…", self._choose_assistant_photos, None, m_assistant)
        self.act_assistant_export = make("Cartella in cui esportare…", self._choose_assistant_export, None, m_assistant)
        self.act_assistant_model = make("Progetto modello…", self._choose_assistant_model, None, m_assistant)
        self._sync_assistant_menu()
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
        make("Seleziona tutto", self._select_all, QKeySequence.StandardKey.SelectAll, m_edit)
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
        make("Rimescola le foto della pagina corrente", self.shuffle_canvas_photos, None, m_edit)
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
        make("Nota della pagina corrente…", lambda: self._edit_page_note(self._current_page()), None, m_pages)
        make("Unisci o separa «a cavallo» con la pagina successiva",
             lambda: self._toggle_page_joined(self._current_page()), None, m_pages)
        self.menu_page_layout = m_pages.addMenu("Disposizione della pagina corrente")
        self.menu_page_layout.aboutToShow.connect(self._rebuild_current_page_layout_menu)
        make("Svuota la pagina corrente", lambda: self._clear_page(), None, m_pages)
        m_pages.addSeparator()
        make("Sfondo della pagina corrente…", self._open_background_dialog, None, m_pages)
        make("Elimina la pagina corrente", lambda: self._delete_page(self._current_page()), None, m_pages)
        hint = m_pages.addAction("(Pagina corrente = quella evidenziata: clicca una pagina per sceglierla)")
        hint.setEnabled(False)

        m_view = menubar.addMenu("&Vista")
        make("Anteprima carosello", self.show_carousel_preview, QKeySequence("F5"), m_view)
        make("Cronologia…", self.show_history_panel, QKeySequence(HISTORY_KEY), m_view)
        self.act_grid_pages = make("Pagine a scacchiera", lambda on: self._set_page_view(on), None, m_view)
        self.act_grid_pages.setCheckable(True)
        self.act_fps = make("Mostra fluidità (fps)", lambda on: self._set_fps_shown(on), None, m_view)
        self.act_fps.setCheckable(True)
        self.act_fps.setChecked(self._settings().value("show_fps", False, type=bool))
        self._set_fps_shown(self.act_fps.isChecked())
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
        make("Usare un assistente AI…", self.show_assistant_guide, None, m_help)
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
