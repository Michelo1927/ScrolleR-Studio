"""Algoritmi di disposizione automatica, mescola e scambia."""
import math
import random
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QRectF, QPointF
from PyQt6.QtWidgets import QMessageBox

from scrollr.canvas.photo_item import FILM_BAND, FILM_SIDE, POLAROID_RATIO, PhotoItem
from scrollr.canvas.video_item import VideoItem
from scrollr.icons import make_icon
from scrollr.keys import kb
from scrollr.theme import THEME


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

    # Impostazioni che ogni pagina può avere sue (None nella pagina = quelle comuni a tutte)
    PAGE_KEYS = ("mode", "style", "gap", "margin", "shadow", "depth", "seed")
    STYLED_MODES = {"mosaic": "mosaic_style", "film": "film_style", "tree": "tree_style"}

    # ================= IMPOSTAZIONI DELLA PAGINA =================
    def _canvas_mode(self) -> Optional[str]:
        """«A cavallo» o «Scala» su tutto il progetto, se accese: allora le pagine seguono loro."""
        return self.current_layout_mode if self.current_layout_mode in self.CROSS_PAGE_MODES else None

    def _default_page_mode(self) -> str:
        """Disposizione delle pagine che non ne hanno una propria."""
        mode = self.current_layout_mode
        return self.page_default_mode if mode in self.CROSS_PAGE_MODES else mode

    def _page_group(self, k: int) -> Tuple[int, int]:
        """Il gruppo di pagine «a cavallo» della pagina k: (prima, ultima); da sola è (k, k)."""
        return next((g for g in self.scene.seam_groups() if g[0] <= k <= g[1]), (k, k))

    def _page_settings(self, k: int) -> dict:
        """Impostazioni in uso nella pagina k: le sue, oppure quelle comuni a tutte le pagine."""
        s = {"mode": self._default_page_mode(), "style": None, "gap": self.layout_gap,
             "margin": self.layout_margin, "shadow": self.scene.polaroid_shadow,
             "depth": self.scene.polaroid_depth, "seed": None}
        own = self.scene.page_layouts[k] if 0 <= k < len(self.scene.page_layouts) else None
        if own:
            s.update({key: v for key, v in own.items() if key in self.PAGE_KEYS and v is not None})
        if s["style"] is None and s["mode"] in self.STYLED_MODES:
            s["style"] = getattr(self, self.STYLED_MODES[s["mode"]])
        return s

    def _set_page_settings(self, k: int, **changes) -> bool:
        """
        Cambia le impostazioni della pagina k e ridispone solo lei (con le pagine «a cavallo» del suo gruppo):
        le altre pagine non si toccano. Spaziatura e margine valgono per tutto il gruppo.
        """
        if not (0 <= k < self.scene.num_frames):
            return False
        if self.scene.page_locked(k):
            self.statusBar().showMessage(f"La pagina {k + 1} è bloccata: sbloccala prima", 5000)
            return False
        if "mode" in changes and "style" not in changes:
            changes["style"] = None  # Una disposizione nuova parte dal suo stile di sempre
        a, b = self._page_group(k)
        layouts = self.scene.page_layouts
        layouts.extend([None] * (b + 1 - len(layouts)))
        for f in range(a, b + 1):
            own = dict(layouts[f] or {})
            if "mode" not in own:
                # La prima scelta propria parte da quelle in uso (il modo serve sempre, anche al telefono)
                s = self._page_settings(f)
                own.update({key: s[key] for key in ("mode", "style", "gap", "margin", "shadow", "depth")})
            own.update(changes if f == k else {key: v for key, v in changes.items() if key in ("gap", "margin")})
            layouts[f] = own
        self._trim_page_lists()
        self.apply_auto_layout(pages=range(a, b + 1))
        self._sync_page_panel()
        self.scene.update()
        self._schedule_commit()
        return True

    # ---------- Pannello Pagina ----------
    def _on_layout_button(self, mode: str):
        """Riquadro di una disposizione: vale per la pagina corrente (ogni clic la rimescola)."""
        k = self._current_page()
        seed = random.randrange(1 << 30)
        if self._canvas_mode():
            # Si torna alle pagine separate: ognuna con la sua disposizione, la corrente con quella scelta
            self._leave_canvas_mode()
            name = self.scene.layout_names.get(mode, mode)
            self.apply_auto_layout()
            self.statusBar().showMessage(f"Pagine di nuovo separate: la pagina {k + 1} è in «{name}»", 6000)
        if mode == "cover":
            self._make_room_for_cover(k)
        if not self._set_page_settings(k, mode=mode, seed=seed):
            self._sync_page_panel()

    def _make_room_for_cover(self, k: int):
        """Copertina: la pagina tiene la sua prima foto; le altre passano nella pagina dopo."""
        if self.scene.page_locked(k):
            return
        photos = self._layout_page_map().get(k, [])
        extra = photos[1:]
        if not extra:
            return
        target = k + 1
        if target >= self.scene.num_frames or self.scene.page_locked(target):
            if self.scene.num_frames >= self.spin_frames.maximum():
                return  # Nessun posto: restano in copertina, a tutta pagina
            self._insert_page_at(target)
        self._move_photos_to_page(extra, target, quiet=True)
        self.statusBar().showMessage(f"Copertina: le altre {len(extra)} foto sono passate alla pagina {target + 1}"
                                     if len(extra) > 1 else
                                     f"Copertina: l'altra foto è passata alla pagina {target + 1}", 6000)

    def _on_mosaic_style_changed(self, index: int):
        self._on_page_style_changed("mosaic", self.combo_mosaic.itemData(index) or "auto")

    def _on_film_style_changed(self, index: int):
        self._on_page_style_changed("film", self.combo_film.itemData(index) or "auto")

    def _on_tree_style_changed(self, index: int):
        self._on_page_style_changed("tree", self.combo_tree.itemData(index) or "balanced")

    def _on_page_style_changed(self, mode: str, style: str):
        if self._restoring or self._syncing_page_panel:
            return
        k = self._current_page()
        if self._page_settings(k)["mode"] == mode:
            self._set_page_settings(k, style=style)

    def _on_page_spacing_changed(self, *_):
        """Spaziatura e margine: della pagina corrente (con «A cavallo» o «Scala», di tutta la tela)."""
        if self._restoring or self._syncing_page_panel:
            return
        gap, margin = self.slider_gap.value(), self.slider_margin.value()
        if self._canvas_mode():
            self.layout_gap, self.layout_margin = gap, margin
            self._relayout_keep()
            return
        k = self._current_page()
        s = self._page_settings(k)
        if (s["gap"], s["margin"]) != (gap, margin):
            self._set_page_settings(k, gap=gap, margin=margin)

    def _on_polaroid_look_changed(self, *_):
        """Ombra e rilievo delle Polaroid della pagina: cambia solo il disegno, le foto restano dove sono."""
        if self._restoring or self._syncing_page_panel:
            return
        k = self._current_page()
        if self.scene.page_locked(k):
            return
        layouts = self.scene.page_layouts
        layouts.extend([None] * (k + 1 - len(layouts)))
        own = dict(layouts[k] or {})
        if "mode" not in own:
            s = self._page_settings(k)
            own.update({key: s[key] for key in ("mode", "style", "gap", "margin", "shadow", "depth")})
        own.update(shadow=self.slider_polaroid_shadow.value(), depth=self.slider_polaroid_depth.value())
        layouts[k] = own
        for p in self.get_canvas_photos():
            if p.frame == "polaroid":
                p.prepareGeometryChange()  # L'ombra cambia l'ingombro della foto
                p.update()
        self._schedule_commit()

    def _apply_page_to_all(self):
        """«Applica a tutte le pagine»: le impostazioni della pagina corrente diventano quelle di tutte."""
        k = self._current_page()
        s = self._page_settings(k)
        # Le pagine bloccate tengono le impostazioni che hanno adesso (anche ombra e rilievo delle Polaroid)
        layouts = self.scene.page_layouts
        layouts.extend([None] * (self.scene.num_frames - len(layouts)))
        for f in range(self.scene.num_frames):
            if self.scene.page_locked(f) and not layouts[f]:
                frozen = self._page_settings(f)
                layouts[f] = {key: frozen[key] for key in ("mode", "style", "gap", "margin", "shadow", "depth")}
        self.current_layout_mode = self.page_default_mode = s["mode"]
        if s["mode"] in self.STYLED_MODES and s["style"]:
            setattr(self, self.STYLED_MODES[s["mode"]], s["style"])
        self.layout_gap, self.layout_margin = s["gap"], s["margin"]
        self.scene.polaroid_shadow, self.scene.polaroid_depth = s["shadow"], s["depth"]
        for f in range(min(len(layouts), self.scene.num_frames)):
            if not self.scene.page_locked(f):
                layouts[f] = None
        self._trim_page_lists()
        if s["mode"] == "cover":
            self.statusBar().showMessage("La copertina vale per una pagina sola: scegline un'altra per tutte", 6000)
            self.current_layout_mode = self.page_default_mode = "grid"
        self._relayout_keep()
        self._sync_page_panel()
        name = self.scene.layout_names.get(self.current_layout_mode, self.current_layout_mode)
        locked = " (non quelle bloccate)" if self._any_page_locked() else ""
        self.statusBar().showMessage(f"Tutte le pagine{locked} in «{name}», con la stessa spaziatura e lo "
                                     "stesso margine", 5000)
        self._schedule_commit()

    def _on_page_join_toggled(self, on: bool):
        if not (self._restoring or self._syncing_page_panel):
            self._set_page_joined(self._current_page(), on)

    def _sync_page_panel(self):
        """Pannello Pagina allineato alla pagina corrente (dopo un clic, un Annulla, un'apertura…)."""
        if not hasattr(self, "layout_tiles"):
            return
        sc = self.scene
        n = sc.num_frames
        k = self._current_page()
        s = self._page_settings(k)
        cross = self._canvas_mode()
        locked = sc.page_locked(k)
        a, b = self._page_group(k)
        joined = a != b and not cross
        mode = s["mode"]
        self._syncing_page_panel = True
        try:
            self.lbl_page_title.setText(f"Pagina {k + 1}" if n > 1 else "Pagina")
            self.lbl_page_of.setText(f" di {n}" if n > 1 else "")
            self.btn_page_prev.setVisible(n > 1)
            self.btn_page_next.setVisible(n > 1)
            self.btn_page_prev.setEnabled(k > 0)
            self.btn_page_next.setEnabled(k < n - 1)
            self.btn_page_lock.setIcon(make_icon("lock", THEME["accent"] if locked else THEME["muted"]))
            self.btn_page_lock.setToolTip("Pagina bloccata: clic per sbloccarla" if locked else
                                          "Blocca la pagina così com'è: foto, disposizione e modifiche\n"
                                          "non cambiano più finché non la sblocchi")

            # Riquadri: la disposizione della pagina (nessuno acceso se la pagina segue tutta la tela)
            self.layout_group.setExclusive(False)
            for m, tile in self.layout_tiles.items():
                tile.setChecked(not cross and m == mode)
                tile.setEnabled(not locked)
            self.layout_group.setExclusive(True)
            self.layout_tiles["cover"].setVisible(self.project_type != "reel")
            for m, tile in self.canvas_mode_tiles.items():
                tile.setChecked(cross == m)
                tile.setEnabled(self.project_type != "reel" or m == "stair")

            show = not cross
            self.mosaic_style_box.setVisible(show and mode == "mosaic")
            self.film_style_box.setVisible(show and mode == "film")
            self.tree_style_box.setVisible(show and mode == "tree")
            self.polaroid_box.setVisible(show and mode == "scatter")
            for combo, key in ((self.combo_mosaic, "mosaic"), (self.combo_film, "film"), (self.combo_tree, "tree")):
                value = s["style"] if mode == key else getattr(self, self.STYLED_MODES[key])
                idx = combo.findData(value)
                if idx >= 0 and idx != combo.currentIndex():
                    combo.setCurrentIndex(idx)
            for box in (self.mosaic_style_box, self.film_style_box, self.tree_style_box, self.polaroid_box):
                box.setEnabled(not locked)
            for slider, value in ((self.slider_polaroid_shadow, s["shadow"]), (self.slider_polaroid_depth, s["depth"]),
                                  (self.slider_gap, self.layout_gap if cross else s["gap"]),
                                  (self.slider_margin, self.layout_margin if cross else s["margin"])):
                if slider.value() != int(value):
                    slider.setValue(int(value))
            self.slider_gap.setEnabled(not locked)
            self.slider_margin.setEnabled(not locked)

            can_join = 0 <= k < n - 1 and not cross and not locked and not sc.page_locked(k + 1)
            self.chk_page_join.setVisible(n > 1)
            self.chk_page_join.setChecked(sc.joined(k))
            self.chk_page_join.setEnabled(can_join or sc.joined(k) and not locked and not cross)
            self.chk_page_join.update()
            self.btn_apply_all.setEnabled(not locked and n > 1)
            self.btn_bg_color.setEnabled(not locked)
            self._update_replace_button()  # Le foto delle pagine bloccate non si sostituiscono
            self.btn_clear_page.setEnabled(not locked)
            self.btn_shuffle.setEnabled(not locked)
            self.per_page_box.setEnabled(not cross)
            self.btn_redistribute.setEnabled(not cross)

            if locked:
                note = "Pagina bloccata: sbloccala col lucchetto per cambiarla."
            elif cross:
                name = sc.layout_names.get(cross, cross)
                note = (f"Tutte le pagine seguono «{name}» (Tutto il progetto). Scegli una disposizione "
                        "per tornare alle pagine separate.")
            elif joined:
                note = (f"Pagine {a + 1}–{b + 1} unite «a cavallo»: ognuna tiene la sua disposizione. "
                        "Spaziatura e margine valgono per tutte.")
            else:
                note = ""
            self.lbl_page_note.setText(note)
            self.lbl_page_note.setVisible(bool(note))
        finally:
            self._syncing_page_panel = False

    def _on_canvas_mode_button(self, mode: str):
        """«A cavallo» o «Scala» su tutto il progetto; di nuovo sullo stesso pulsante si torna alle pagine."""
        if self.current_layout_mode == mode:
            self._leave_canvas_mode()
            self.statusBar().showMessage("Pagine di nuovo separate: ognuna con la sua disposizione", 5000)
        else:
            if not self._canvas_mode():
                self._remember_photo_pages()
            self._layout_seed = random.randrange(1 << 30)
            self.current_layout_mode = mode
        self._relayout_keep()
        self._sync_page_panel()
        self._schedule_commit()

    def _remember_photo_pages(self):
        """Prima di «A cavallo» o «Scala»: in quale pagina sta ogni foto, per rimetterla lì quando si torna indietro."""
        photos = sorted(self._layout_photos(), key=lambda p: (p.layout_index, p.uid))
        self._pages_before_cross = (self.scene.num_frames, [(p.uid, self._photo_page(p)) for p in photos])

    def _leave_canvas_mode(self):
        """
        Torna alle pagine separate, con le foto divise tra le pagine com'erano prima. Se intanto le foto o le
        pagine sono cambiate, ogni foto resta nella pagina in cui si trova.
        """
        self.current_layout_mode = self.page_default_mode
        saved, self._pages_before_cross = self._pages_before_cross, None
        if saved is None:
            return
        frames, places = saved
        photos = sorted(self._layout_photos(), key=lambda p: (p.layout_index, p.uid))
        if frames != self.scene.num_frames or {p.uid for p in photos} != {uid for uid, _ in places} \
                or any(self.scene.page_locked(page) for _, page in places):
            return
        # Per posizione nell'ordine e non per foto: uno scambio fatto nel frattempo resta
        chunks: Dict[int, List[PhotoItem]] = {}
        for p, (_, page) in zip(photos, places):
            chunks.setdefault(page, []).append(p)
        self._place_in_pages(chunks)

    def _relayout_keep(self, *_):
        """Ridispone tutte le pagine (ognuna con le sue impostazioni)."""
        if self._restoring:
            return
        if self.get_canvas_photos():
            self.apply_auto_layout()
            self._schedule_commit()

    def _relayout_pages(self, pages):
        """Ridispone solo queste pagine (con il loro gruppo «a cavallo»)."""
        if self._restoring or not self.get_canvas_photos():
            return
        self.apply_auto_layout(pages=pages)
        self._schedule_commit()

    def _layout_photos(self) -> List[PhotoItem]:
        """Foto ordinate dalla disposizione automatica: tutte tranne quelle libere e quelle delle pagine bloccate."""
        return [p for p in self.get_canvas_photos() if not p.free and not p.page_locked]

    def _photo_page(self, p: PhotoItem) -> int:
        """Pagina di una foto: quella in cui si trova (fuori dalla tela, la più vicina)."""
        return max(0, min(self.scene.num_frames - 1, self._page_of(p)))

    def _layout_page_map(self, photos: Optional[List[PhotoItem]] = None) -> Dict[int, List[PhotoItem]]:
        """Foto ordinate di ogni pagina, {pagina: foto nell'ordine della disposizione}."""
        out: Dict[int, List[PhotoItem]] = {}
        for p in (self._layout_photos() if photos is None else photos):
            out.setdefault(self._photo_page(p), []).append(p)
        return out

    def _page_photo_counts_snapshot(self) -> List[Optional[int]]:
        """Quante foto ordinate ha ogni pagina (salvato nel progetto, per chi lo riapre altrove)."""
        if self._canvas_mode() or not self.get_canvas_photos():
            return []
        by_page = self._layout_page_map()
        counts = [None if self.scene.page_locked(k) else len(by_page.get(k, []))
                  for k in range(self.scene.num_frames)]
        while counts and counts[-1] is None:
            counts.pop()
        return counts

    def apply_auto_layout(self, mode: Optional[str] = None, pages=None):
        """
        Ridispone le foto: ognuna resta nella pagina in cui si trova, e ogni pagina usa le sue impostazioni.
        `mode`: disposizione comune a tutte le pagine (None = quella di adesso).
        `pages`: solo queste pagine, con il loro gruppo «a cavallo» (None = tutte).
        """
        if mode is not None:
            self.current_layout_mode = mode
            if mode not in self.CROSS_PAGE_MODES:
                self.page_default_mode = mode
        photos = self._layout_photos()
        if not photos:
            return
        cross = self._canvas_mode()
        if cross:
            pages = None  # «A cavallo» e «Scala» attraversano tutte le pagine
        by_page = {} if cross else self._layout_page_map(photos)
        wanted = None if pages is None else set(pages)
        groups = [g for g in self.scene.seam_groups() if not self.scene.page_locked(g[0])
                  and (wanted is None or any(g[0] <= f <= g[1] for f in wanted))]
        todo = photos if cross else [p for a, b in groups for f in range(a, b + 1) for p in by_page.get(f, [])]

        # Il bordo bianco "Polaroid" aggiunto in automatico (progetti vecchi) e le cornici Polaroid e
        # Pellicola si tolgono: le rimettono quelle disposizioni dove servono
        for p in todo:
            if p.auto_border:
                p.border_width = 0.0
                p.auto_border = False
                p.update()
            if p.frame:
                p.frame = ""
                p.update()

        if cross == "scrl_seam":
            if self.scene.num_frames < 2 and self.project_type != "reel":
                # "A cavallo" richiede almeno 2 pagine: le aggiunge e ricorda quante ce n'erano prima
                # (non in un reel, che ha una pagina sola)
                frames = max(2, math.ceil(len(photos) / 4))
                self._seam_added_frames = (self.scene.num_frames, frames)
                self._set_frames_silently(frames)
                self.statusBar().showMessage(
                    f"«A cavallo» ha bisogno di più pagine: ne ho impostate {frames}. "
                    "Tornando alle pagine separate torni al formato di prima.", 8000)
        elif self._seam_added_frames is not None:
            # Si lascia "A cavallo": ripristina il numero di pagine originale, se non è stato cambiato a mano
            # (e se non toglie pagine bloccate)
            before, added = self._seam_added_frames
            self._seam_added_frames = None
            if self.scene.num_frames == added and not any(self.scene.page_locked(k) for k in range(before, added)):
                self._set_frames_silently(before)
                by_page = self._layout_page_map(photos)  # Le foto delle pagine tolte vanno nell'ultima
                groups = [g for g in self.scene.seam_groups() if not self.scene.page_locked(g[0])]
                self.statusBar().showMessage(f"Formato ripristinato: {before} pagina" if before == 1
                                             else f"Formato ripristinato: {before} pagine", 5000)
        fw = self.scene.frame_w
        if cross:
            # Tutta la tela continua, saltando le pagine bloccate
            gap, margin = float(self.layout_gap), float(self.layout_margin)
            for (a, b), chunk in self._free_stretches(photos):
                area = self._safe_rect(self._pages_rect(a, b).adjusted(margin, margin, -margin, -margin))
                seams = [k * fw for k in range(a + 1, b + 1)]
                if cross == "stair":
                    self._layout_stair(chunk, area, seams)
                else:
                    self._layout_seam(chunk, area, gap, seams)
        else:
            for a, b in groups:
                if b > a:
                    # Pagine unite «a cavallo»: ognuna tiene la sua disposizione, si sposta solo il confine
                    self._layout_joined({f: by_page[f] for f in range(a, b + 1) if by_page.get(f)}, a, b)
                elif by_page.get(a):
                    self._layout_page(by_page[a], a)
            # L'ordine delle foto segue le pagine: la prima foto di ogni pagina è la sua prima
            ordered = sorted(photos, key=lambda p: (self._photo_page(p), p.layout_index, p.uid))
            for i, p in enumerate(ordered):
                p.layout_index = i
        self.scene.update()
        self._sync_inspector_from_item(self._get_primary_selected())

    def _place_in_pages(self, chunks: Dict[int, List[PhotoItem]]):
        """
        Porta le foto nelle pagine indicate, {pagina: foto}, in fondo alle foto che ci sono già (la
        disposizione poi le mette al loro posto).
        """
        fw, fh = self.scene.frame_w, self.scene.frame_h
        index = max([p.layout_index for p in self.get_canvas_photos()], default=0) + 1
        for page in sorted(chunks):
            for p in chunks[page]:
                p.setRotation(0.0)
                p.setPos((page + 0.5) * fw - p.cell_w / 2.0, fh / 2.0 - p.cell_h / 2.0)
                p.layout_index = index
                index += 1

    def _add_photos_to_pages(self, new: List[PhotoItem], page: Optional[int] = None) -> Optional[int]:
        """
        Foto appena messe sulla tela: nella pagina `page`, altrimenti nella pagina corrente; su una tela
        senza altre foto si dividono tra tutte le pagine. Ritorna la pagina usata (None se divise).
        """
        new = [p for p in new if not p.free]
        if not new:
            return None
        if self._canvas_mode():
            self.apply_auto_layout()
            return None
        others = [p for p in self._layout_photos() if p not in new]
        if page is None and not others and self.scene.num_frames > 1:
            self._distribute(new, 0)
            return None
        k = self._current_page() if page is None else max(0, min(self.scene.num_frames - 1, page))
        if self.scene.page_locked(k):
            free = [f for f in range(self.scene.num_frames) if not self.scene.page_locked(f)]
            if free:
                k = min(free, key=lambda f: abs(f - k))
            else:
                self._set_frames_silently(self.scene.num_frames + 1)
                k = self.scene.num_frames - 1
            self.statusBar().showMessage(f"La pagina scelta è bloccata: le foto sono andate nella pagina {k + 1}",
                                         6000)
        self._place_in_pages({k: new})
        self.apply_auto_layout(pages=[k])
        return k

    def _distribute(self, photos: List[PhotoItem], per_page: int):
        """
        Divide le foto tra le pagine non bloccate, nell'ordine: `per_page` foto per pagina (le pagine si
        calcolano da sole) oppure, con 0, in parti uguali tra le pagine che ci sono. La copertina ne ha una.
        """
        if per_page > 0:
            needed = len(self._page_photo_counts(len(photos), per_page))
            # Restano anche le pagine con testi, forme, foto libere o bloccate
            keep = [self._page_of(t) + 1 for t in self.get_canvas_texts() + self.get_canvas_shapes()]
            keep += [self._page_of(p) + 1 for p in self.get_canvas_photos() if p.free or p.page_locked]
            keep += [k + 1 for k in range(self.scene.num_frames) if self.scene.page_locked(k)]
            frames = max([1, needed] + [p for p in keep if p <= self.spin_frames.maximum()])
            if frames != self.scene.num_frames:
                self._set_frames_silently(frames)
        counts = self._page_photo_counts(len(photos), per_page)
        if len(counts) > self.scene.num_frames:
            # Tutte le pagine bloccate o piene: le foto in più vanno in una pagina nuova
            self._set_frames_silently(len(counts))
        chunks, start = {}, 0
        for page, count in enumerate(counts):
            if count:
                chunks[page] = photos[start:start + count]
            start += count
        self._place_in_pages(chunks)
        self.apply_auto_layout()

    def redistribute_photos(self):
        """Tutto il progetto → Ridistribuisci: tutte le foto ordinate, di nuovo divise tra le pagine."""
        photos = sorted(self._layout_photos(), key=lambda p: (self._photo_page(p), p.layout_index, p.uid))
        if not photos:
            self.statusBar().showMessage("Non ci sono foto da dividere tra le pagine", 4000)
            return
        if self._canvas_mode():
            self.statusBar().showMessage("Con «A cavallo» o «Scala» le foto attraversano già tutte le pagine", 5000)
            return
        per_page = self.spin_per_page.value()
        self._distribute(photos, per_page)
        n = self.scene.num_frames
        self.statusBar().showMessage(f"Foto ridistribuite: {per_page} per pagina, {n} pagine" if per_page else
                                     f"Foto ridistribuite in parti uguali tra le {n} pagine", 5000)
        self._schedule_commit()

    def _clear_page(self, k: Optional[int] = None):
        """Svuota pagina: toglie foto, testi e forme della pagina corrente (Ctrl+Z li riporta)."""
        k = self._current_page() if k is None else k
        if self.scene.page_locked(k):
            self.statusBar().showMessage(f"La pagina {k + 1} è bloccata: sbloccala prima", 5000)
            return
        everything = {id(it): it for it in self._all_elements() + self.get_canvas_captions()}
        inside = [it for it in everything.values() if self._page_of(it) == k and not it.page_locked]
        if not inside:
            self.statusBar().showMessage(f"La pagina {k + 1} è già vuota", 3000)
            return
        for it in inside:
            self.scene.removeItem(it)
        self._update_canvas_count()
        self.statusBar().showMessage(f"Pagina {k + 1} svuotata (Ctrl+Z per annullare)", 4000)
        self._schedule_commit()

    # ================= ALGORITMI DI LAYOUT E RIORGANIZZAZIONE =================
    def _place_cover(self, p: PhotoItem, page: int):
        """La foto di copertina: tutta la pagina, senza margini."""
        self._place(p, float(page * self.scene.frame_w), 0.0, float(self.scene.frame_w), float(self.scene.frame_h))

    def _page_area(self, k: int) -> QRectF:
        """Parte della pagina k occupata dalle foto: tutta tranne il margine (la copertina non ne ha)."""
        s = self._page_settings(k)
        rect = self._pages_rect(k, k)
        if s["mode"] == "cover":
            return rect
        margin = float(s["margin"])
        return self._safe_rect(rect.adjusted(margin, margin, -margin, -margin))

    def _layout_page(self, photos: List[PhotoItem], k: int):
        """Dispone le foto della pagina k con le sue impostazioni."""
        s = self._page_settings(k)
        area = self._page_area(k)
        if s["mode"] == "cover":
            if len(photos) == 1:
                self._place_cover(photos[0], k)
            else:
                self._layout_grid(photos, area, 0.0)  # Più foto: a tutta pagina, senza spazi
            return
        # Ogni pagina ha il suo caso: rifarne una non cambia le altre
        page_rng = random.Random(f"{s['seed'] if s['seed'] is not None else self._layout_seed}-{k}")
        self._layout_in_rect(s["mode"], photos, area, float(s["gap"]), page_rng, s["style"])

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
            free = k < n and not self.scene.page_locked(k)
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

    def _page_photo_counts(self, n: int, per_page: int) -> List[int]:
        """
        Quante foto vanno in ogni pagina per dividerne n (Ridistribuisci): `per_page` per pagina
        oppure, con 0, in parti uguali tra le pagine che ci sono. Le pagine bloccate non ne ricevono,
        una copertina ne ha una.
        """
        def fixed_at(i: int) -> Optional[int]:
            if self.scene.page_locked(i):
                return 0  # Pagina bloccata: le sue foto restano com'erano, non ne riceve altre
            if self._page_settings(i)["mode"] == "cover":
                return 1
            return None

        def put_extra(counts: List[int], extra: int):
            # Le foto in più vanno nell'ultima pagina non bloccata, altrimenti in una pagina nuova
            free = [i for i in range(len(counts)) if not self.scene.page_locked(i)]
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

    def _set_frames_silently(self, frames: int):
        """Cambia il numero di pagine senza far scattare un secondo relayout (mai oltre il massimo: un reel ne ha una)."""
        frames = max(1, min(frames, self.spin_frames.maximum()))
        self.spin_frames.blockSignals(True)
        self.spin_frames.setValue(frames)
        self.spin_frames.blockSignals(False)
        self.scene.num_frames = frames
        self.scene.active_page = min(self.scene.active_page, frames - 1)
        self.scene.update_canvas_rect()
        self.fit_canvas_in_view()
        self._sync_page_panel()  # «Pagina 1 di 4», le frecce e «Applica a tutte» seguono il numero di pagine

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
            if min(heights) <= 0:
                continue  # Troppe foto in una riga: solo gli spazi sono più larghi della pagina
            score = abs(math.log((sum(heights) + gap * (r - 1)) / h_avail))
            if best is None or score < best[0]:
                best = (score, rows, heights)
        if best is None:
            self._layout_grid(photos, area, gap)
            return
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

    # ---------- Pagine unite «a cavallo» ----------
    def _layout_joined(self, by_page: Dict[int, List[PhotoItem]], a: int, b: int):
        """
        Pagine a–b unite, {pagina: foto}: ognuna tiene le sue foto e la sua disposizione, e si sposta solo il
        confine tra le due, così le foto sul bordo passano nella pagina accanto. Restano per la parte più
        grande nella loro: la pagina di ogni foto non cambia quando si ridispone. Un video non passa mai.
        Accanto a una pagina vuota il confine resta dov'è; se però le foto sono tutte in una pagina sola si
        stendono su tutto il gruppo.
        """
        if not by_page:
            return
        if len(by_page) == 1:
            page, photos = next(iter(by_page.items()))
            if len(photos) == 1:
                margin = self._page_area(page).y()
                area = self._safe_rect(self._pages_rect(a, b).adjusted(margin, margin, -margin, -margin))
                self._place(photos[0], area.x(), area.y(), area.width(), area.height())
                return
            base, extra = divmod(len(photos), b - a + 1)
            by_page, start = {}, 0
            for f in range(a, b + 1):
                count = base + (1 if f - a < extra else 0)
                if count:
                    by_page[f] = photos[start:start + count]
                start += count
        fw = float(self.scene.frame_w)
        cells = {}
        for f, photos in by_page.items():
            self._layout_page(photos, f)
            cells[f] = [(p.x(), p.y(), p.cell_w, p.cell_h) for p in photos]

        # Spostamento di ogni confine, {pagina prima: quanto}: verso destra passano le foto di quella pagina,
        # verso sinistra quelle della pagina dopo
        shifts: Dict[int, float] = {}
        for f in range(a, b):
            if f not in by_page or f + 1 not in by_page:
                continue
            seam = (f + 1) * fw
            half = self._seam_gap(f) / 2.0
            shifts[f] = 0.0
            for side, page in ((1.0, f), (-1.0, f + 1)):
                # Quanto si può spostare senza che una foto finisca con il centro nell'altra pagina
                spots = self._joined_spots(by_page, cells, shifts, page)
                near = min(side * (seam - x - w / 2.0) for x, _y, w, _h in spots)
                shift = min(fw * self.SEAM_KEEP, 0.8 * near)
                if shift <= half + 1.0:
                    continue  # Foto troppo strette
                trial = {**shifts, f: side * shift}
                if self._joined_fits(by_page[page], self._joined_spots(by_page, cells, trial, page), page):
                    shifts = trial
                    break

        # I confini di una pagina si influenzano: dove qualcosa non torna si riavvicinano alla giunzione
        turn = 0
        while True:
            spots = {f: self._joined_spots(by_page, cells, shifts, f) for f in by_page}
            wrong = [f for f in by_page if not self._joined_fits(by_page[f], spots[f], f)]
            near_wrong = {k for f in wrong for k in (f - 1, f) if shifts.get(k)}
            if not near_wrong:
                break
            for k in near_wrong:
                shifts[k] = shifts[k] / 2.0 if turn < 3 else 0.0
            turn += 1
        for f, photos in by_page.items():
            for p, (x, y, w, h) in zip(photos, spots[f]):
                self._place(p, x, y, w, h, p.rotation())

    def _seam_gap(self, k: int) -> float:
        """Spazio tra le foto delle pagine unite k e k+1 (una copertina non ha spazi)."""
        used = [self._page_settings(f) for f in (k, k + 1)]
        return max(0.0 if s["mode"] == "cover" else float(s["gap"]) for s in used)

    def _joined_spots(self, by_page: Dict[int, List[PhotoItem]], cells: Dict[int, List[tuple]],
                      shifts: Dict[int, float], k: int) -> List[Tuple[float, float, float, float]]:
        """
        Posti (x, y, larghezza, altezza) delle foto della pagina k, con i confini spostati di `shifts`: quelli
        della sua disposizione (`cells`) allargati o stretti in orizzontale, con gli stessi spazi.
        """
        fw = float(self.scene.frame_w)
        s = self._page_settings(k)
        area = self._page_area(k)
        x0, x1 = area.x(), area.right()
        left = x0 if k - 1 not in shifts else k * fw + shifts[k - 1] + self._seam_gap(k - 1) / 2.0
        right = x1 if k not in shifts else (k + 1) * fw + shifts[k] - self._seam_gap(k) / 2.0
        out = []
        if s["mode"] == "scatter":
            # Polaroid: si spostano senza deformarsi (se la pagina si stringe rimpiccioliscono)
            q = max(1.0, right - left) / (x1 - x0)
            size = min(1.0, q)
            for x, y, w, h in cells[k]:
                nw, nh = w * size, h * size
                out.append((left + (x + w / 2.0 - x0) * q - nw / 2.0, y + (h - nh) / 2.0, nw, nh))
            return out
        # Spazio tra una foto e l'altra della riga: nessuno nella copertina e lungo una striscia di pellicola
        strip = any(p.frame == "film" for p in by_page[k])
        gap = 0.0 if s["mode"] == "cover" or strip else float(s["gap"])
        q = max(1.0, right - left + gap) / (x1 - x0 + gap)
        for x, y, w, h in cells[k]:
            out.append((left + (x - x0) * q, y, max(PhotoItem.MIN_CELL, (w + gap) * q - gap), h))
        return out

    def _joined_fits(self, photos: List[PhotoItem], spots: List[Tuple[float, float, float, float]], k: int) -> bool:
        """I posti vanno bene per la pagina k: ogni foto ha il centro nella pagina e nessun video ne esce."""
        fw = float(self.scene.frame_w)
        lo, hi = k * fw, (k + 1) * fw
        for p, (x, _y, w, h) in zip(photos, spots):
            center = x + w / 2.0
            if not lo + 1.0 <= center <= hi - 1.0:
                return False
            if isinstance(p, VideoItem):
                angle = math.radians(p.rotation())
                half = (w * abs(math.cos(angle)) + h * abs(math.sin(angle))) / 2.0
                if center - half < lo - 0.5 or center + half > hi + 0.5:
                    return False
        return True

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
        """
        Rimescola l'ordine delle foto della pagina corrente mantenendo esattamente le posizioni e le
        dimensioni (con «A cavallo» o «Scala», di tutta la tela). Le pagine unite «a cavallo» si rimescolano
        insieme, ma ogni foto resta nella sua pagina.
        """
        if self._canvas_mode():
            sets = [self._layout_photos()]
        else:
            a, b = self._page_group(self._current_page())
            by_page = self._layout_page_map()
            sets = [by_page.get(f, []) for f in range(a, b + 1)]
        sets = [photos for photos in sets if len(photos) >= 2]
        if not sets:
            self.statusBar().showMessage("Nella pagina ci sono meno di due foto da rimescolare", 4000)
            return
        for photos in sets:
            slots = [self._slot(p) for p in photos]
            shuffled = slots[:]
            while shuffled == slots:  # Garantisce che qualcosa cambi davvero
                random.shuffle(shuffled)
            for p, slot in zip(photos, shuffled):
                self._apply_slot(p, slot)
        self.scene.update()
        self._schedule_commit()

    # ---------- Foto spostate da una pagina all'altra ----------
    def _move_photos_to_page(self, photos: List[PhotoItem], target: int, quiet: bool = False) -> bool:
        """
        Mette le foto nella pagina `target` (in fondo alle sue foto) e ridispone solo le pagine toccate.
        """
        if self._canvas_mode() or not (0 <= target < self.scene.num_frames):
            return False
        if self.scene.page_locked(target):
            self.statusBar().showMessage(f"La pagina {target + 1} è bloccata: sbloccala prima", 5000)
            return False
        movers = [p for p in photos if not p.free and not p.page_locked and self._photo_page(p) != target]
        if not movers:
            return False
        sources = {self._photo_page(p) for p in movers}
        self._place_in_pages({target: movers})
        self.apply_auto_layout(pages=sources | {target})
        if not quiet:
            self.statusBar().showMessage(
                (f"Foto spostata nella pagina {target + 1}" if len(movers) == 1
                 else f"{len(movers)} foto spostate nella pagina {target + 1}"), 4000)
            self._schedule_commit()
        return True

    def _on_photo_dropped(self, item: PhotoItem):
        """Foto trascinata e rilasciata su un'altra pagina: passa a quella pagina e ci resta."""
        dragged = [p for p in self._selected_photos() if not p.free] or ([item] if not item.free else [])
        if not dragged or self._canvas_mode():
            return
        n = self.scene.num_frames
        origin = self.scene.press_pages  # Pagina di ogni foto quando è cominciato il trascinamento
        sources, targets = set(), set()
        back: Dict[int, List[PhotoItem]] = {}
        locked_hit, moved = 0, 0
        for p in dragged:
            page = self._page_of(p)
            old = origin.get(id(p), page)
            if not (0 <= page < n) or not (0 <= old < n):
                continue  # Lasciata fuori dalla tela: resta dov'è
            if self._page_group(page) == self._page_group(old):
                continue  # Stessa pagina (o stesso gruppo «a cavallo»): la foto resta dove l'hai messa
            if self.scene.page_locked(page):
                back.setdefault(old, []).append(p)  # Su una pagina bloccata non entra niente: torna indietro
                locked_hit = page
                continue
            sources.add(old)
            targets.add(page)
            moved += 1
            p.layout_index = max(q.layout_index for q in self.get_canvas_photos()) + 1  # In fondo alla pagina
        if back:
            self._place_in_pages(back)
            sources |= set(back)
        if not (sources or targets):
            return
        self.apply_auto_layout(pages=sources | targets)
        if back:
            self.statusBar().showMessage(f"La pagina {locked_hit + 1} è bloccata: sbloccala prima", 5000)
        elif len(targets) == 1:
            t = next(iter(targets))
            self.statusBar().showMessage(f"Foto spostata nella pagina {t + 1}" if moved == 1
                                         else f"{moved} foto spostate nella pagina {t + 1}", 4000)
        self._schedule_commit()

    def _toggle_free_selected(self):
        """Foto libera ↔ foto nella disposizione, per le foto selezionate."""
        photos = self._selected_photos()
        if not photos:
            return
        make_free = not all(p.free for p in photos)
        pages = {self._photo_page(p) for p in photos}
        for p in photos:
            p.set_free(make_free)
            if make_free:
                p.setZValue(self._max_z() + 1.0)  # Davanti alle foto ordinate
        self._relayout_pages(pages)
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
