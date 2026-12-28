"""Scelta dei colori: finestra «Colore» con anteprima sulla pagina, preferiti e colori usati nel progetto."""
from collections import Counter
from typing import Callable, List

from PyQt6.QtCore import QPoint, QRect, QRectF
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QDialog, QStyle, QWidget

from scrollr.color_dialog import CHIP_COLUMNS, ColorDialog, colors_from_text, colors_to_text
from scrollr.theme import SWATCHES


class ColorsMixin:
    """Scelta dei colori: finestra «Colore» con anteprima sulla pagina, preferiti e colori usati nel progetto."""

    def _pick_color_live(self, initial: QColor, title: str, apply: Callable[[QColor], None],
                         restore: Callable[[], None], alpha: bool = False) -> bool:
        """
        Finestra dei colori con l'anteprima sulla pagina: `apply` riceve ogni colore provato, `restore` rimette
        com'era se si annulla. In Annulla/Ripeti entra solo il colore confermato. Vero se si è premuto OK.
        """
        self._flush_pending_commit()  # Le modifiche di prima restano un passaggio a parte
        accepted = self._ask_color(self, initial, title, apply, restore, alpha)
        self._schedule_commit()  # Anche se annullato: se non è cambiato niente non aggiunge passaggi
        return accepted

    def _ask_color(self, parent: QWidget, initial: QColor, title: str, apply: Callable[[QColor], None],
                   restore: Callable[[], None], alpha: bool = False) -> bool:
        """Come `_pick_color_live` ma senza toccare Annulla/Ripeti: per le finestre che ci pensano da sole."""
        dlg = ColorDialog(initial, title, parent, self._favorite_colors(), self._project_colors(), alpha)
        dlg.color_changed.connect(apply)
        dlg.favorites_changed.connect(self._save_favorite_colors)
        self._place_beside_selection(dlg, page=parent is not self)
        # OK senza aver scelto niente lascia tutto com'è (es. un riempimento «Nessuno» non diventa nero)
        accepted = dlg.exec() == QDialog.DialogCode.Accepted and dlg.touched()
        if accepted:
            apply(dlg.color())
        else:
            restore()
        dlg.deleteLater()
        return accepted

    # ---------- Preferiti (nelle impostazioni dell'app: valgono per tutti i progetti) ----------
    def _favorite_colors(self) -> List[QColor]:
        return colors_from_text(self._settings().value("favorite_colors", ""))

    def _save_favorite_colors(self, colors: List[QColor]):
        self._settings().setValue("favorite_colors", colors_to_text(colors))

    # ---------- Colori del progetto ----------
    def _project_colors(self) -> List[QColor]:
        """Colori che si vedono nel progetto, dal più usato, senza quelli rapidi (già sotto mano)."""
        snap = self._snapshot()
        used: List[str] = []
        for bg in (self.scene.page_background(k) for k in range(self.scene.num_frames)):
            if bg["mode"] != "blur":
                used.append(bg["color"])
            if bg["mode"] == "gradient":
                used.append(bg["color2"])
        for t in snap["texts"] + snap.get("captions", []):
            used.append(t["color"])
            if t["outline"] > 0:
                used.append(t["outline_color"])
            if t["box"]:
                used.append(t["box_color"])
            if t.get("tr_show"):
                used.append(t["tr_color"])
        for item in self.get_canvas_shapes():
            if not item.is_line:
                used.append(item.fill_color.name(QColor.NameFormat.HexArgb))
            if item.is_line or item.stroke_width > 0:
                used.append(item.stroke_color.name(QColor.NameFormat.HexArgb))
        used += [p["border_color"] for p in snap["items"] if p["border_width"] > 0]
        quick = {QColor(c).rgba() for c in SWATCHES}
        # A parità di usi resta l'ordine in cui si incontrano
        colors = [QColor.fromRgba(rgba) for rgba, _n in Counter(QColor(c).rgba() for c in used).most_common()]
        return [c for c in colors if c.alpha() > 0 and c.rgba() not in quick][:CHIP_COLUMNS]

    # ---------- Posizione ----------
    def _place_beside_selection(self, dlg: QDialog, page: bool = False):
        """
        Mette la finestra dove copre meno la selezione: a destra (sopra Proprietà), a sinistra o al centro.
        Con `page` (si colora lo sfondo) o senza selezione conta la pagina corrente.
        """
        rect = self._selection_scene_rect()
        if page or rect.isEmpty():
            fw, fh = self.scene.frame_w, self.scene.frame_h
            rect = QRectF(self._current_page() * fw, 0, fw, fh)
        view = self.view
        if self._grid_mode():
            k = max(0, min(self.scene.num_frames - 1, int(rect.center().x() // self.scene.frame_w)))
            if k >= len(self.page_grid.tiles):
                return
            view = self.page_grid.tiles[k]
        box = view.mapFromScene(rect).boundingRect().intersected(view.viewport().rect())  # Solo la parte in vista
        box = QRect(view.viewport().mapToGlobal(box.topLeft()), box.size())
        screen = self.screen().availableGeometry()
        win = QRect(self.mapToGlobal(self.rect().topLeft()), self.size()).intersected(screen)
        for w in dlg.findChildren(QWidget):
            w.ensurePolished()  # Prima di aprirsi non conosce ancora il foglio di stile e si crede più bassa
        size = dlg.sizeHint()
        size.setHeight(size.height() + self.style().pixelMetric(QStyle.PixelMetric.PM_TitleBarHeight) + 8)  # Con la cornice
        # Tutta dentro lo schermo, anche se è basso: il titolo in alto e i pulsanti in fondo devono restare in vista
        y = max(screen.top(), min(win.center().y() - size.height() // 2, screen.bottom() + 1 - size.height()))
        spots = [QRect(QPoint(x, y), size) for x in (win.right() - size.width() - 12, win.left() + 12,
                                                     win.center().x() - size.width() // 2)]

        def covered(spot: QRect) -> int:
            common = spot.intersected(box)
            return 0 if common.isEmpty() else common.width() * common.height()

        dlg.move(min(spots, key=covered).topLeft())  # A parità vince la prima
