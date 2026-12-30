"""Caselle di testo: creazione e proprietà."""
from typing import Optional

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor

from scrollr.canvas.caption_item import CaptionItem
from scrollr.canvas.text_item import TextItem


class TextMixin:
    """Caselle di testo: creazione e proprietà."""

    # ---------- Testo ----------
    def _wire_text(self, t: TextItem):
        t.geometry_changed.connect(self._on_item_geometry_changed)
        t.edit_finished.connect(self._schedule_commit)
        t.edit_requested.connect(self._focus_text_editor)

    def _spawn_text_item(self, uid: Optional[int] = None) -> TextItem:
        t = TextItem(uid=uid)
        self._wire_text(t)
        self.scene.addItem(t)
        return t

    def _spawn_page_text(self, page: int) -> TextItem:
        """Testo nuovo con i colori adatti allo sfondo della pagina, davanti a tutto; resta da metterlo al suo posto."""
        t = self._spawn_text_item()
        sc = self.scene
        dark_bg = sc.page_is_dark(page)
        t.color = QColor("#FFFFFF") if dark_bg else QColor("#1A1A1A")
        t.shadow = dark_bg
        # Etichetta in contrasto col testo: scura dietro il testo bianco, chiara dietro quello scuro
        t.box_color = QColor(0, 0, 0, 150) if dark_bg else QColor(255, 255, 255, 215)
        t.outline_color = QColor("#000000") if dark_bg else QColor("#FFFFFF")
        t.font_size = round(sc.frame_w * 0.07)
        t.relayout(keep_center=False)
        t.setZValue(self._max_z() + 1.0)
        return t

    def add_text(self, at: Optional[QPointF] = None):
        if not isinstance(at, QPointF):
            at = None  # Da pulsante o menu Qt passa lo stato "checked" (False), non una posizione
        t = self._spawn_page_text(self._current_page())
        if at is None:
            page = self._page_rect_at(self._visible_center_scene().x())
            at = page.center()
        t.setPos(at - t.text_rect().center())
        self.scene.clearSelection()
        t.setSelected(True)
        self._schedule_commit()
        self._focus_text_editor(t)

    def _focus_text_editor(self, t: TextItem):
        if not t.isSelected():
            self.scene.clearSelection()
            t.setSelected(True)
        self.text_tabs.setCurrentIndex(0)
        self.edit_text.setFocus()
        self.edit_text.selectAll()

    def _on_text_content_changed(self):
        if self._updating_inspector:
            return
        txt = self.edit_text.toPlainText()
        for t in self._selected_texts():
            if not isinstance(t, CaptionItem):  # I sottotitoli hanno le frasi, non un testo libero
                t.set_text(txt)
        self._schedule_commit()

    def _on_text_prop(self, prop: str, value):
        if self._updating_inspector:
            return
        for t in self._selected_texts():
            if prop == "font":
                t.font_family = value
            elif prop == "size":
                t.font_size = float(value)
            elif prop == "bold":
                t.bold = bool(value)
            elif prop == "italic":
                t.italic = bool(value)
            elif prop == "align":
                t.align = value
            elif prop == "shadow":
                t.shadow = bool(value)
            elif prop == "box":
                t.box = bool(value)
            elif prop == "opacity":
                t.set_text_opacity(value)
            elif prop == "outline":
                t.outline = float(value)
            elif prop == "line_height":
                t.line_height = int(value)
            elif prop == "letter_spacing":
                t.letter_spacing = int(value)
            t.relayout()
        if prop == "box":
            self.btn_box_color.setEnabled(bool(value))
        self._schedule_commit()

    def _pick_text_color(self, which: str):
        texts = self._selected_texts()
        if not texts:
            return
        initial = {"color": texts[0].color, "box": texts[0].box_color, "outline": texts[0].outline_color}[which]
        title = {"color": "Colore del testo", "box": "Colore dell'etichetta", "outline": "Colore del contorno"}[which]
        before = [(t, t.color, t.outline, t.outline_color, t.box, t.box_color, t.pos()) for t in texts]

        def apply(col: QColor):
            for t in texts:
                if which == "color":
                    t.color = QColor(col)
                elif which == "outline":
                    t.outline_color = QColor(col)
                    if t.outline <= 0:
                        t.outline = max(2.0, round(t.font_size * 0.05))  # Scelto il colore: il contorno si vede subito
                else:
                    t.box_color = QColor(col)
                    t.box = True
                t.relayout()

        def restore():
            for t, color, outline, outline_color, box, box_color, pos in before:
                t.color, t.outline, t.outline_color = color, outline, outline_color
                t.box, t.box_color = box, box_color
                t.relayout()
                t.setPos(pos)

        if self._pick_color_live(initial, title, apply, restore, alpha=which == "box"):
            self._sync_inspector_from_item(None)
