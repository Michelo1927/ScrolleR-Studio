"""Pagine del carosello e anteprima."""
import hashlib
import math
import os
import random
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QPoint, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QPixmap, QImage, QPainter
from PyQt6.QtWidgets import QApplication, QMenu

from scrollr.canvas.caption_item import CaptionItem
from scrollr.canvas.photo_item import PhotoItem
from scrollr.canvas.shape_item import ShapeItem
from scrollr.canvas.text_item import TextItem
from scrollr.canvas.view import CanvasView
from scrollr.dialogs import CarouselPreview, PageOrderDialog
from scrollr.icons import make_icon
from scrollr.imaging import IMAGE_CACHE
from scrollr.keys import kb
from scrollr.progress import SmoothProgress
from scrollr.theme import THEME
from scrollr.widgets import PageNotePopup
from scrollr.window.video_page import VideoPageRenderer


class PagesMixin:
    """Pagine del carosello e anteprima."""

    # ---------- Pagine ----------
    def _page_of(self, it) -> int:
        return int(math.floor(self._element_rect(it).center().x() / self.scene.frame_w))

    def _current_page(self) -> int:
        """La pagina corrente: quella evidenziata, scelta cliccandola (o con le frecce del pannello Pagina)."""
        return max(0, min(self.scene.num_frames - 1, self.scene.active_page))

    def _set_active_page(self, k: int, show: bool = False):
        """Rende k la pagina corrente; con `show` la porta anche in vista se è fuori dallo schermo."""
        k = max(0, min(self.scene.num_frames - 1, k))
        before = self.scene.active_page
        changed = k != before
        self.scene.active_page = k
        if changed:
            self.scene.update_page_marks({before, k})
            self._sync_page_panel()
            self._refresh_bg_swatches()
        if show:
            self._show_page(k)

    def _step_active_page(self, step: int):
        self._set_active_page(self._current_page() + step, show=True)

    def _show_page(self, k: int):
        """Porta la pagina k in vista se non si vede (senza cambiare lo zoom)."""
        if self._grid_mode():
            return
        page = QRectF(k * self.scene.frame_w, 0, self.scene.frame_w, self.scene.frame_h)
        visible = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
        if not visible.contains(page.center()):
            self.view.centerOn(page.center())

    def _trim_page_lists_to_frames(self):
        """Toglie le impostazioni delle pagine che non ci sono più (le pagine nuove partono da quelle comuni)."""
        n = self.scene.num_frames
        for values in self._page_lists():
            del values[n:]
        del self.scene.page_seams[max(0, n - 1):]
        self._trim_page_lists()

    def _insert_page_at(self, i: int):
        """Inserisce una pagina vuota in posizione i (0 = all'inizio): le pagine da i in poi scorrono a destra."""
        n = self.scene.num_frames
        if n >= self.spin_frames.maximum():
            self.statusBar().showMessage(self._page_limit_message(), 4000)
            return
        inside = self.scene.joined(i - 1)  # Pagina nuova in mezzo a un gruppo «a cavallo»: ne fa parte
        if inside and self.scene.page_locked(i - 1):
            self.statusBar().showMessage(f"Le pagine «a cavallo» intorno alla posizione {i + 1} sono bloccate: "
                                         "sbloccale prima", 5000)
            return
        fw = self.scene.frame_w
        for it in self._all_elements():
            if self._page_of(it) >= i:
                it.moveBy(fw, 0)
        for values in self._page_lists():
            if i < len(values):
                values.insert(i, None)
        if inside:
            seams = self.scene.page_seams
            seams.extend([None] * (i + 1 - len(seams)))
            seams[i] = True
        self._seam_added_frames = None
        self._set_frames_silently(n + 1)
        self.scene.active_page = i
        if inside:
            self._relayout_pages([i])
            self.statusBar().showMessage(f"Nuova pagina {i + 1} aggiunta alle pagine «a cavallo»", 5000)
        else:
            self.statusBar().showMessage(f"Nuova pagina {i + 1} aggiunta, vuota: trascinaci delle foto o "
                                         "aggiungile dalla libreria", 6000)
        self._sync_page_panel()
        self._schedule_commit()

    def _insert_page_after(self, k: int):
        self._insert_page_at(k + 1)

    def _on_page_control(self, kind: str, k: int):
        """Pulsanti delle pagine disegnati sulla tela: «+», frecce, duplica, lucchetto, elimina, catena."""
        n = self.scene.num_frames
        if kind == "add":
            self._insert_page_at(max(0, min(n, k)))
        elif kind == "left":
            self._move_page(k, -1)
        elif kind == "right":
            self._move_page(k, 1)
        elif kind == "duplicate":
            self._duplicate_page(k)
        elif kind == "lock":
            self._set_page_lock(k, not self.scene.page_locked(k))
        elif kind == "delete":
            self._delete_page(k)
        elif kind == "join":
            self._set_page_joined(k, not self.scene.joined(k))
        elif kind == "note":
            self._edit_page_note(k)

    # ---------- Nota della pagina ----------
    def _edit_page_note(self, k: int):
        """Riquadro con la nota della pagina k, sotto il suo pulsante: si salva da sola quando si chiude."""
        if not (0 <= k < self.scene.num_frames):
            return
        self._set_active_page(k, show=True)
        popup = PageNotePopup(f"Nota della pagina {k + 1}" if self.scene.num_frames > 1 else "Nota della pagina",
                              self.scene.page_note(k), self)
        popup.finished.connect(lambda text: self._set_page_note(k, text))
        popup.show_near(self._note_button_rect(k), self.screen().availableGeometry())

    def _note_button_rect(self, k: int) -> QRect:
        """Pulsante della nota della pagina k sullo schermo; se è fuori vista, un punto in alto nella tela."""
        area = self._active_view().viewport()
        view = self.view
        if self._grid_mode():
            if k >= len(self.page_grid.tiles):
                return QRect(area.mapToGlobal(area.rect().center()), QSize(1, 1))
            view = self.page_grid.tiles[k]
        for kind, i, r, _enabled in self.scene.page_controls(view.viewportTransform(), view._only_page()):
            if (kind, i) == ("note", k):
                box = QRect(view.viewport().mapToGlobal(r.toRect().topLeft()), r.toRect().size())
                if QRect(area.mapToGlobal(area.rect().topLeft()), area.size()).intersects(box):
                    return box
        return QRect(area.mapToGlobal(area.rect().center() - QPoint(0, area.height() // 4)), QSize(1, 1))

    def _set_page_note(self, k: int, text: str):
        """Scrive la nota della pagina k (vuota = la toglie). Vale anche per le pagine bloccate: non le cambia."""
        text = text.strip()
        if not (0 <= k < self.scene.num_frames) or text == self.scene.page_note(k):
            return
        self._flush_pending_commit()  # La nota è un passaggio a sé in Annulla
        notes = self.scene.page_notes
        notes.extend([None] * (k + 1 - len(notes)))
        notes[k] = text or None
        self._trim_page_lists()
        self.scene.update()
        self.statusBar().showMessage(f"Nota della pagina {k + 1} " + ("salvata" if text else "eliminata"), 3000)
        self._schedule_commit()

    def _duplicate_page(self, k: int):
        """
        Copia la pagina k subito dopo di lei, con foto, testi, forme e impostazioni della pagina.
        Le foto copiate restano nella disposizione della pagina nuova; con «A cavallo» o «Scala» su tutta
        la tela diventano foto libere, così la copia resta identica.
        """
        n = self.scene.num_frames
        if not (0 <= k < n):
            return
        if n >= self.spin_frames.maximum():
            self.statusBar().showMessage(self._page_limit_message(), 4000)
            return
        if self.scene.page_locked(k) and self.scene.joined(k):
            self.statusBar().showMessage(f"La pagina {k + 1} è «a cavallo» e bloccata: sbloccala prima", 5000)
            return
        self._flush_pending_commit()
        split = not self._canvas_mode() and not self.scene.joined(k) and not self.scene.joined(k - 1)
        inside = [it for it in self._all_elements() if self._page_of(it) == k]
        fw = self.scene.frame_w
        # Le pagine dopo k scorrono a destra; le impostazioni della pagina k valgono anche per la copia
        for it in self._all_elements():
            if self._page_of(it) > k:
                it.moveBy(fw, 0)
        for values in self._page_lists():
            if k < len(values):
                values.insert(k + 1, dict(values[k]) if isinstance(values[k], dict) else values[k])
        if k + 1 < len(self.scene.page_locks):
            self.scene.page_locks[k + 1] = None  # La copia di una pagina bloccata nasce sbloccata
        if k + 1 < len(self.scene.page_notes):
            self.scene.page_notes[k + 1] = None  # L'appunto riguarda la pagina originale
        self._seam_added_frames = None
        self._set_frames_silently(n + 1)

        first_group = self._new_group_id()
        groups = {}
        copies = []
        new_uids = {}  # Video copiati: i loro sottotitoli seguono la copia
        # I sottotitoli dopo i video, così sanno a quale copia collegarsi
        for it in sorted(inside, key=lambda x: (isinstance(x, CaptionItem), x.zValue())):
            state = it.get_state()
            if isinstance(it, CaptionItem):
                dup = self._spawn_caption_item()
                state["video_uid"] = new_uids.get(it.video_uid, it.video_uid)
            elif isinstance(it, TextItem):
                dup = self._spawn_text_item()
            elif isinstance(it, ShapeItem):
                dup = self._spawn_shape_item(it.kind)
            else:
                dup = self._spawn_photo_item(it.image_path)
                state.update(layout_index=dup.layout_index, free=it.free or not split)
            if it.group:
                state["group"] = groups.setdefault(it.group, first_group + len(groups))
            new_uids[it.uid] = dup.uid
            state.update(uid=dup.uid, z=self._max_z() + 1.0, x=state["x"] + fw, page_locked=False)
            dup.set_state(state)
            copies.append(dup)

        if split:
            # Le copie in fondo all'ordine delle foto: la disposizione le tiene nella pagina nuova
            index = max([p.layout_index for p in self.get_canvas_photos()], default=0) + 1
            for i, p in enumerate(sorted((c for c in copies if isinstance(c, PhotoItem)), key=lambda c: c.layout_index)):
                p.layout_index = index + i
        self.scene.active_page = k + 1
        self._sync_page_panel()
        self.scene.clearSelection()
        self._update_canvas_count()
        self.statusBar().showMessage(f"Pagina {k + 1} duplicata: la copia è la pagina {k + 2}", 4000)
        self._schedule_commit()

    # ---------- Numero di pagina e «scorri» ----------
    def _sync_overlay_widgets(self):
        """Pannello Numeri di pagina allineato alla scena (all'avvio, con Annulla e all'apertura)."""
        if not hasattr(self, "chk_page_numbers"):
            return
        sc = self.scene
        widgets = (self.chk_page_numbers, self.combo_pn_format, self.combo_pn_pos, self.chk_swipe,
                   self.edit_swipe_text, self.combo_swipe_pos, self.combo_overlay_style)
        for w in widgets:
            w.blockSignals(True)
        self.chk_page_numbers.setChecked(sc.page_numbers)
        self.chk_swipe.setChecked(sc.swipe_hint)
        if self.edit_swipe_text.text() != sc.swipe_text:
            self.edit_swipe_text.setText(sc.swipe_text)
        for combo, value in ((self.combo_pn_format, sc.page_number_format), (self.combo_pn_pos, sc.page_number_pos),
                             (self.combo_swipe_pos, sc.swipe_pos), (self.combo_overlay_style, sc.overlay_style)):
            combo.setCurrentIndex(max(0, combo.findData(value)))
        for w in widgets:
            w.blockSignals(False)
        for w in (self.chk_page_numbers, self.chk_swipe):
            w.update()
        self._update_overlay_enabled()

    def _update_overlay_enabled(self):
        self.combo_pn_format.setEnabled(self.scene.page_numbers)
        self.combo_pn_pos.setEnabled(self.scene.page_numbers)
        self.edit_swipe_text.setEnabled(self.scene.swipe_hint)
        self.combo_swipe_pos.setEnabled(self.scene.swipe_hint)
        on = self.scene.page_numbers or self.scene.swipe_hint
        self.combo_overlay_style.setEnabled(on)
        self.lbl_overlay_state.setText("attivi" if on else "")

    def _on_overlay_changed(self, *_):
        sc = self.scene
        sc.page_numbers = self.chk_page_numbers.isChecked()
        sc.page_number_format = self.combo_pn_format.currentData()
        sc.page_number_pos = self.combo_pn_pos.currentData()
        sc.swipe_hint = self.chk_swipe.isChecked()
        sc.swipe_text = self.edit_swipe_text.text()
        sc.swipe_pos = self.combo_swipe_pos.currentData()
        sc.overlay_style = self.combo_overlay_style.currentData()
        self._update_overlay_enabled()
        if sc.page_numbers and sc.num_frames < 2:
            self.statusBar().showMessage("Il numero compare quando il carosello ha almeno 2 pagine", 4000)
        sc.update()
        self._schedule_commit()

    def _delete_page(self, k: int):
        n = self.scene.num_frames
        if n <= 1:
            self.statusBar().showMessage("C'è una sola pagina: non si può eliminare", 4000)
            return
        if self.scene.page_locked(k):
            self.statusBar().showMessage(f"La pagina {k + 1} è bloccata: sbloccala prima", 5000)
            return
        # Niente conferma: si riprende con Annulla (lo dice la barra di stato)
        inside = [it for it in self._all_elements() if self._page_of(it) == k]
        fw = self.scene.frame_w
        for it in inside:
            self.scene.removeItem(it)
        for it in self._all_elements():
            if self._page_of(it) > k:
                it.moveBy(-fw, 0)
        # La pagina prima resta unita a quella dopo solo se k stava in mezzo a un gruppo «a cavallo»
        seams = self.scene.page_seams
        if 0 < k <= len(seams):
            seams[k - 1] = True if self.scene.joined(k - 1) and self.scene.joined(k) else None
        for values in self._page_lists():
            if k < len(values):
                del values[k]
        self._trim_page_lists()
        self._seam_added_frames = None
        self._set_frames_silently(n - 1)
        self.scene.active_page = min(k, self.scene.num_frames - 1)
        self._sync_page_panel()
        self._update_canvas_count()
        self.statusBar().showMessage(kb(f"Pagina {k + 1} eliminata · Ctrl+Z per riaverla"), 6000)
        self._schedule_commit()

    def _move_page(self, k: int, direction: int):
        """Sposta la pagina k di un posto; una pagina «a cavallo» si sposta con tutto il suo gruppo."""
        groups = self.scene.seam_groups()
        g = next((i for i, (a, b) in enumerate(groups) if a <= k <= b), None)
        h = None if g is None else g + direction
        if h is None or not (0 <= h < len(groups)):
            self.statusBar().showMessage("La pagina è già al bordo del carosello", 3000)
            return
        groups[g], groups[h] = groups[h], groups[g]
        order = [p for a, b in groups for p in range(a, b + 1)]
        if not self._reorder_pages(order):
            return
        a, b = groups[h]
        j = order.index(a)
        if a == b:
            self.statusBar().showMessage(f"Pagina {k + 1} spostata in posizione {j + 1}", 3000)
        else:
            self.statusBar().showMessage(f"Pagine «a cavallo» {a + 1}–{b + 1} spostate nelle posizioni "
                                         f"{j + 1}–{j + b - a + 1}", 4000)

    def _reorder_pages(self, order: List[int]):
        """
        Nuovo ordine delle pagine: order[nuova posizione] = vecchia posizione. Ogni pagina si porta
        dietro foto, testi, disposizione e numero di foto.
        """
        n = self.scene.num_frames
        if sorted(order) != list(range(n)) or order == list(range(n)):
            return False
        new_pos = {old: new for new, old in enumerate(order)}
        for k in range(n - 1):
            if self.scene.page_locked(k) and self.scene.joined(k) and new_pos[k + 1] != new_pos[k] + 1:
                # Separarle cambierebbe le foto che attraversano la giunzione
                self.statusBar().showMessage(f"Le pagine {k + 1} e {k + 2} sono «a cavallo» e bloccate: "
                                             "devono restare vicine", 6000)
                return False
        joined = [self.scene.joined(k) for k in range(n)]
        fw = self.scene.frame_w
        pages = [(it, self._page_of(it)) for it in self._all_elements()]
        for it, page in pages:
            if 0 <= page < n:  # Gli elementi fuori dalla tela restano dove sono
                it.moveBy((new_pos[page] - page) * fw, 0)
        for values in self._page_lists():
            padded = values + [None] * (n - len(values))
            values[:] = [padded[old] for old in order]
        # Due pagine restano «a cavallo» solo se restano vicine e nello stesso ordine
        self.scene.page_seams[:] = [True if joined[order[j]] and order[j + 1] == order[j] + 1 else None
                                    for j in range(n - 1)]
        self._trim_page_lists()
        # L'ordine delle foto segue le pagine: un nuovo ridisegno non le rimette dov'erano
        photos = sorted(self.get_canvas_photos(), key=lambda p: (self._page_of(p), p.layout_index, p.uid))
        for i, p in enumerate(photos):
            p.layout_index = i
        self.scene.active_page = new_pos.get(self.scene.active_page, self.scene.active_page)
        self._sync_page_panel()
        self.scene.update()
        self._schedule_commit()
        return True

    def reorder_pages_dialog(self):
        """Pagine → Riordina le pagine: miniature da trascinare nell'ordine voluto."""
        if self.scene.num_frames < 2:
            self.statusBar().showMessage("C'è una sola pagina: non c'è niente da riordinare", 4000)
            return
        self._flush_pending_commit()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            thumbs = self._render_page_previews(max_side=260)
        finally:
            QApplication.restoreOverrideCursor()
        dialog = PageOrderDialog(thumbs, [self.scene.page_label(i) for i in range(self.scene.num_frames)], self)
        if dialog.exec():
            order = dialog.order()
            if order != list(range(self.scene.num_frames)) and self._reorder_pages(order):
                self.statusBar().showMessage("Pagine riordinate", 3000)

    # ---------- Impostazioni pagina per pagina (numero di foto, disposizione) ----------
    def _page_lists(self) -> list:
        """Elenchi con un valore per pagina (None = come le altre), da tenere allineati alle pagine."""
        return [self.scene.page_layouts, self.scene.page_seams, self.scene.page_locks, self.scene.page_bgs,
                self.scene.page_notes]

    def _trim_page_lists(self):
        for values in self._page_lists():
            while values and values[-1] is None:
                values.pop()

    # ---------- Lucchetto ----------
    def _set_page_lock(self, k: int, on: bool):
        """
        Blocca (o sblocca) la pagina k così com'è: foto, disposizione, modifiche, testi e forme.
        Una pagina «a cavallo» si blocca e si sblocca con tutto il suo gruppo.
        """
        if not (0 <= k < self.scene.num_frames):
            return
        a, b = next(g for g in self.scene.seam_groups() if g[0] <= k <= g[1])
        locks = self.scene.page_locks
        locks.extend([None] * (b + 1 - len(locks)))
        inside = [it for it in self._all_elements() if a <= self._page_of(it) <= b]
        for f in range(a, b + 1):
            locks[f] = True if on else None
        for it in inside:
            it.set_page_locked(on)
        if not on:
            # Le foto tornano nella disposizione là dove sono, nell'ordine delle pagine
            photos = sorted(self._layout_photos(), key=lambda p: (self._page_of(p), p.layout_index, p.uid))
            for i, p in enumerate(photos):
                p.layout_index = i
        self._trim_page_lists()
        self._sync_page_panel()
        self.scene.update()
        pages = f"Pagina {a + 1}" if a == b else f"Pagine {a + 1}–{b + 1}"
        if on:
            self.statusBar().showMessage(f"{pages} bloccat{'a' if a == b else 'e'}: niente le cambia finché "
                                         "non le sblocchi", 5000)
        else:
            self.statusBar().showMessage(f"{pages} sbloccat{'a' if a == b else 'e'}", 4000)
        self._schedule_commit()

    def _toggle_page_lock(self, k: int):
        self._set_page_lock(k, not self.scene.page_locked(k))

    def _any_page_locked(self) -> bool:
        return any(self.scene.page_locked(k) for k in range(self.scene.num_frames))

    def _set_page_joined(self, k: int, on: bool):
        """Unisce (o separa) «a cavallo» la pagina k e la successiva, e ridispone."""
        if not (0 <= k < self.scene.num_frames - 1):
            return
        if self.scene.page_locked(k) or self.scene.page_locked(k + 1):
            j = k if self.scene.page_locked(k) else k + 1
            self.statusBar().showMessage(f"La pagina {j + 1} è bloccata: sbloccala prima", 5000)
            return
        seams = self.scene.page_seams
        seams.extend([None] * (k + 1 - len(seams)))
        seams[k] = True if on else None
        self._trim_page_lists()
        if self._canvas_mode():
            name = self.scene.layout_names.get(self.current_layout_mode, "")
            self.statusBar().showMessage(f"Con «{name}» su tutta la tela le pagine «a cavallo» valgono quando "
                                         "torni alle pagine separate", 6000)
        else:
            self._relayout_pages([k, k + 1])
        self._sync_page_panel()
        self.scene.update()
        self._schedule_commit()
        if not self._canvas_mode():
            if on:
                a, b = next(g for g in self.scene.seam_groups() if g[0] <= k <= g[1])
                self.statusBar().showMessage(f"Pagine {a + 1}–{b + 1} unite «a cavallo»: le foto attraversano "
                                             "le loro giunzioni", 5000)
            else:
                self.statusBar().showMessage(f"Pagine {k + 1} e {k + 2} separate", 4000)

    def _toggle_page_joined(self, k: int):
        if k >= self.scene.num_frames - 1:
            self.statusBar().showMessage("È l'ultima pagina: non c'è una pagina dopo da unire", 4000)
            return
        self._set_page_joined(k, not self.scene.joined(k))

    def _set_page_layout(self, k: int, mode: Optional[str], style: Optional[str] = None):
        """Disposizione della pagina k (None = torna alle impostazioni comuni) e ridispone solo lei."""
        if self.scene.page_locked(k):
            self.statusBar().showMessage(f"La pagina {k + 1} è bloccata: sbloccala prima", 5000)
            return
        if self._canvas_mode():
            self._leave_canvas_mode()  # Si torna alle pagine separate
            self.apply_auto_layout()
        if mode is None:
            a, b = self._page_group(k)
            for f in range(a, min(b + 1, len(self.scene.page_layouts))):
                self.scene.page_layouts[f] = None
            self._trim_page_lists()
            self._relayout_pages([k])
            self._sync_page_panel()
            return
        if mode == "cover":
            self._make_room_for_cover(k)
        self._set_page_settings(k, mode=mode, style=style, seed=random.randrange(1 << 30))

    def _fill_page_layout_menu(self, menu: QMenu, k: int):
        """Voci "Come le altre / Griglia / Mosaico (con gli stili) / …" per la pagina k."""
        current = self.scene.page_layouts[k] if k < len(self.scene.page_layouts) else None
        names = dict((m, t) for m, t, _ in self.LAYOUTS)
        if self.scene.joined(k - 1) or self.scene.joined(k):
            note = menu.addAction("(Pagina «a cavallo»: vale quando la separi)")
            note.setEnabled(False)
        same = menu.addAction(f"Quella comune a tutte ({names.get(self._default_page_mode(), '')})")
        same.setCheckable(True)
        same.setChecked(not current)
        same.triggered.connect(lambda: self._set_page_layout(k, None))
        menu.addSeparator()
        for mode, text, tip in self.LAYOUTS:
            if mode in self.CROSS_PAGE_MODES:
                continue  # Attraversa le pagine: vale solo per tutta la tela
            icon = make_icon(mode, THEME["text"], 16)
            if mode == "tree":
                sub = menu.addMenu(icon, text)
                for style, style_text, style_tip in self.TREE_STYLES:
                    act = sub.addAction(make_icon("tree_" + style, THEME["text"], 16), style_text)
                    act.setToolTip(style_tip)
                    act.setCheckable(True)
                    act.setChecked(bool(current) and current["mode"] == "tree"
                                   and (current.get("style") or "balanced") == style)
                    act.triggered.connect(lambda _c=False, s=style: self._set_page_layout(k, "tree", s))
                sub.setToolTipsVisible(True)
                continue
            if mode == "mosaic":
                sub = menu.addMenu(icon, text)
                for style, style_text, style_tip in self.MOSAIC_STYLES:
                    act = sub.addAction(make_icon("mosaic_" + style, THEME["text"], 16), style_text)
                    act.setToolTip(style_tip)
                    act.setCheckable(True)
                    act.setChecked(bool(current) and current["mode"] == "mosaic"
                                   and (current.get("style") or "auto") == style)
                    act.triggered.connect(lambda _c=False, s=style: self._set_page_layout(k, "mosaic", s))
                sub.setToolTipsVisible(True)
                continue
            if mode == "film":
                sub = menu.addMenu(icon, text)
                for style, style_text, style_tip in self.FILM_STYLES:
                    act = sub.addAction(make_icon("film_v" if style == "vertical" else "film", THEME["text"], 16),
                                        style_text)
                    act.setToolTip(style_tip)
                    act.setCheckable(True)
                    act.setChecked(bool(current) and current["mode"] == "film"
                                   and (current.get("style") or "auto") == style)
                    act.triggered.connect(lambda _c=False, s=style: self._set_page_layout(k, "film", s))
                sub.setToolTipsVisible(True)
                continue
            act = menu.addAction(icon, text)
            act.setToolTip(tip)
            act.setCheckable(True)
            act.setChecked(bool(current) and current["mode"] == mode)
            act.triggered.connect(lambda _c=False, m=mode: self._set_page_layout(k, m))
        menu.setToolTipsVisible(True)

    def _rebuild_current_page_layout_menu(self):
        self.menu_page_layout.clear()
        self._fill_page_layout_menu(self.menu_page_layout, self._current_page())

    # ---------- Anteprima carosello ----------
    def _render_page_previews(self, max_side: int = 1200) -> List[QPixmap]:
        fw, fh = self.scene.frame_w, self.scene.frame_h
        scale = max_side / max(fw, fh)
        w, h = max(1, int(fw * scale)), max(1, int(fh * scale))
        pages = []
        self.scene.clean_render = True
        try:
            for i in range(self.scene.num_frames):
                img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
                img.fill(self.scene.bg_color)
                painter = QPainter(img)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                self.scene.render(painter, QRectF(0, 0, w, h), QRectF(i * fw, 0, fw, fh))
                painter.end()
                pages.append(QPixmap.fromImage(img))
        finally:
            self.scene.clean_render = False
            self.scene.update()
        return pages

    def _render_preview_region(self, k: int, part: QRectF, out_w: int, out_h: int) -> QPixmap:
        """
        Parte `part` (0..1) della pagina k a out_w × out_h pixel, come la disegnerebbe Esporta:
        foto ricampionate dagli originali, non dalle anteprime.
        """
        fw, fh = self.scene.frame_w, self.scene.frame_h
        source = QRectF((k + part.x()) * fw, part.y() * fh, part.width() * fw, part.height() * fh)
        self.scene.is_exporting = True
        try:
            img = self._render_region(source, max(1, out_w), max(1, out_h))
        finally:
            self.scene.is_exporting = False
            self.scene.update()
        return QPixmap.fromImage(img) if img is not None else QPixmap()

    PREVIEW_ZOOM_SCALE = 2.0         # Pagine dell'anteprima al doppio della tela: lo zoom è già pronto
    PREVIEW_MAX_SIDE = 4096          # Lato lungo massimo di una pagina
    PREVIEW_PIXEL_BUDGET = 120e6     # Pixel in tutto (circa 480 MB): con molte pagine si scende un po'

    def _carousel_preview_size(self, n: int) -> Tuple[int, int]:
        """
        Misura in pixel delle pagine dell'anteprima: il doppio della tela, ma senza superare il lato
        massimo né la memoria totale, e mai meno di quanto serve a riempire la finestra nitida.
        """
        fw, fh = self.scene.frame_w, self.scene.frame_h
        view_w, view_h = CarouselPreview.viewer_size(self.screen().availableGeometry(), fw / fh)
        # Un filo più grande dello spazio previsto: la finestra cambia di poco e resta nitida
        fit = min(view_w / fw, view_h / fh) * self.devicePixelRatioF() * 1.1
        budget = math.sqrt(self.PREVIEW_PIXEL_BUDGET / max(1, n) / (fw * fh))
        scale = max(fit, min(self.PREVIEW_ZOOM_SCALE, self.PREVIEW_MAX_SIDE / max(fw, fh), budget))
        return max(1, round(fw * scale)), max(1, round(fh * scale))

    @staticmethod
    def _painted_rect(it) -> QRectF:
        """
        Dove l'elemento disegna in esportazione (ombra e contorni inclusi, maniglie escluse): il
        boundingRect di Qt comprende le maniglie, che da lontano sconfinano nelle pagine vicine.
        """
        if isinstance(it, TextItem):
            m = it.font_size * 0.12
            local = it.text_rect().adjusted(-m, -m, m, m)
        elif isinstance(it, ShapeItem):
            m = it.stroke_width + 1.0
            local = it.frame_rect().adjusted(-m, -m, m, m)
        else:
            m = (it._shadow_extent() * 1.4 if it.effective_shadow() > 0 else 0.0) + 1.0
            local = QRectF(-m, -m, it.cell_w + 2 * m, it.cell_h + 2 * m)
        return it.mapRectToScene(local)

    def _preview_page_elements(self, k: int) -> list:
        """Elementi visibili che toccano la pagina k (anche con l'ombra, o a cavallo di due pagine)."""
        fw, fh = self.scene.frame_w, self.scene.frame_h
        page = QRectF(k * fw, 0, fw, fh)
        return [it for it in self._all_elements() if it.isVisible() and self._painted_rect(it).intersects(page)]

    def _preview_page_key(self, k: int, common: str) -> str:
        """
        Impronta della pagina k: cambia se cambia qualcosa che si vede nella pagina (elementi che la
        toccano, impostazioni della tela, misura) o se una foto è stata modificata fuori dall'app.
        """
        parts = [common, str(k)]
        for it in self._preview_page_elements(k):
            parts.append(repr(it.get_state()))
            path = getattr(it, "image_path", None)
            if path:
                try:
                    parts.append(str(os.path.getmtime(path)))
                except OSError:
                    parts.append("mancante")
        return hashlib.sha1("\n".join(parts).encode("utf-8", "replace")).hexdigest()

    def _forget_preview_pages(self):
        """Libera le pagine dell'anteprima tenute in memoria (progetto nuovo o aperto)."""
        self._preview_pages = {}

    def show_carousel_preview(self):
        """
        Le pagine si preparano all'apertura, nitide e già grandi per lo zoom: scorrere e zoomare sono
        immediati. Restano in memoria: riaprendo si ridisegnano solo le pagine cambiate.
        """
        self._flush_pending_commit()
        self._stop_all_videos()
        fw, fh = self.scene.frame_w, self.scene.frame_h
        n = self.scene.num_frames
        out_w, out_h = self._carousel_preview_size(n)
        scale = out_w / fw
        canvas = dict(self._snapshot()["canvas"])
        canvas.pop("export_name", None)
        canvas.pop("page_notes", None)  # Non si vedono nelle pagine: non serve ridisegnarle
        blur = self.scene.bg_blur_path
        blur_mtime = os.path.getmtime(blur) if blur and os.path.isfile(blur) else None  # Sfondo sfocato modificato fuori
        common = repr((canvas, out_w, out_h, blur_mtime))
        keys = [self._preview_page_key(k, common) for k in range(n)]
        cache: Dict[str, QPixmap] = getattr(self, "_preview_pages", {})
        todo = [k for k in range(n) if keys[k] not in cache]
        pages: Dict[str, QPixmap] = {key: cache[key] for key in keys if key in cache}
        ready = True
        if todo:
            # Solo le foto delle pagine da ridisegnare, lette in parallelo e grandi quanto serve
            photos = list({id(it): it for k in todo
                           for it in self._painted_photos(QRectF(k * fw, 0, fw, fh))}.values())
            sides = self._export_sides(scale, photos)
            page_units = {k: self._page_paint_units(k) for k in todo}
            progress = self._export_progress("Anteprima carosello",
                                             SmoothProgress.READ * len(sides) + sum(page_units.values()))
            # La barra lascia passare gli eventi anche a metà di una pagina, disegnata dagli originali:
            # intanto la tela non si ridisegna
            CanvasView.hold_painting(True)
            try:
                ready = self._prefetch_originals(sides, progress)
                step = progress.done
                for i, k in enumerate(todo if ready else []):
                    progress.reach(step)
                    progress.label(f"Preparazione delle pagine…  ({i + 1} di {len(todo)})")
                    progress.show(force=True)
                    if progress.canceled():
                        ready = False
                        break
                    pages[keys[k]] = self._render_moving(
                        lambda: self._render_preview_region(k, QRectF(0, 0, 1, 1), out_w, out_h), progress,
                        page_units[k])
                    step += page_units[k]
            finally:
                CanvasView.hold_painting(False, self.scene)
                self._finish_progress(progress)
                progress.dialog.close()
        # Si tengono solo le pagine com'erano ora (anche se annullato: quelle pronte servono la prossima volta)
        self._preview_pages = pages
        try:
            if ready:
                settings = self._settings()
                video_pages = [k for k in range(n) if self._page_videos(k)]
                dlg = CarouselPreview([pages[key] for key in keys], self._render_preview_region, (fw, fh), self,
                                      video_pages=video_pages,
                                      open_video=lambda k, w, h: VideoPageRenderer(self, k, w, h, sharp_layers=False),
                                      audio_on=settings.value("preview_audio", False, type=bool))
                dlg.audioToggled.connect(lambda on: settings.setValue("preview_audio", on))
                self._freeze_views(True)  # Mentre i video girano la tela non si ridisegna
                try:
                    dlg.exec()
                finally:
                    # Figlia della finestra principale: senza questo resterebbe viva con tutte le sue pagine
                    dlg.deleteLater()
        finally:
            self._freeze_views(False)
            IMAGE_CACHE.release_full()
            self.scene.update()
