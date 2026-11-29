"""Algoritmi di disposizione automatica, mescola e scambia."""
import math
import random
from functools import lru_cache
from typing import List, Optional, Tuple

from PyQt6.QtCore import QRectF, QPointF
from PyQt6.QtWidgets import QMessageBox

from scrollr.canvas.photo_item import FILM_BAND, FILM_SIDE, POLAROID_RATIO, PhotoItem
from scrollr.keys import kb


@lru_cache(maxsize=64)
def _best_tree(aspects: Tuple[float, ...], target: float):
    """
    Albero di divisioni per le foto (in ordine) con proporzioni `aspects` (larghezza/altezza), per
    un'area di proporzioni `target`. Foglia = indice della foto; nodo = (verso, sinistra, destra,
    proporzioni sinistra, proporzioni destra), verso "h" = affiancate, "v" = una sopra l'altra.
    Per ogni tratto di foto tiene, per ogni gruppo di proporzioni, l'albero coi riquadri più simili
    (misure in proporzione al numero di foto); alla fine sceglie il più vicino alla forma dell'area.
    """
    n = len(aspects)
    step = 3.0 if n <= 16 else (2.0 if n <= 24 else 1.5)  # Finezza dei gruppi di proporzioni
    cand = {(i, i + 1): [(0.0, a, i)] for i, a in enumerate(aspects)}
    for length in range(2, n + 1):
        for i in range(n - length + 1):
            j = i + length
            best = {}
            for k in range(i + 1, j):
                want = math.log((k - i) / (j - k))
                for cl, al, tl in cand[(i, k)]:
                    for cr, ar, tr in cand[(k, j)]:
                        for side in ("h", "v"):
                            if side == "h":
                                a, share = al + ar, math.log(al / ar)
                            else:
                                a, share = al * ar / (al + ar), math.log(ar / al)
                            if not 0.125 < a < 8.0:
                                continue
                            cost = cl + cr + abs(share - want)
                            key = round(math.log(a) * step)
                            if key not in best or cost < best[key][0]:
                                best[key] = (cost, a, (side, tl, tr, al, ar))
            cand[(i, j)] = list(best.values())
    if not cand[(0, n)]:
        return None
    root = min(cand[(0, n)], key=lambda c: 2.0 * abs(math.log(c[1] / target)) + 0.35 * c[0])
    return root[2]


class LayoutMixin:
    """Algoritmi di disposizione automatica, mescola e scambia."""

    SEAM_KEEP = 0.15  # «A cavallo»: parte minima di pagina che una foto occupa da ogni lato della giunzione
    CROSS_PAGE_MODES = ("scrl_seam", "stair")  # Disposizioni che usano sempre la tela continua
    GOLDEN = 0.618  # Albero aureo: parte dello spazio rimasto presa da ogni foto
    TREE_MAX = 20  # Albero: foto massime in una ricerca (oltre, l'area si divide prima a metà)

    # ================= ALGORITMI DI LAYOUT E RIORGANIZZAZIONE =================
    def _on_layout_button(self, mode: str):
        # Nuovo seed solo quando si sceglie esplicitamente un layout: gli slider non rigenerano il random
        self._layout_seed = random.randrange(1 << 30)
        self.current_layout_mode = mode
        self.apply_auto_layout(mode)
        self._sync_layout_tiles()
        self._schedule_commit()

    def _sync_layout_tiles(self):
        tile = self.layout_tiles.get(self.current_layout_mode)
        if tile is not None:
            tile.setChecked(True)
        self.mosaic_style_box.setVisible(self.current_layout_mode == "mosaic")
        self.film_style_box.setVisible(self.current_layout_mode == "film")
        self.tree_style_box.setVisible(self.current_layout_mode == "tree")
        self.polaroid_box.setVisible(self.current_layout_mode == "scatter")
        if self.chk_cover.isChecked() != self.cover_page:
            self.chk_cover.blockSignals(True)
            self.chk_cover.setChecked(self.cover_page)
            self.chk_cover.blockSignals(False)
            self.chk_cover.update()
        for combo, value in ((self.combo_mosaic, self.mosaic_style), (self.combo_film, self.film_style),
                             (self.combo_tree, self.tree_style)):
            idx = combo.findData(value)
            if idx >= 0 and idx != combo.currentIndex():
                combo.blockSignals(True)
                combo.setCurrentIndex(idx)
                combo.blockSignals(False)
        for slider, value in ((self.slider_polaroid_shadow, self.scene.polaroid_shadow),
                              (self.slider_polaroid_depth, self.scene.polaroid_depth)):
            if slider.value() != value:
                slider.blockSignals(True)
                slider.setValue(value)
                slider.blockSignals(False)

    def _on_mosaic_style_changed(self, index: int):
        self.mosaic_style = self.combo_mosaic.itemData(index) or "auto"
        if self.current_layout_mode == "mosaic":
            self._relayout_keep()

    def _on_film_style_changed(self, index: int):
        self.film_style = self.combo_film.itemData(index) or "auto"
        if self.current_layout_mode == "film":
            self._relayout_keep()

    def _on_tree_style_changed(self, index: int):
        self.tree_style = self.combo_tree.itemData(index) or "balanced"
        if self.current_layout_mode == "tree":
            self._relayout_keep()

    def _on_cover_toggled(self, on: bool):
        """Copertina: la prima pagina tiene la prima foto da sola, a tutta pagina (servono almeno 2 pagine)."""
        self.cover_page = bool(on)
        if self._restoring:
            return
        if on and self.scene.num_frames < 2 and self.project_type != "reel":
            self._set_frames_silently(2)
            self.statusBar().showMessage("La copertina ha bisogno di almeno 2 pagine: ne ho aggiunta una", 6000)
        elif on and self.scene.page_locked(0):
            self.statusBar().showMessage("La pagina 1 è bloccata: la copertina vale quando la sblocchi", 6000)
        elif on and self.scene.joined(0):
            self.statusBar().showMessage("La pagina 1 è «a cavallo» con la 2: la copertina vale quando le separi",
                                         6000)
        if self.get_canvas_photos():
            self.apply_auto_layout(self.current_layout_mode)
        self._schedule_commit()

    def _cover_active(self) -> bool:
        """La copertina vale con almeno 2 pagine, se la pagina 1 non è bloccata né «a cavallo»."""
        return (self.cover_page and self.project_type != "reel" and self.scene.num_frames >= 2
                and not self.scene.page_locked(0) and not self.scene.joined(0))

    def _page_reserved(self, k: int) -> bool:
        """Pagina che la disposizione non riempie: bloccata, o la copertina (che ha la sua foto)."""
        return self.scene.page_locked(k) or (k == 0 and self._cover_active())

    def _place_cover(self, p: PhotoItem):
        """La foto di copertina: tutta la pagina 1, senza margini."""
        self._place(p, 0.0, 0.0, float(self.scene.frame_w), float(self.scene.frame_h))

    def _on_polaroid_look_changed(self, *_):
        """Ombra e rilievo delle Polaroid: cambia solo il disegno, le foto restano dove sono."""
        self.scene.polaroid_shadow = self.slider_polaroid_shadow.value()
        self.scene.polaroid_depth = self.slider_polaroid_depth.value()
        for p in self.get_canvas_photos():
            if p.frame == "polaroid":
                p.prepareGeometryChange()  # L'ombra cambia l'ingombro della foto
                p.update()
        self._schedule_commit()

    def _relayout_keep(self, *_):
        if self._restoring:
            return
        if self.get_canvas_photos():
            self.apply_auto_layout(self.current_layout_mode)
            self._schedule_commit()

    def _layout_photos(self) -> List[PhotoItem]:
        """Foto ordinate dalla disposizione automatica: tutte tranne quelle libere e quelle delle pagine bloccate."""
        return [p for p in self.get_canvas_photos() if not p.free and not p.page_locked]

    def apply_auto_layout(self, mode: str):
        photos = self._layout_photos()
        if not photos:
            return
        self.current_layout_mode = mode
        rng = random.Random(self._layout_seed)
        gap = float(self.slider_gap.value())
        margin = float(self.slider_margin.value())

        # Il bordo bianco "Polaroid" aggiunto in automatico (progetti vecchi) e le cornici Polaroid e
        # Pellicola si tolgono: le rimettono quelle disposizioni dove servono
        for p in photos:
            if p.auto_border:
                p.border_width = 0.0
                p.auto_border = False
                p.update()
            if p.frame:
                p.frame = ""
                p.update()

        if mode == "scrl_seam":
            need = 3 if self.cover_page else 2  # Con la copertina, la pagina 1 non conta
            if self.scene.num_frames < need and self.project_type != "reel":
                # "A cavallo" richiede almeno 2 pagine: le aggiunge e ricorda quante ce n'erano prima
                # (non in un reel, che ha una pagina sola)
                frames = max(2, math.ceil(len(photos) / 4)) + need - 2
                self._seam_added_frames = (self.scene.num_frames, frames)
                self._set_frames_silently(frames)
                self.statusBar().showMessage(
                    f"«A cavallo» ha bisogno di più pagine: ne ho impostate {frames}. "
                    "Scegliendo un'altra disposizione torni al formato di prima.", 8000)
        elif self._seam_added_frames is not None:
            # Si lascia "A cavallo": ripristina il numero di pagine originale, se non è stato cambiato a mano
            # (e se non toglie pagine bloccate)
            before, added = self._seam_added_frames
            self._seam_added_frames = None
            if self.scene.num_frames == added and not any(self.scene.page_locked(k) for k in range(before, added)):
                self._set_frames_silently(before)
                self.statusBar().showMessage(f"Formato ripristinato: {before} pagina" if before == 1
                                             else f"Formato ripristinato: {before} pagine", 5000)
        fw = self.scene.frame_w
        if mode in self.CROSS_PAGE_MODES:
            # Tutta la tela continua («A cavallo» o «Scala»), saltando le pagine bloccate e la copertina
            if self._cover_active():
                self._place_cover(photos[0])
                photos = photos[1:]
            for (a, b), chunk in self._free_stretches(photos):
                area = self._safe_rect(self._pages_rect(a, b).adjusted(margin, margin, -margin, -margin))
                seams = [k * fw for k in range(a + 1, b + 1)]
                if mode == "stair":
                    self._layout_stair(chunk, area, seams)
                else:
                    self._layout_seam(chunk, area, gap, seams)
        else:
            per_page = self.spin_per_page.value()
            if self.chk_per_frame.isChecked() and per_page > 0:
                # Numero fisso di foto per pagina: le pagine si adeguano (tenendo quelle con testi e forme)
                needed = len(self._page_photo_counts(len(photos)))
                # Restano anche le pagine con testi, forme o foto libere
                text_pages = [self._page_of(t) + 1 for t in self.get_canvas_texts() + self.get_canvas_shapes()]
                text_pages += [self._page_of(p) + 1 for p in self.get_canvas_photos() if p.free or p.page_locked]
                text_pages += [k + 1 for k in range(self.scene.num_frames) if self.scene.page_locked(k)]
                frames = max([1, needed] + [p for p in text_pages if p <= self.spin_frames.maximum()])
                if frames != self.scene.num_frames:
                    self._set_frames_silently(frames)
            if self.chk_per_frame.isChecked():
                counts = self._page_photo_counts(len(photos))
                if len(counts) > self.scene.num_frames:
                    # Tutte le pagine bloccate o piene: le foto in più vanno in una pagina nuova
                    self._set_frames_silently(len(counts))
                    self.statusBar().showMessage("Le altre pagine sono bloccate: ho aggiunto una pagina per le foto "
                                                 "nuove", 6000)
                chunks, start = [], 0
                for count in counts:
                    chunks.append(photos[start:start + count])
                    start += count
                cover = self._cover_active()
                for first, last in self.scene.seam_groups():
                    chunk = [p for f in range(first, min(last + 1, len(chunks))) for p in chunks[f]]
                    if not chunk:
                        continue
                    if cover and first == 0:
                        for p in chunk:  # Una foto sola (la pagina 1 ne riceve una)
                            self._place_cover(p)
                        continue
                    frame_rect = QRectF(first * fw, 0, (last - first + 1) * fw, self.scene.frame_h)
                    area = self._safe_rect(frame_rect.adjusted(margin, margin, -margin, -margin))
                    if last > first:
                        # Pagine unite «a cavallo»: righe continue che attraversano solo le loro giunzioni
                        self._layout_seam(chunk, area, gap, [k * fw for k in range(first + 1, last + 1)])
                        continue
                    # Una pagina può avere la sua disposizione (clic destro → Disposizione di questa pagina)
                    own = self.scene.page_layouts[first] if first < len(self.scene.page_layouts) else None
                    if own:
                        self._layout_in_rect(own["mode"], chunk, area, gap, rng, own.get("style"))
                    else:
                        self._layout_in_rect(mode, chunk, area, gap, rng)
            else:
                # Tela continua, saltando le pagine bloccate e la copertina
                if self._cover_active():
                    self._place_cover(photos[0])
                    photos = photos[1:]
                for (a, b), chunk in self._free_stretches(photos):
                    area = self._safe_rect(self._pages_rect(a, b).adjusted(margin, margin, -margin, -margin))
                    self._layout_in_rect(mode, chunk, area, gap, rng)

        self.scene.update()
        self._sync_inspector_from_item(self._get_primary_selected())

    def _pages_rect(self, first: int, last: int) -> QRectF:
        fw = self.scene.frame_w
        return QRectF(first * fw, 0, (last - first + 1) * fw, self.scene.frame_h)

    def _free_stretches(self, photos: List[PhotoItem]) -> List[Tuple[Tuple[int, int], List[PhotoItem]]]:
        """
        Tela continua con pagine bloccate: tratti di pagine libere consecutive, (prima, ultima), ognuno
        con la sua parte di foto in proporzione alle pagine. Senza pagine bloccate è tutta la tela.
        """
        n = self.scene.num_frames
        runs, start = [], None
        for k in range(n + 1):
            free = k < n and not self._page_reserved(k)
            if free and start is None:
                start = k
            elif not free and start is not None:
                runs.append((start, k - 1))
                start = None
        if not runs:
            self._set_frames_silently(n + 1)
            self.statusBar().showMessage("Le altre pagine sono bloccate: ho aggiunto una pagina per le foto", 6000)
            runs = [(n, n)]
        total = sum(b - a + 1 for a, b in runs)
        out, first, pages = [], 0, 0
        for a, b in runs:
            pages += b - a + 1
            end = round(len(photos) * pages / total)
            if end > first:
                out.append(((a, b), photos[first:end]))
            first = end
        return out

    def _page_photo_counts(self, n: int) -> List[int]:
        """
        Quante foto vanno in ogni pagina, nell'ordine delle pagine. Le pagine con un numero fissato
        (clic destro → Foto in questa pagina) lo rispettano; le altre prendono "Foto per pagina"
        oppure, su Auto, si dividono in parti uguali le foto rimaste. La copertina ne ha una.
        """
        fixed = self.scene.page_counts
        per_page = self.spin_per_page.value()
        cover = self._cover_active()

        def fixed_at(i: int) -> Optional[int]:
            if self.scene.page_locked(i):
                return 0  # Pagina bloccata: le sue foto restano com'erano, non ne riceve altre
            if i == 0 and cover:
                return 1
            return fixed[i] if i < len(fixed) else None

        def put_extra(counts: List[int], extra: int):
            # Le foto in più vanno nell'ultima pagina non bloccata, altrimenti in una pagina nuova
            free = [i for i in range(len(counts)) if not self._page_reserved(i)]
            if free:
                counts[free[-1]] += extra
            else:
                counts.append(extra)

        if per_page > 0:
            counts, left = [], n
            while left > 0 and len(counts) < self.spin_frames.maximum():
                f = fixed_at(len(counts))
                c = min(per_page if f is None else f, left)
                counts.append(c)
                left -= c
            if left and counts:
                put_extra(counts, left)  # Raggiunto il massimo di pagine
            return counts

        frames = self.scene.num_frames
        counts: List[Optional[int]] = [None] * frames
        left = n
        for i in range(frames):
            f = fixed_at(i)
            if f is not None:
                counts[i] = min(f, left)
                left -= counts[i]
        free = [i for i in range(frames) if counts[i] is None]
        if free:
            # Le prime pagine libere prendono l'eccedenza
            base, extra = divmod(left, len(free))
            for j, i in enumerate(free):
                counts[i] = base + (1 if j < extra else 0)
        elif left:
            put_extra(counts, left)  # Tutte le pagine sono fissate
        return counts

    def _on_per_page_changed(self, *_):
        if self._restoring:
            return
        if self.spin_per_page.value() == 0:
            self.statusBar().showMessage("Foto per pagina su Auto: le foto si dividono tra le pagine impostate", 4000)
        self._relayout_keep()
        self._schedule_commit()

    def _set_frames_silently(self, frames: int):
        """Cambia il numero di pagine senza far scattare un secondo relayout (mai oltre il massimo: un reel ne ha una)."""
        frames = max(1, min(frames, self.spin_frames.maximum()))
        self.spin_frames.blockSignals(True)
        self.spin_frames.setValue(frames)
        self.spin_frames.blockSignals(False)
        self.scene.num_frames = frames
        self.scene.update_canvas_rect()
        self.fit_canvas_in_view()

    @staticmethod
    def _safe_rect(r: QRectF) -> QRectF:
        return QRectF(r.x(), r.y(), max(100.0, r.width()), max(100.0, r.height()))

    @staticmethod
    def _place(p: PhotoItem, x: float, y: float, w: float, h: float, rotation: float = 0.0):
        p.setRotation(rotation)
        p.set_cell_size(w, h)
        p.setPos(x, y)
        p.saved_cell = None

    def _layout_in_rect(self, mode: str, photos: List[PhotoItem], area: QRectF, gap: float, rng: random.Random,
                        style: Optional[str] = None):
        """`style`: stile della disposizione propria di una pagina (mosaico, verso della pellicola, albero)."""
        if not photos:
            return
        if mode == "mosaic":
            self._layout_mosaic(photos, area, gap, style or self.mosaic_style)
        elif mode == "justified":
            self._layout_seam(photos, area, gap, [])  # Le righe di «A cavallo», senza giunzioni da attraversare
        elif mode == "tree":
            self._layout_tree(photos, area, gap, style or self.tree_style)
        elif mode == "bento":
            self._layout_bento(photos, area, gap, rng)
        elif mode == "stair":
            self._layout_stair(photos, area, [])
        elif mode == "strips_h":
            self._layout_strips(photos, area, gap, horizontal=True)
        elif mode == "strips_v":
            self._layout_strips(photos, area, gap, horizontal=False)
        elif mode == "scatter":
            self._layout_scatter(photos, area, rng)
        elif mode == "film":
            self._layout_film(photos, area, gap, style or self.film_style)
        else:
            self._layout_grid(photos, area, gap)

    def _layout_grid(self, photos: List[PhotoItem], area: QRectF, gap: float):
        # Calcola numero ottimale di righe e colonne in base al rapporto dell'area (es. 3:4)
        n = len(photos)
        cols = min(n, max(1, round(math.sqrt(n * area.width() / area.height()))))
        rows = math.ceil(n / cols)
        row_h = (area.height() - gap * (rows - 1)) / rows
        idx = 0
        for r in range(rows):
            remaining = n - idx
            cols_in_row = min(cols, math.ceil(remaining / (rows - r)))
            col_w = (area.width() - gap * (cols_in_row - 1)) / cols_in_row
            for c in range(cols_in_row):
                self._place(photos[idx], area.x() + c * (col_w + gap), area.y() + r * (row_h + gap), col_w, row_h)
                idx += 1

    def _layout_mosaic(self, photos: List[PhotoItem], area: QRectF, gap: float, style: str):
        # Foto "Hero" in evidenza + griglia per le altre; la posizione dipende dallo stile scelto
        portrait = area.height() >= area.width()
        if style == "masonry":
            self._layout_masonry(photos, area, gap)
            return
        hero, others = photos[0], photos[1:]
        if not others:
            self._place(hero, area.x(), area.y(), area.width(), area.height())
            return
        x, y, w, h = area.x(), area.y(), area.width(), area.height()

        if style == "two" and len(others) >= 2:
            heroes, rest_photos = photos[:2], photos[2:]
            if portrait:
                band = (h - gap) * 0.55
                half = (w - gap) / 2.0
                self._place(heroes[0], x, y, half, band)
                self._place(heroes[1], x + half + gap, y, half, band)
                rest = QRectF(x, y + band + gap, w, h - band - gap)
            else:
                band = (w - gap) * 0.55
                half = (h - gap) / 2.0
                self._place(heroes[0], x, y, band, half)
                self._place(heroes[1], x, y + half + gap, band, half)
                rest = QRectF(x + band + gap, y, w - band - gap, h)
            self._layout_grid(rest_photos, rest, gap)
            return

        if style == "center" and len(others) >= 2:
            k = math.ceil(len(others) / 2)
            first, second = others[:k], others[k:]
            if portrait:
                mid = (h - 2 * gap) * 0.56
                side = (h - 2 * gap - mid) / 2.0
                self._layout_grid(first, QRectF(x, y, w, side), gap)
                self._place(hero, x, y + side + gap, w, mid)
                self._layout_grid(second, QRectF(x, y + side + mid + 2 * gap, w, side), gap)
            else:
                mid = (w - 2 * gap) * 0.56
                side = (w - 2 * gap - mid) / 2.0
                self._layout_grid(first, QRectF(x, y, side, h), gap)
                self._place(hero, x + side + gap, y, mid, h)
                self._layout_grid(second, QRectF(x + side + mid + 2 * gap, y, side, h), gap)
            return

        where = style if style in ("top", "bottom", "left", "right") else ("top" if portrait else "left")
        if where in ("top", "bottom"):
            hero_h = (h - gap) * 0.55
            rest_h = h - hero_h - gap
            if where == "top":
                self._place(hero, x, y, w, hero_h)
                rest = QRectF(x, y + hero_h + gap, w, rest_h)
            else:
                self._place(hero, x, y + rest_h + gap, w, hero_h)
                rest = QRectF(x, y, w, rest_h)
        else:
            hero_w = (w - gap) * 0.55
            rest_w = w - hero_w - gap
            if where == "left":
                self._place(hero, x, y, hero_w, h)
                rest = QRectF(x + hero_w + gap, y, rest_w, h)
            else:
                self._place(hero, x + rest_w + gap, y, hero_w, h)
                rest = QRectF(x, y, rest_w, h)
        self._layout_grid(others, rest, gap)

    def _layout_masonry(self, photos: List[PhotoItem], area: QRectF, gap: float):
        # Colonne riempite a tutta altezza con foto di altezze diverse e giunzioni sfalsate
        n = len(photos)
        cols = min(n, max(1, round(math.sqrt(n * area.width() / area.height()))))
        if n >= 4:
            cols = max(2, cols)
        col_w = (area.width() - gap * (cols - 1)) / cols
        columns: List[List[Tuple[PhotoItem, float]]] = [[] for _ in range(cols)]
        heights = [0.0] * cols
        for p in photos:
            ratio = min(1.8, max(0.55, 1.0 / p.source_ratio()))
            c = heights.index(min(heights))
            columns[c].append((p, ratio))
            heights[c] += ratio
        for c, items in enumerate(columns):
            if not items:
                continue
            # Alterna foto alte e basse, sfasate tra colonne vicine, così le giunzioni non si allineano mai
            weights = [r * (1.3 if (c + j) % 2 == 0 else 0.77) for j, (_p, r) in enumerate(items)]
            avail = area.height() - gap * (len(items) - 1)
            total = sum(weights)
            cy = area.y()
            cx = area.x() + c * (col_w + gap)
            for (p, _r), wt in zip(items, weights):
                ph = avail * wt / total
                self._place(p, cx, cy, col_w, ph)
                cy += ph + gap

    def _layout_strips(self, photos: List[PhotoItem], area: QRectF, gap: float, horizontal: bool):
        n = len(photos)
        if horizontal:
            row_h = (area.height() - gap * (n - 1)) / n
            for i, p in enumerate(photos):
                self._place(p, area.x(), area.y() + i * (row_h + gap), area.width(), row_h)
        else:
            col_w = (area.width() - gap * (n - 1)) / n
            for i, p in enumerate(photos):
                self._place(p, area.x() + i * (col_w + gap), area.y(), col_w, area.height())

    def _layout_scatter(self, photos: List[PhotoItem], area: QRectF, rng: random.Random):
        # Polaroid: cartoncini bianchi con la striscia larga in basso, sparsi e leggermente inclinati
        # (inclinazione e spostamenti riproducibili tramite seed)
        n = len(photos)
        cols = max(1, math.ceil(math.sqrt(n * area.width() / area.height())))
        rows = math.ceil(n / cols)
        cell_w = area.width() / cols
        cell_h = area.height() / rows
        for i, p in enumerate(photos):
            r, c = divmod(i, cols)
            # Il cartoncino ha le proporzioni di una Polaroid (finestra quadrata) e sta nell'88% della cella
            w = min(cell_w * 0.88, cell_h * 0.88 * POLAROID_RATIO)
            h = w / POLAROID_RATIO
            jitter_x = rng.uniform(-cell_w * 0.08, cell_w * 0.08)
            jitter_y = rng.uniform(-cell_h * 0.08, cell_h * 0.08)
            x = area.x() + c * cell_w + (cell_w - w) / 2.0 + jitter_x
            y = area.y() + r * cell_h + (cell_h - h) / 2.0 + jitter_y
            self._place(p, x, y, w, h, rng.uniform(-7.5, 7.5))
            p.frame = "polaroid"
            p.update()

    def _layout_film(self, photos: List[PhotoItem], area: QRectF, gap: float, style: str = "auto"):
        """
        «Pellicola»: strisce di fotogrammi attaccati, con le perforazioni, orizzontali o verticali
        (`style`: "horizontal", "vertical" o "auto" = sceglie il verso). Sceglie il numero di strisce che
        dà alle finestre le proporzioni più vicine a quelle medie delle foto riempiendo il più possibile
        l'area; lo slider Spazio separa le strisce.
        """
        n = len(photos)
        target = math.exp(sum(math.log(min(2.2, max(0.5, p.source_ratio()))) for p in photos) / n)
        best = None
        directions = {"horizontal": (False,), "vertical": (True,)}.get(style, (False, True))
        for vertical in directions:
            length, across = (area.height(), area.width()) if vertical else (area.width(), area.height())
            # Proporzioni volute della finestra misurate lungo la striscia (lunghezza / spessore)
            want = 1.0 / target if vertical else target
            for rows in range(1, n + 1):
                frame_len = length / math.ceil(n / rows)
                avail = (across - gap * (rows - 1)) / rows
                if avail <= 0:
                    continue
                # Spessore della striscia: quello che dà la finestra voluta, se ci sta
                thick = min(avail, frame_len / (want * (1.0 - 2.0 * FILM_BAND) + 2.0 * FILM_SIDE))
                ratio = (frame_len - 2.0 * FILM_SIDE * thick) / ((1.0 - 2.0 * FILM_BAND) * thick)
                fill = (rows * thick + gap * (rows - 1)) / across
                # Fotogrammi che mancano per completare le strisce (le più corte restano centrate)
                empty = rows * math.ceil(n / rows) - n
                score = abs(math.log(ratio / want)) + (1.0 - fill) + 0.5 * empty / (rows * math.ceil(n / rows))
                if best is None or score < best[0]:
                    best = (score, vertical, rows, thick)
        if best is None:
            self._layout_grid(photos, area, gap)
            return
        _, vertical, rows, thick = best
        length, across = (area.height(), area.width()) if vertical else (area.width(), area.height())
        cols = math.ceil(n / rows)
        frame_len = length / cols
        start = (across - rows * thick - gap * (rows - 1)) / 2.0
        idx = 0
        for r in range(rows):
            count = math.ceil((n - idx) / (rows - r))
            off = start + r * (thick + gap)
            lead = (cols - count) * frame_len / 2.0  # Striscia più corta: un pezzo di pellicola centrato
            for k in range(count):
                p = photos[idx]
                idx += 1
                pos = lead + k * frame_len
                if vertical:
                    self._place(p, area.x() + off, area.y() + pos, thick, frame_len)
                    p.frame = "film_v"
                else:
                    self._place(p, area.x() + pos, area.y() + off, frame_len, thick)
                    p.frame = "film"
                p.update()

    def _layout_seam(self, photos: List[PhotoItem], area: QRectF, gap: float,
                     seams: Optional[List[float]] = None):
        """
        «A cavallo»: righe giustificate su tutta l'area, con le proporzioni vere delle foto.
        Nessuno spazio tra due foto cade vicino a una giunzione: ogni giunzione è attraversata da una
        foto, che resta visibile per almeno SEAM_KEEP della pagina da entrambe le parti.
        `seams` = x delle giunzioni da attraversare (None = tutte quelle della tela).
        """
        aspects = []
        for p in photos:
            aspects.append(min(2.2, max(0.5, p.source_ratio())))
        w_avail, h_avail = area.width(), area.height()

        # Numero di righe: quello che, a proporzioni intatte, riempie meglio l'altezza della tela
        best = None
        for r in range(1, min(len(photos), 8) + 1):
            rows = self._split_rows(aspects, r)
            heights = [(w_avail - gap * (len(row) - 1)) / sum(aspects[i] for i in row) for row in rows]
            score = abs(math.log((sum(heights) + gap * (r - 1)) / h_avail))
            if best is None or score < best[0]:
                best = (score, rows, heights)
        _, rows, heights = best
        scale = (h_avail - gap * (len(rows) - 1)) / sum(heights)

        fw = self.scene.frame_w
        if seams is None:
            seams = [k * fw for k in range(1, self.scene.num_frames)]
        keep = fw * self.SEAM_KEEP
        y = area.y()
        for row, row_h in zip(rows, heights):
            row_h *= scale
            total_a = sum(aspects[i] for i in row)
            inner = w_avail - gap * (len(row) - 1)
            # Centri degli spazi tra le foto della riga
            cuts, x = [], area.x()
            for i in row[:-1]:
                x += inner * aspects[i] / total_a
                cuts.append(x + gap / 2.0)
                x += gap
            # Sposta gli spazi troppo vicini a una giunzione, senza rendere una foto troppo stretta
            min_w = row_h * 0.45
            for j, c in enumerate(cuts):
                near = [sx for sx in seams if abs(c - sx) < keep]
                if not near:
                    continue
                lo = (cuts[j - 1] if j > 0 else area.x() - gap / 2.0) + min_w + gap
                hi = (cuts[j + 1] if j + 1 < len(cuts) else area.right() + gap / 2.0) - min_w - gap
                options = [t for t in (near[0] - keep, near[0] + keep)
                           if lo <= t <= hi and not any(abs(t - sx) < keep - 0.5 for sx in seams)]
                if options:
                    cuts[j] = min(options, key=lambda t: abs(t - c))
            edges = [area.x() - gap / 2.0] + cuts + [area.right() + gap / 2.0]
            for k, i in enumerate(row):
                left, right = edges[k] + gap / 2.0, edges[k + 1] - gap / 2.0
                self._place(photos[i], left, y, right - left, row_h)
            y += row_h + gap

    @staticmethod
    def _split_rows(aspects: List[float], rows: int) -> List[List[int]]:
        """Divide le foto (in ordine) in righe con somme di proporzioni il più possibile uguali."""
        n = len(aspects)
        pre = [0.0]
        for a in aspects:
            pre.append(pre[-1] + a)
        target = pre[-1] / rows
        inf = float("inf")
        cost = [[inf] * (n + 1) for _ in range(rows + 1)]
        back = [[0] * (n + 1) for _ in range(rows + 1)]
        cost[0][0] = 0.0
        for k in range(1, rows + 1):
            for i in range(k, n + 1):
                for j in range(k - 1, i):
                    c = cost[k - 1][j] + (pre[i] - pre[j] - target) ** 2
                    if c < cost[k][i]:
                        cost[k][i], back[k][i] = c, j
        bounds, i = [], n
        for k in range(rows, 0, -1):
            j = back[k][i]
            bounds.append(list(range(j, i)))
            i = j
        return bounds[::-1]

    # ---------- Albero ----------
    def _layout_tree(self, photos: List[PhotoItem], area: QRectF, gap: float, style: str = "balanced"):
        """
        «Albero»: la pagina si divide in due (affiancate o una sopra l'altra), ogni parte ancora in due,
        fino a una foto per riquadro. Tra le divisioni che tengono l'ordine delle foto sceglie quella
        con la forma più vicina all'area e i riquadri di misure più simili: ogni foto resta quasi alle
        sue proporzioni. `style` "golden" = spirale aurea.
        """
        if style == "golden":
            self._layout_golden(photos, area, gap)
            return
        n = len(photos)
        if n > self.TREE_MAX:
            # Troppe foto per cercare tra tutte le divisioni: l'area si taglia a metà sul lato lungo,
            # in proporzione al numero di foto, finché ogni parte ne ha al massimo TREE_MAX
            k = n // 2
            x, y, w, h = area.x(), area.y(), area.width(), area.height()
            if w >= h:
                lw = (w - gap) * k / n
                self._layout_tree(photos[:k], QRectF(x, y, lw, h), gap)
                self._layout_tree(photos[k:], QRectF(x + lw + gap, y, w - lw - gap, h), gap)
            else:
                lh = (h - gap) * k / n
                self._layout_tree(photos[:k], QRectF(x, y, w, lh), gap)
                self._layout_tree(photos[k:], QRectF(x, y + lh + gap, w, h - lh - gap), gap)
            return
        aspects = tuple(round(min(2.2, max(0.5, p.source_ratio())), 3) for p in photos)
        tree = _best_tree(aspects, round(area.width() / area.height(), 3))
        if tree is None:
            self._layout_grid(photos, area, gap)
            return
        self._place_tree(photos, tree, area.x(), area.y(), area.width(), area.height(), gap)

    def _place_tree(self, photos: List[PhotoItem], t, x: float, y: float, w: float, h: float, gap: float):
        if isinstance(t, int):
            self._place(photos[t], x, y, w, h)
            return
        side, left, right, al, ar = t
        if side == "h":
            lw = (w - gap) * al / (al + ar)
            self._place_tree(photos, left, x, y, lw, h, gap)
            self._place_tree(photos, right, x + lw + gap, y, w - lw - gap, h, gap)
        else:
            lh = (h - gap) * ar / (al + ar)  # Altezze in proporzione a 1/a
            self._place_tree(photos, left, x, y, w, lh, gap)
            self._place_tree(photos, right, x, y + lh + gap, w, h - lh - gap, gap)

    def _layout_golden(self, photos: List[PhotoItem], area: QRectF, gap: float):
        """
        Albero aureo: ogni foto prende il 61,8% dello spazio rimasto, girando a spirale (in alto, a destra,
        in basso, a sinistra; sulle pagine orizzontali si parte da sinistra). Con molte foto la spirale
        si ferma prima e le ultime si dividono lo spazio rimasto con l'albero equilibrato.
        """
        n = len(photos)
        x, y, w, h = area.x(), area.y(), area.width(), area.height()
        steps = n - 1 if n <= 5 else (2 if n <= 7 else 1)
        sides = ("top", "right", "bottom", "left") if h >= w else ("left", "top", "right", "bottom")
        for i in range(steps):
            side = sides[i % 4]
            if side in ("top", "bottom"):
                ph = (h - gap) * self.GOLDEN
                self._place(photos[i], x, y if side == "top" else y + h - ph, w, ph)
                if side == "top":
                    y += ph + gap
                h -= ph + gap
            else:
                pw = (w - gap) * self.GOLDEN
                self._place(photos[i], x if side == "left" else x + w - pw, y, pw, h)
                if side == "left":
                    x += pw + gap
                w -= pw + gap
        rest = photos[steps:]
        if len(rest) == 1:
            self._place(rest[0], x, y, w, h)
        else:
            self._layout_tree(rest, QRectF(x, y, max(1.0, w), max(1.0, h)), gap, "balanced")

    # ---------- Bento ----------
    def _layout_bento(self, photos: List[PhotoItem], area: QRectF, gap: float, rng: random.Random):
        """
        «Bento»: una griglia di celle quasi quadrate, circa 1,6 celle per foto. La prima foto prende 2×2
        celle, le orizzontali 2×1, le verticali 1×2 e le altre 1×1 (a caso col seed, finché le celle
        bastano); le celle rimaste vuote allargano i riquadri vicini.
        """
        n = len(photos)
        if n == 1:
            self._place(photos[0], area.x(), area.y(), area.width(), area.height())
            return
        ratio = area.width() / area.height()
        best = None
        for cols in range(2, 41):
            rows = max(1, round(cols / ratio))
            cells = cols * rows
            if cells < n:
                continue
            score = abs(cells - 1.6 * n)
            if best is None or score < best[0]:
                best = (score, cols, rows)
        if best is None:
            self._layout_grid(photos, area, gap)
            return
        _, cols, rows = best
        grid = [[None] * cols for _ in range(rows)]
        tiles: List[List[int]] = []  # [colonna, riga, larghezza, altezza] in celle
        extra = cols * rows - n      # Celle in più da dare ai riquadri grandi

        def fits(c: int, r: int, tw: int, th: int) -> bool:
            return (c + tw <= cols and r + th <= rows
                    and all(grid[rr][cc] is None for rr in range(r, r + th) for cc in range(c, c + tw)))

        def mark(i: int, c: int, r: int, tw: int, th: int):
            for rr in range(r, r + th):
                for cc in range(c, c + tw):
                    grid[rr][cc] = i

        for i, p in enumerate(photos):
            r, c = next((rr, cc) for rr in range(rows) for cc in range(cols) if grid[rr][cc] is None)
            a = p.source_ratio()
            options = []
            if i == 0:
                options.append((2, 2))
            # Le celle in più si spendono lungo tutta la pagina, non solo in cima
            if rng.random() < min(1.0, 1.6 * extra / max(1, n - i)):
                if a >= 1.15:
                    options.append((2, 1))
                elif a <= 0.87:
                    options.append((1, 2))
                else:
                    options += rng.sample([(2, 1), (1, 2)], 2)
            options.append((1, 1))
            for tw, th in options:
                if tw * th - 1 <= extra and fits(c, r, tw, th):
                    break
            mark(i, c, r, tw, th)
            tiles.append([c, r, tw, th])
            extra -= tw * th - 1

        # Celle rimaste vuote: allarga un riquadro vicino che ci entra senza scavalcarne altri
        holes = [(c, r) for r in range(rows) for c in range(cols) if grid[r][c] is None]
        while holes:
            progress = False
            for c, r in holes:
                for i, (tc, tr, tw, th) in enumerate(tiles):
                    grow = None
                    if tc + tw == c and tr <= r < tr + th and fits(c, tr, 1, th):
                        grow = (tc, tr, tw + 1, th, c, tr, 1, th)       # Verso destra
                    elif tr + th == r and tc <= c < tc + tw and fits(tc, r, tw, 1):
                        grow = (tc, tr, tw, th + 1, tc, r, tw, 1)       # Verso il basso
                    elif tc == c + 1 and tr <= r < tr + th and fits(c, tr, 1, th):
                        grow = (c, tr, tw + 1, th, c, tr, 1, th)        # Verso sinistra
                    elif tr == r + 1 and tc <= c < tc + tw and fits(tc, r, tw, 1):
                        grow = (tc, r, tw, th + 1, tc, r, tw, 1)        # Verso l'alto
                    if grow:
                        tiles[i] = list(grow[:4])
                        mark(i, *grow[4:])
                        progress = True
                        break
                if progress:
                    break
            holes = [(c, r) for r in range(rows) for c in range(cols) if grid[r][c] is None]
            if not progress:
                self._layout_grid(photos, area, gap)  # Non dovrebbe capitare: meglio una griglia che dei buchi
                return

        cw = (area.width() - gap * (cols - 1)) / cols
        ch = (area.height() - gap * (rows - 1)) / rows
        for p, (c, r, tw, th) in zip(photos, tiles):
            self._place(p, area.x() + c * (cw + gap), area.y() + r * (ch + gap),
                        tw * cw + (tw - 1) * gap, th * ch + (th - 1) * gap)

    # ---------- Scala ----------
    def _layout_stair(self, photos: List[PhotoItem], area: QRectF, seams: List[float]):
        """
        «Scala»: foto accavallate di un terzo che scendono in diagonale. Su più pagine ogni pagina ha la
        sua discesa e l'ultima foto di ogni pagina passa nella successiva; su una pagina sola la discesa
        va dall'angolo in alto a sinistra a quello in basso a destra. Le foto dopo stanno sopra.
        """
        n = len(photos)
        x, y, w, h = area.x(), area.y(), area.width(), area.height()
        if n == 1:
            pw, ph = w * 0.7, h * 0.7
            self._place(photos[0], x + (w - pw) / 2.0, y + (h - ph) / 2.0, pw, ph)
            return
        per = max(2, math.ceil(n / (len(seams) + 1)))  # Gradini di ogni discesa
        dx = w / (n + 0.5)
        pw = 1.5 * dx
        for i, p in enumerate(photos):
            ph = min(h * 0.7, pw / min(1.7, max(0.6, p.source_ratio())))
            step = (i % per) / (per - 1)
            self._place(p, x + i * dx, y + (h - ph) * step, pw, ph)
        # Le foto dopo coprono quelle prima: si riusano i loro piani, in ordine
        for p, z in zip(photos, sorted(p.zValue() for p in photos)):
            p.setZValue(z)

    @staticmethod
    def _slot(p: PhotoItem) -> tuple:
        return (QPointF(p.pos()), p.cell_w, p.cell_h, p.rotation(), p.zValue(), p.layout_index)

    @staticmethod
    def _apply_slot(p: PhotoItem, slot: tuple):
        pos, w, h, rot, z, layout_index = slot
        p.set_cell_size(w, h)
        p.setPos(pos)
        p.setRotation(rot)
        p.setZValue(z)
        p.layout_index = layout_index

    def shuffle_canvas_photos(self):
        """Rimescola l'ordine delle foto mantenendo esattamente le posizioni e dimensioni correnti."""
        photos = self._layout_photos()
        if len(photos) < 2:
            return
        slots = [self._slot(p) for p in photos]
        shuffled = slots[:]
        while shuffled == slots:  # Garantisce che qualcosa cambi davvero
            random.shuffle(shuffled)
        for p, slot in zip(photos, shuffled):
            self._apply_slot(p, slot)
        self.scene.update()
        self._schedule_commit()

    # ---------- Foto spostate da una pagina all'altra ----------
    def _photo_pages(self) -> dict:
        """Pagina in cui la disposizione mette ogni foto ordinata: {uid: pagina}."""
        ordered = self._layout_photos()
        pages, start = {}, 0
        for f, count in enumerate(self._page_photo_counts(len(ordered))):
            for p in ordered[start:start + count]:
                pages[p.uid] = f
            start += count
        return pages

    def _pages_split(self) -> bool:
        """Le foto si dividono per pagina (altrimenti non ha senso spostarle da una pagina all'altra)."""
        return (self.chk_per_frame.isChecked() and self.current_layout_mode not in self.CROSS_PAGE_MODES
                and self.scene.num_frames > 1)

    def _move_photos_to_page(self, photos: List[PhotoItem], target: int):
        """
        Mette le foto nella pagina `target` (in fondo alle sue foto). Le pagine toccate fissano il
        loro nuovo numero di foto, così il prossimo ridisegno non le riporta dov'erano.
        """
        if not self._pages_split() or not (0 <= target < self.scene.num_frames):
            return False
        if self.scene.page_locked(target):
            self.statusBar().showMessage(f"La pagina {target + 1} è bloccata: sbloccala prima", 5000)
            return False
        ordered = self._layout_photos()
        current = self._photo_pages()
        movers = [p for p in photos if not p.free and current.get(p.uid, target) != target]
        if not movers:
            return False
        by_page: List[List[PhotoItem]] = [[] for _ in range(self.scene.num_frames)]
        for p in ordered:
            if p not in movers:
                by_page[min(current.get(p.uid, 0), self.scene.num_frames - 1)].append(p)
        by_page[target].extend(movers)
        counts = self.scene.page_counts
        counts.extend([None] * (self.scene.num_frames - len(counts)))
        for f in {current[p.uid] for p in movers} | {target}:
            counts[f] = len(by_page[f])
        self._trim_page_lists()
        for i, p in enumerate(p for page in by_page for p in page):
            p.layout_index = i
        self._relayout_keep()
        self.statusBar().showMessage(
            (f"Foto spostata nella pagina {target + 1}" if len(movers) == 1
             else f"{len(movers)} foto spostate nella pagina {target + 1}"), 4000)
        self._schedule_commit()
        return True

    def _insert_into_page(self, new: List[PhotoItem], target: int, current: dict):
        """
        Foto appena create messe in fondo alla pagina `target`; `current` è la pagina delle foto
        già ordinate (letta prima di crearle). La pagina fissa il suo nuovo numero di foto.
        """
        n = self.scene.num_frames
        by_page: List[List[PhotoItem]] = [[] for _ in range(n)]
        for p in self._layout_photos():
            if p not in new:
                by_page[min(current.get(p.uid, n - 1), n - 1)].append(p)
        by_page[target].extend(new)
        counts = self.scene.page_counts
        counts.extend([None] * (n - len(counts)))
        counts[target] = len(by_page[target])
        self._trim_page_lists()
        for i, p in enumerate(p for page in by_page for p in page):
            p.layout_index = i
        self._relayout_keep()

    def _on_photo_dropped(self, item: PhotoItem):
        """Foto trascinata e rilasciata su un'altra pagina: passa a quella pagina e ci resta."""
        dragged = [p for p in self._selected_photos() if not p.free] or ([item] if not item.free else [])
        locked = [self._page_of(p) for p in dragged if self.scene.page_locked(self._page_of(p))]
        if locked:
            # Su una pagina bloccata non entra niente: la foto torna al suo posto
            self._relayout_keep()
            self.statusBar().showMessage(f"La pagina {locked[0] + 1} è bloccata: sbloccala prima", 5000)
            return
        if not self._pages_split():
            return
        current = self._photo_pages()
        group = {f: g for g in self.scene.seam_groups() for f in range(g[0], g[1] + 1)}
        targets = {}
        for p in dragged:
            page = self._page_of(p)
            # Dentro lo stesso gruppo «a cavallo» la foto non cambia pagina: attraversa già le giunzioni
            if 0 <= page < self.scene.num_frames and group[page] != group.get(current.get(p.uid, page)):
                targets.setdefault(page, []).append(p)
        for page, photos in targets.items():
            self._move_photos_to_page(photos, page)

    def _toggle_free_selected(self):
        """Foto libera ↔ foto nella disposizione, per le foto selezionate."""
        photos = self._selected_photos()
        if not photos:
            return
        make_free = not all(p.free for p in photos)
        for p in photos:
            p.set_free(make_free)
            if make_free:
                p.setZValue(self._max_z() + 1.0)  # Davanti alle foto ordinate
        self._relayout_keep()
        if make_free:
            self.statusBar().showMessage("Foto libera: spostala dove vuoi, la disposizione non la tocca più", 5000)
        else:
            self.statusBar().showMessage("La foto è tornata nella disposizione", 4000)
        self._schedule_commit()

    def swap_two_selected_photos(self):
        selected = self._selected_photos()
        if len(selected) != 2:
            QMessageBox.information(
                self,
                "Scambia due foto",
                kb("Seleziona esattamente 2 foto sulla tela: clicca la prima, poi Ctrl+clic sulla seconda.")
            )
            return
        p1, p2 = selected
        s1, s2 = self._slot(p1), self._slot(p2)
        self._apply_slot(p1, s2)
        self._apply_slot(p2, s1)
        self.scene.update()
        self._schedule_commit()
