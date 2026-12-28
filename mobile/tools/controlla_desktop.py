"""
Controlli automatici sul desktop (che non ha prove sue) e sui dati di riferimento del mobile.

Uso, dalla root della repo e con l'ambiente Python del desktop:

    .venv/Scripts/python.exe mobile/tools/controlla_desktop.py                 # tutto, circa un minuto
    .venv/Scripts/python.exe mobile/tools/controlla_desktop.py --parti stati chiavi

Non scrive niente nella repo e non tocca le impostazioni vere (stesso isolamento di `genera_riferimenti.py`).
Le parti girano insieme, ognuna in un processo:

- `stati`: ogni campo di `get_state()` / `_snapshot()` torna uguale dopo `set_state()` / `_restore_snapshot()`, e un
  progetto senza quel campo si apre ancora (tranne i campi di STORICI, che ci sono dalla 1.0.0).
- `chiavi`: campi salvati dal desktop che il motore mobile non nomina, o che mancano nei progetti di riferimento.
- `comandi-1`, `comandi-2`: prova azioni, pulsanti, cursori e caselle della finestra; se cambiano il progetto devono lasciare un
  passo di Annulla (`_schedule_commit()`).
- `disposizioni-1`, `disposizioni-2`, `pagine`, `selezione`, `formule`: rifà i dati di riferimento in memoria e li confronta con quelli
  della repo. Una differenza vuol dire che il desktop è cambiato: i riferimenti vanno rigenerati e il motore riprovato.

Cosa NON vede: gesti sulla tela (trascinamenti), finestre di dialogo, attributi mai messi in `get_state()`,
le immagini campione. Esce con 1 se c'è almeno un problema, 2 se una parte non è finita.
"""
import argparse
import ast
import copy
import glob
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import genera_riferimenti as g  # noqa: E402  (imposta offscreen e il percorso della repo)

RIFERIMENTI = g.USCITA_PREDEFINITA
REGISTRO = os.path.join(g.ROOT, "docs", "differenze-desktop-mobile.md")
MOTORE = os.path.join(g.ROOT, "mobile", "packages", "scrl_engine", "lib")
PARTI = ["stati", "chiavi", "comandi-1", "comandi-2", "disposizioni-1", "disposizioni-2",
         "pagine", "selezione", "formule"]

# Campi letti senza valore predefinito: ci sono in tutti i progetti dalla 1.0.0. L'elenco NON deve crescere.
STORICI = {
    "foto": {"uid", "path", "x", "y", "w", "h", "rotation", "z", "layout_index", "inner_zoom", "pan_x", "pan_y",
             "border_radius", "border_width", "border_color"},
    "testo": {"uid", "x", "y"},
    "forma": {"uid", "x", "y"},
    "tela": {"ratio_index", "custom_w", "custom_h", "frame_w", "frame_h", "num_frames", "bg_color", "layout_mode",
             "layout_seed"},
    "file": {"canvas", "items"},
}
STORICI["video"] = STORICI["foto"]
STORICI["sottotitoli"] = STORICI["testo"]

# Valori di prova diversi dal predefinito, per i campi che non accettano un valore qualsiasi
ESEMPI = {
    "crop": [0.1, 0.05, 0.8, 0.9], "stretch": 1.4, "frame": "polaroid", "fit_mode": "contain", "opacity": 60,
    "cutout": [[0.1, 0.1], [0.9, 0.2], [0.5, 0.9]], "cutout_soft": 40,
    "saved_cell": {"x": 1.0, "y": 2.0, "w": 300.0, "h": 200.0},
    "trim_start": 0.5, "trim_end": 3.0, "poster": 1.0,
    "align": "left", "stroke_style": "dash", "font": "Courier New",
    "phrases": [{"start": 0.5, "end": 1.5, "text": "Una frase", "tr": "A phrase"}],
}
ESEMPI_TELA = {
    "ratio_index": 2, "num_frames": 4, "gap": 33, "margin": 44, "layout_mode": "scrl_seam", "page_mode": "mosaic",
    "mosaic_style": "left", "film_style": "vertical", "tree_style": "golden", "bg_mode": "gradient",
    "bg_direction": "diagonal", "bg_blur_path": "sfondo.png", "page_number_format": "of", "page_number_pos": "tl",
    "overlay_style": "light", "swipe_pos": "cr", "project_type": "reel", "bg_dim": 30, "bg_blur_amount": 20,
    "polaroid_shadow": 30, "polaroid_depth": 20,
    "page_layouts": [{"mode": "mosaic", "style": "left", "gap": 5, "margin": 6, "shadow": 0, "depth": 0, "seed": 9}],
    "page_seams": [True], "page_locks": [None, True], "page_notes": ["Un appunto", None],
    "page_bgs": [{"mode": "solid", "color": "#FF102030"}],
}
# Costanti o ricavati da altro: `page_counts` viene da dove stanno le foto
TELA_FISSI = {"page_counts", "per_frame", "per_page", "cover_page"}


class Esito:
    """Quello che trova una parte: problemi, cose da sapere, una riga di riassunto."""

    def __init__(self):
        self.problemi, self.info, self.riassunto = [], [], ""

    def problema(self, dove: str, testo: str):
        self.problemi.append(f"{dove}: {testo}")


# ================= CONFRONTI =================
def uguali(a, b, tol=0.001) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return a == b or (a.startswith("#") and a.lower() == b.lower())  # Colori: maiuscole o minuscole
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= tol
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(uguali(a[k], b[k], tol) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(uguali(x, y, tol) for x, y in zip(a, b))
    return a == b


def diversi(a, b, dove="") -> list:
    """Percorsi dei valori diversi, con prima e dopo."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(a.keys() | b.keys(), key=str):
            if k not in a or k not in b:
                out.append((f"{dove}/{k}", "manca" if k not in a else a[k], "manca" if k not in b else b[k]))
            else:
                out += diversi(a[k], b[k], f"{dove}/{k}")
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for x, y in zip(a, b) for d in diversi(x, y, dove + "[]")]
    return [] if uguali(a, b) else [(dove, a, b)]


def breve(v) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 60 else s[:57] + "…"


def posizione(testo: str, *file) -> str:
    """`file:riga` della prima riga che contiene il testo (per arrivarci con un clic)."""
    for rel in file:
        with open(os.path.join(g.ROOT, rel), encoding="utf-8") as f:
            for n, riga in enumerate(f, 1):
                if testo in riga:
                    return f"{rel}:{n}"
    return file[0]


# ================= PREPARAZIONE =================
def prepara_finestra(tmp: str):
    g.isola_finestra(tmp)
    foto = g.crea_foto(tmp)
    win = g.MainWindow()
    _caricate, errori = win._load_into_library(foto, "Foto di prova")  # Prima si caricano, o avrebbero misura zero
    if errori:
        raise SystemExit(f"Foto di prova non caricate: {errori}")
    for t in (win._autosave_timer, win._project_autosave_timer):
        t.stop()
    win._schedule_project_autosave = lambda *a: None
    return win, foto


# ================= STATI E PROGETTI VECCHI =================
FILE_STATO = {
    "foto": ("scrollr/canvas/photo_item.py",),
    "video": ("scrollr/canvas/video_item.py", "scrollr/canvas/photo_item.py"),
    "testo": ("scrollr/canvas/text_item.py",),
    "forma": ("scrollr/canvas/shape_item.py",),
    "sottotitoli": ("scrollr/canvas/caption_item.py", "scrollr/canvas/text_item.py"),
}


def altro_valore(k: str, v, esempi: dict):
    """Un valore diverso da v, oppure None se per questo campo serve un esempio scritto a mano."""
    if k in esempi:
        return copy.deepcopy(esempi[k])
    if isinstance(v, bool):
        return not v
    if isinstance(v, (int, float)):
        return v + 3
    if isinstance(v, str) and re.fullmatch(r"#[0-9A-Fa-f]{8}", v):
        return "#FF123456" if v.upper() != "#FF123456" else "#FF654321"
    if isinstance(v, str):
        return v + "x"
    if isinstance(v, dict) and v and all(isinstance(x, (bool, int, float)) for x in v.values()):
        return {q: altro_valore(q, x, {}) for q, x in v.items()}
    return None


def parte_stati(esito: Esito, tmp: str):
    win, foto = prepara_finestra(tmp)
    video = g.crea_video(tmp)
    crea = {
        "foto": lambda: win._spawn_photo_item(foto[0]),
        "video": lambda: win._spawn_photo_item(video),
        "testo": win._spawn_text_item,
        "forma": win._spawn_shape_item,
        "sottotitoli": lambda: win._spawn_caption_item(1),
    }
    campi = 0
    for tipo, nuovo in crea.items():
        base = nuovo().get_state()
        fissi = {"uid", "path"} | ({"kind"} if tipo != "forma" else set())
        if tipo == "sottotitoli":
            fissi.add("text")  # Le frasi stanno in `phrases`
        if tipo == "video":
            fissi |= {"cutout", "cutout_soft"}  # Niente sagoma sui video
        esempi = dict(ESEMPI, kind="ellipse")
        pieno = dict(base)
        for k, v in base.items():
            if k in fissi:
                continue
            w = altro_valore(k, v, esempi)
            dove = posizione(f'"{k}"', *FILE_STATO[tipo])
            if w is None or uguali(w, v):
                esito.problema(dove, f"{tipo}.{k} non è provato: serve un valore in ESEMPI di controlla_desktop.py")
                continue
            pieno[k] = w
            campi += 1
        item = nuovo()
        item.set_state(copy.deepcopy(pieno))
        letto = item.get_state()
        for k in base:
            if k not in fissi and not uguali(letto.get(k), pieno[k]):
                esito.problema(posizione(f'"{k}"', *FILE_STATO[tipo]),
                               f"{tipo}.{k} non torna dopo set_state(): messo {breve(pieno[k])}, "
                               f"letto {breve(letto.get(k))}")
        for k in base:  # Progetto di prima di questo campo
            senza = {q: v for q, v in base.items() if q != k}
            try:
                nuovo().set_state(copy.deepcopy(senza))
            except Exception as e:
                if k not in STORICI[tipo]:
                    esito.problema(posizione(f's["{k}"]', *FILE_STATO[tipo]),
                                   f"{tipo}.{k} senza valore predefinito: un progetto vecchio non si apre "
                                   f"({type(e).__name__})")

    # Tela: un campo alla volta, su una tela di tre pagine
    storia = "scrollr/window/history.py"
    ESEMPI_TELA["bg_blur_path"] = foto[1]
    g.tela_iniziale(win, foto, g.tela(0, None, 3, "grid"), 0)
    snap = win._snapshot()
    tela = snap["canvas"]
    for k in sorted(set(tela) | {"page_notes"}):
        if k in TELA_FISSI:
            continue
        w = altro_valore(k, tela.get(k), ESEMPI_TELA)
        if w is None or uguali(w, tela.get(k)):
            esito.problema(posizione(f'"{k}"', storia),
                           f"tela.{k} non è provato: serve un valore in ESEMPI_TELA di controlla_desktop.py")
            continue
        prova = copy.deepcopy(snap)
        prova["canvas"][k] = w
        win._restore_snapshot(copy.deepcopy(prova))
        letto = win._snapshot()["canvas"].get(k)
        campi += 1
        if not uguali(letto, w):
            esito.problema(posizione(f'"{k}"', storia), f"tela.{k} non torna dopo _restore_snapshot(): messo {breve(w)}, "
                                                        f"letto {breve(letto)}")
    for k in tela:
        senza = copy.deepcopy(snap)
        del senza["canvas"][k]
        try:
            win._restore_snapshot(senza)
        except Exception as e:
            if k not in STORICI["tela"]:
                esito.problema(posizione(f'c["{k}"]', storia),
                               f"tela.{k} senza valore predefinito: un progetto vecchio non si apre ({type(e).__name__})")
    win._restore_snapshot(copy.deepcopy(snap))

    # File: ogni sezione, compresa la cartella collegata
    win.library_folder = tmp
    dati = json.loads(json.dumps(win._project_data(win._snapshot(), tmp)))
    if win._parse_project(copy.deepcopy(dati), tmp)["folder"] != tmp:
        esito.problema(posizione("library_folder", "scrollr/window/project.py"), "la cartella collegata non si rilegge")
    for k in dati:
        senza = {q: copy.deepcopy(v) for q, v in dati.items() if q != k}
        try:
            win._parse_project(senza, tmp)
        except Exception as e:
            if k not in STORICI["file"]:
                esito.problema(posizione("def _parse_project", "scrollr/window/project.py"),
                               f"senza «{k}» il progetto non si apre ({type(e).__name__})")
    esito.riassunto = f"{campi} campi scritti e riletti, e ognuno tolto come in un progetto vecchio"


# ================= CHIAVI: DESKTOP → MOTORE MOBILE E RIFERIMENTI =================
def chiavi_scritte() -> dict:
    """{campo: file:riga} di quello che finisce nel progetto, letto dal codice."""
    out = {}

    def raccogli(rel: str, funzioni: set):
        with open(os.path.join(g.ROOT, rel), encoding="utf-8") as f:
            albero = ast.parse(f.read())
        for fn in ast.walk(albero):
            if not isinstance(fn, ast.FunctionDef) or fn.name not in funzioni:
                continue
            for n in ast.walk(fn):
                nomi = []
                if isinstance(n, ast.Dict):
                    nomi = [k for k in n.keys if isinstance(k, ast.Constant)]
                elif isinstance(n, ast.Assign):
                    nomi = [t.slice for t in n.targets
                            if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant)]
                elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update":
                    for k in n.keywords:
                        if k.arg:
                            out.setdefault(k.arg, f"{rel}:{k.value.lineno}")
                for k in nomi:
                    if isinstance(k.value, str):
                        out.setdefault(k.value, f"{rel}:{k.lineno}")

    for percorso in sorted(glob.glob(os.path.join(g.ROOT, "scrollr", "canvas", "*_item.py"))):
        raccogli(os.path.relpath(percorso, g.ROOT).replace(os.sep, "/"), {"get_state"})
    raccogli("scrollr/window/history.py", {"_snapshot"})
    raccogli("scrollr/window/project.py", {"_project_data"})
    return out


def parte_chiavi(esito: Esito, tmp: str):
    chiavi = chiavi_scritte()
    if len(chiavi) < 80:  # Il codice ha cambiato forma: meglio dirlo che non trovare niente
        esito.problema("scrollr/window/history.py", f"trovati solo {len(chiavi)} campi: aggiornare chiavi_scritte()")
    motore = ""
    for percorso in glob.glob(os.path.join(MOTORE, "**", "*.dart"), recursive=True):
        with open(percorso, encoding="utf-8") as f:
            # I commenti non contano: nominare un campo non vuol dire leggerlo
            motore += "\n".join(r for r in f.read().splitlines() if not r.lstrip().startswith("//"))
    esempi = ""
    for percorso in glob.glob(os.path.join(RIFERIMENTI, "progetti", "*.scrlproj")):
        with open(percorso, encoding="utf-8") as f:
            esempi += f.read()
    registro = ""
    if os.path.isfile(REGISTRO):
        with open(REGISTRO, encoding="utf-8") as f:
            registro = f.read()
    for k, dove in sorted(chiavi.items()):
        nota = " (nel registro)" if f"`{k}`" in registro else ""
        if f"'{k}'" not in motore:
            esito.info.append(f"{dove}: il motore mobile non conosce «{k}»: lo conserva soltanto{nota}")
        elif f'"{k}"' not in esempi:
            esito.info.append(f"{dove}: «{k}» non compare nei progetti di riferimento{nota}")
    esito.riassunto = f"{len(chiavi)} campi del progetto confrontati con il motore mobile"


# ================= COMANDI: OGNI MODIFICA LASCIA UN PASSO DI ANNULLA =================
def neutralizza_finestre():
    """Nessuna finestra si apre, nessun file si scrive, niente rete. Le scelte di colore rispondono con un colore."""
    from PyQt6.QtGui import QColor, QDesktopServices
    from PyQt6.QtWidgets import QDialog, QFileDialog, QMenu, QMessageBox
    from scrollr.color_dialog import ColorDialog
    g.neutralizza_dialoghi()
    QDialog.exec = lambda self, *a: 0
    QMessageBox.exec = lambda self, *a: 0
    QMessageBox.about = staticmethod(lambda *a: None)
    QMenu.exec = lambda self, *a: None
    QDialog.show = QDialog.open = lambda self, *a: None
    ColorDialog.exec = lambda self, *a: int(QDialog.DialogCode.Accepted)
    ColorDialog.color = lambda self: QColor("#FF3478AB")
    ColorDialog.touched = lambda self: True
    QFileDialog.getOpenFileName = QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
    QDesktopServices.openUrl = staticmethod(lambda *a: True)
    g.MainWindow._request_latest = lambda self, manual=False: None
    g.MainWindow._write_project = lambda self, *a, **k: False
    g.MainWindow.close = lambda self: False


def parte_comandi(esito: Esito, tmp: str, meta: int):
    from PyQt6.QtGui import QAction
    from PyQt6.QtWidgets import (
        QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QPushButton, QScrollBar, QToolButton, QWidget,
    )
    neutralizza_finestre()
    errori = []
    sys.excepthook = lambda tipo, e, tb: errori.append(f"{tipo.__name__}: {e}")
    win, foto = prepara_finestra(tmp)
    video = g.crea_video(tmp)
    g.tela_iniziale(win, foto, g.tela(8, (1000, 1400), 3, "grid"), 7, testi=[(0, 80, 90)], forme=[(1, 100, 100)], libere=[5])
    v = win._spawn_photo_item(video)
    v.set_free(True)
    v.set_cell_size(400, 300)
    v.setPos(2300, 500)
    c = win._spawn_caption_item(v.uid)
    win._place_new_caption(c, v)
    c.set_phrases([{"start": 0.5, "end": 1.5, "text": "Una frase", "tr": "A phrase"}])
    base = win._snapshot()
    win._restore_snapshot(copy.deepcopy(base))
    base = win._snapshot()

    contesti = {
        "niente": lambda: [],
        "una foto": lambda: win.get_canvas_photos()[:1],
        "due foto": lambda: win.get_canvas_photos()[:2],
        "tre foto": lambda: win.get_canvas_photos()[:3],
        "testo": win.get_canvas_texts,
        "forma": win.get_canvas_shapes,
        "video": win.get_canvas_videos,
        "sottotitoli": win.get_canvas_captions,
    }
    contesti = dict(list(contesti.items())[meta::2])
    nomi = {id(o): n for n, o in vars(win).items() if isinstance(o, (QAction, QWidget))}

    def nome(o) -> str:
        testo = o.text() if hasattr(o, "text") and callable(o.text) else ""
        etichetta = (testo or o.toolTip() or "").split("\n")[0].replace("&", "").strip()
        return " ".join(x for x in (nomi.get(id(o)), f"«{etichetta}»" if etichetta else "") if x) \
            or f"{type(o).__name__} in {type(o.parent()).__name__}"

    def premi(o):
        if isinstance(o, QAction):
            o.trigger()
        elif isinstance(o, QAbstractButton):
            o.click()
        elif isinstance(o, QComboBox):
            o.setCurrentIndex((o.currentIndex() + 1) % max(1, o.count()))
            o.activated.emit(o.currentIndex())
        else:
            passo = max(1, (o.maximum() - o.minimum()) // 7)
            o.setValue(o.value() + passo if o.value() + passo <= o.maximum() else o.value() - passo)
            (o.sliderReleased if isinstance(o, QAbstractSlider) else o.editingFinished).emit()

    def azzera(contesto):
        for t in (win._commit_timer, win._custom_ratio_timer):
            t.stop()
        win._restore_snapshot(copy.deepcopy(base))
        win._history, win._history_labels, win._history_index = [base], ["Inizio"], 0
        win._pages_before_cross = None
        win.scene.clearSelection()
        for it in contesti[contesto]():
            it.setSelected(True)

    comandi = [a for a in win.findChildren(QAction) if a.menu() is None and not a.isSeparator()]
    comandi += [w for w in win.findChildren(QWidget)
                if isinstance(w, (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox))
                and not isinstance(w, QScrollBar) and hasattr(w, "value" if isinstance(
                    w, (QAbstractSlider, QAbstractSpinBox)) else "isEnabled")]
    # Un pulsante con il menu lo aprirebbe e aspetterebbe un clic: le sue voci si provano già come azioni
    comandi = [o for o in comandi if not (isinstance(o, (QPushButton, QToolButton)) and o.menu())]
    # Annulla e Ripeti spostano la cronologia: lì «nessun passo nuovo» è giusto
    comandi = [o for o in comandi if not re.search(r"annulla|ripeti|cronologia", nome(o), re.I)]
    provati, cambiano, segnalati = set(), set(), set()
    senza_passo = {}  # {campi cambiati: comandi}: una causa sola dà un problema solo
    for contesto in contesti:
        azzera(contesto)
        for o in comandi:
            chiave = nome(o)
            try:
                if (contesto, chiave) in segnalati or not o.isEnabled():
                    continue
                prima = len(errori)
                premi(o)
                provati.add(chiave)
                dopo = win._snapshot()
                if len(errori) > prima:
                    segnalati.add((contesto, chiave))
                    esito.problema(chiave, f"selezione: {contesto}: errore {errori[prima]}")
                if dopo == base:
                    if win._commit_timer.isActive() or win._custom_ratio_timer.isActive() or len(errori) > prima \
                            or len(win._selected_elements()) != len(contesti[contesto]()):
                        azzera(contesto)
                    continue
                cambiano.add(chiave)
                # Le misure personalizzate si applicano (e si registrano) poco dopo l'ultima cifra
                salvato = (win._commit_timer.isActive() or win._custom_ratio_timer.isActive()
                           or win._history[win._history_index] == dopo)
                if not salvato and not any(k == chiave for _c, k in segnalati):
                    segnalati.add((contesto, chiave))
                    campi = sorted({d[0].replace("[]", "") for d in diversi(base, dopo)})[:4]
                    senza_passo.setdefault(", ".join(campi), []).append(f"{chiave} (selezione: {contesto})")
            except RuntimeError:  # Oggetto Qt eliminato da un comando precedente
                pass
            azzera(contesto)
    for campi, quali in senza_passo.items():
        altri = f" e altri {len(quali) - 3}" if len(quali) > 3 else ""
        esito.problema(campi, f"cambia senza un passo di Annulla con {'; '.join(quali[:3])}{altri}")
    if len(cambiano) < 60:
        esito.problema("controlla_desktop.py", f"solo {len(cambiano)} comandi cambiano il progetto: la prova non sta "
                                               "premendo i comandi giusti")
    esito.riassunto = f"{len(provati)} comandi provati con {len(contesti)} selezioni diverse, {len(cambiano)} cambiano il progetto"


# ================= RIFERIMENTI =================
def righe(nome: str) -> dict:
    with open(os.path.join(RIFERIMENTI, nome), encoding="utf-8") as f:
        return {c["id"]: c for c in map(json.loads, f)}


SEZIONI = {"items": "photo", "texts": "text", "shapes": "shape", "captions": "caption"}
# Azioni delle pagine che hanno uid di foto tra gli argomenti: {azione: posizioni}
AZIONI_CON_UID = {"move_photos": (0,), "drop": (0,), "free": (0,), "swap": (0, 1)}


def senza_uid(caso) -> dict:
    """
    Gli uid sono contatori globali, uno per tipo: si rinumerano in ordine, così conta solo chi è chi.
    I riferimenti degli elementi selezionati si ordinano: Qt non ne garantisce l'ordine.
    """
    trovati = {t: set() for t in SEZIONI.values()}

    def tipo_di(k, tipo):
        return "photo" if k == "video_uid" else tipo

    def cerca(v, tipo="photo"):
        if isinstance(v, dict):
            for k, x in v.items():
                if k in ("uid", "video_uid") and isinstance(x, int):
                    trovati[tipo_di(k, tipo)].add(x)
                cerca(x, SEZIONI.get(k, tipo))
        elif isinstance(v, list):
            for x in v:
                cerca(x, tipo)

    cerca(caso)
    nuovi = {t: {u: i for i, u in enumerate(sorted(us))} for t, us in trovati.items()}

    def numero(x, tipo="photo"):
        return [numero(y, tipo) for y in x] if isinstance(x, list) else nuovi[tipo].get(x, x)

    def azione(a):
        nome, argomenti = a[0], list(a[1])
        if argomenti and isinstance(argomenti[0], list) and argomenti[0] and isinstance(argomenti[0][0], list):
            argomenti[0] = sorted([t, numero(u, t)] for t, u in argomenti[0])
        for i in AZIONI_CON_UID.get(nome, ()):
            argomenti[i] = numero(argomenti[i])
        return [nome, argomenti]

    def cambia(v, tipo="photo"):
        if isinstance(v, dict):
            return {k: numero(x, tipo_di(k, tipo)) if k in ("uid", "video_uid")
                    else [azione(a) for a in x] if k == "azioni" else cambia(x, SEZIONI.get(k, tipo))
                    for k, x in v.items()}
        return [cambia(x, tipo) for x in v] if isinstance(v, list) else v

    return cambia(caso)


def semi(v) -> list:
    if isinstance(v, dict):
        return [x for k, x in v.items() if k in ("seed", "layout_seed")] + [s for x in v.values() for s in semi(x)]
    return [s for x in v for s in semi(x)] if isinstance(v, list) else []


def confronta_casi(esito: Esito, nome: str, vecchi: dict, nuovi: dict, comando: str) -> tuple:
    """Un problema per file, con quanti casi cambiano e in quali campi. Restituisce (confrontati, saltati)."""
    cambiati, campi, saltati, esempio = 0, {}, 0, ""
    for k, nuovo in nuovi.items():
        vecchio = vecchi.get(k)
        if vecchio is None:
            continue
        a, b = senza_uid(vecchio), senza_uid(json.loads(json.dumps(nuovo)))
        if a.get("azioni") != b.get("azioni") or semi(a) != semi(b):
            saltati += 1  # Il desktop ha tirato altri numeri a caso: posizioni e ordine non si possono confrontare
            continue
        d = diversi(a, b)
        if d:
            cambiati += 1
            for x in {q[0] for q in d}:
                campi[x] = campi.get(x, 0) + 1
            esempio = esempio or f"{k} {d[0][0]}: {breve(d[0][1])} → {breve(d[0][2])}"
    mancano, tolti = len(nuovi.keys() - vecchi.keys()), len(vecchi.keys() - nuovi.keys())
    dove = f"mobile/packages/scrl_engine/test/riferimenti/{nome}"
    if cambiati:
        quali = ", ".join(sorted(campi, key=campi.get, reverse=True)[:4])
        esito.problema(dove, f"{cambiati} casi diversi dal desktop di adesso ({quali}); per esempio {esempio}. "
                             f"Rigenerare con: genera_riferimenti.py {comando}")
    if mancano or tolti:
        esito.problema(dove, f"casi nuovi non generati: {mancano}, casi non più previsti: {tolti}. "
                             f"Rigenerare con: genera_riferimenti.py {comando}")
    return len(nuovi) - saltati, saltati


def parte_disposizioni(esito: Esito, tmp: str, meta: int):
    win, foto = prepara_finestra(tmp)
    vecchi = righe("disposizioni.jsonl")
    casi = [c for c in g.casi() if g.rappresentabile(c[1])]
    nuovi = {nome: g.esegui_caso(win, foto, nome, c, n, extra) for nome, c, n, extra in casi[meta::2]}
    nomi = {c[0] for c in casi}
    # Di ogni metà si guardano i suoi casi; quelli tolti o aggiunti li conta la prima
    tenuti = {k: v for k, v in vecchi.items() if k in nuovi or (meta == 0 and k not in nomi)}
    fatti, saltati = confronta_casi(esito, "disposizioni.jsonl", tenuti, nuovi, "--solo-disposizioni")
    esito.riassunto = f"{fatti} casi di disposizione confrontati" + (f", {saltati} saltati" if saltati else "")


def parte_azioni(esito: Esito, tmp: str, pagine: bool):
    g.neutralizza_dialoghi()
    win, foto = prepara_finestra(tmp)
    if pagine:
        casi = {"pagine.jsonl": {c[0]: g.esegui_caso_pagine(win, foto, *c) for c in g.casi_pagine()}}
    else:
        # Il generatore fa la cronologia dopo le pagine: la pagina corrente rimasta dall'ultimo caso conta
        g.esegui_caso_pagine(win, foto, *g.casi_pagine()[-1])
        casi = {"cronologia.jsonl": {c["id"]: c for c in g.casi_cronologia(win, foto)},
                "selezione.jsonl": {c[0]: g.esegui_caso_selezione(win, foto, *c) for c in g.casi_selezione(win, foto)}}
    pezzi = []
    for nome, nuovi in casi.items():
        fatti, saltati = confronta_casi(esito, nome, righe(nome), nuovi, "--solo-pagine")
        pezzi.append(f"{nome[:-6]} {fatti}" + (f" (+{saltati} casuali non confrontabili)" if saltati else ""))
    esito.riassunto = "casi confrontati: " + ", ".join(pezzi)


def parte_formule(esito: Esito, tmp: str):
    win, foto = prepara_finestra(tmp)
    formule = {"casuale": g.casuale, "colore": g.colore, "geometria": g.geometria, "ritaglio": g.ritaglio,
               "strumenti_foto": g.strumenti_foto, "sagoma": g.sagoma, "sottotitoli": g.sottotitoli}
    for nome, calcola in formule.items():
        with open(os.path.join(RIFERIMENTI, f"{nome}.json"), encoding="utf-8") as f:
            d = diversi(senza_uid(json.load(f)), senza_uid(json.loads(json.dumps(calcola()))))
        if d:
            opzione = "--solo-sottotitoli" if nome == "sottotitoli" else "--senza-immagini"
            esito.problema(f"mobile/packages/scrl_engine/test/riferimenti/{nome}.json",
                           f"{len(d)} valori diversi, per esempio {d[0][0]}: {breve(d[0][1])} → {breve(d[0][2])}. "
                           f"Rigenerare con: genera_riferimenti.py {opzione}")
    _progetto, casi = g.sottotitoli_tela(win, foto, g.crea_video(tmp))
    fatti, _ = confronta_casi(esito, "sottotitoli_tela.jsonl", righe("sottotitoli_tela.jsonl"),
                              {c["id"]: c for c in casi}, "--solo-sottotitoli")
    esito.riassunto = f"{len(formule)} file di formule e {fatti} casi di sottotitoli confrontati"


# ================= AVVIO =================
def esegui_parte(parte: str, uscita: str):
    """Una parte nel suo processo. Esce senza chiudere Qt: la finestra offscreen a volte cade proprio in chiusura."""
    tmp = os.path.dirname(uscita)
    app = g.QApplication(sys.argv[:1])
    app.setOrganizationName("SCRL-controlli")
    app.setApplicationName(f"controlla_desktop_{parte}")
    vere = g.impostazioni_vere()
    random.seed(1927)
    esito = Esito()
    cartella = tempfile.mkdtemp(prefix=f"{parte}_", dir=tmp)
    if parte[-1].isdigit():
        funzione = parte_disposizioni if parte.startswith("disposizioni") else parte_comandi
        funzione(esito, cartella, int(parte[-1]) - 1)
    elif parte in ("pagine", "selezione"):
        parte_azioni(esito, cartella, parte == "pagine")
    else:
        {"stati": parte_stati, "chiavi": parte_chiavi, "formule": parte_formule}[parte](
            esito, cartella)
    if g.impostazioni_vere() != vere:
        esito.problema("QSettings", "le impostazioni vere di ScrolleR Studio sono cambiate durante la prova")
    with open(uscita, "w", encoding="utf-8") as f:
        json.dump(vars(esito), f, ensure_ascii=False)
    sys.stdout.flush()
    os._exit(0)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--parti", nargs="+", choices=PARTI, default=PARTI, metavar="PARTE", help=", ".join(PARTI))
    ap.add_argument("--interno", nargs=2, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.interno:
        esegui_parte(*args.interno)

    inizio = time.time()
    problemi = incomplete = 0
    with tempfile.TemporaryDirectory(prefix="scrl_controlli_", ignore_cleanup_errors=True) as tmp:
        lavori = []
        for parte in args.parti:
            uscita = os.path.join(tmp, f"{parte}.json")
            with open(uscita + ".log", "w", encoding="utf-8") as log:
                lavori.append((parte, uscita, subprocess.Popen(
                    [sys.executable, os.path.abspath(__file__), "--interno", parte, uscita], stdout=log, stderr=log,
                    env=dict(os.environ, PYTHONIOENCODING="utf-8"))))
        for parte, uscita, processo in lavori:
            try:
                processo.wait(timeout=max(1, 180 - (time.time() - inizio)))
            except subprocess.TimeoutExpired:
                processo.kill()
                processo.wait()
            if not os.path.isfile(uscita):
                incomplete += 1
                with open(uscita + ".log", encoding="utf-8", errors="replace") as f:
                    coda = f.read().strip().splitlines()[-6:]
                print(f"\n?? {parte}: NON FINITA (uscita {processo.returncode})\n   " + "\n   ".join(coda))
                continue
            with open(uscita, encoding="utf-8") as f:
                e = json.load(f)
            problemi += len(e["problemi"])
            print(f"\n{'!!' if e['problemi'] else 'ok'} {parte}: {e['riassunto']}")
            for p in e["problemi"]:
                print(f"   PROBLEMA · {p}")
            for i in e["info"]:
                print(f"   da sapere · {i}")
    print(f"\n{problemi} problemi" + (f", {incomplete} parti non finite" if incomplete else "")
          + f" · {time.time() - inizio:.0f} s")
    return 2 if incomplete else 1 if problemi else 0


if __name__ == "__main__":
    raise SystemExit(main())
