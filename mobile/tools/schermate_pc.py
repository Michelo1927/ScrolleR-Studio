"""
Schermate dell'app desktop da guardare, senza aprire finestre sullo schermo: le usa l'agente `ux-pc`.

    .venv/Scripts/python.exe mobile/tools/schermate_pc.py                     # tutte
    .venv/Scripts/python.exe mobile/tools/schermate_pc.py editor pannelli     # solo questi gruppi

Gruppi: `editor` (la finestra intera, 1366 × 768 come un portatile piccolo e 1920 × 1080), `pannelli` (libreria e
Proprietà per intero, anche la parte che si raggiunge scorrendo), `finestre` (le finestre di dialogo).
Le immagini vanno in `mobile/app/build/schermate-pc/` (fuori da git). Stampa l'elenco dei file e le misure: testo tagliato,
pulsanti con la sola icona e senza suggerimento. Usa la finestra vera con impostazioni temporanee, come
`controlla_desktop.py`; non legge né scrive quelle dell'utente.
Uscita: 0 fatto, 1 qualche schermata manca, 2 non è partito.
"""
import ctypes
import os
import re
import sys
import tempfile
import traceback

os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import genera_riferimenti as g  # noqa: E402  (imposta offscreen e il percorso della repo)
from PIL import Image, ImageDraw  # noqa: E402
from PyQt6.QtCore import QEventLoop, QTimer  # noqa: E402
from PyQt6.QtWidgets import (QApplication, QDialog, QLabel, QMessageBox, QPushButton,  # noqa: E402
                             QScrollArea, QToolButton, QWidget)

USCITA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "build", "schermate-pc")
GRUPPI = ["editor", "pannelli", "finestre"]
MISURE = {"piccolo": (1366, 768), "grande": (1920, 1080)}


def aspetta(ms: int = 250):
    """Un giro di eventi vero: con i soli processEvents() le eliminazioni rimandate non avverrebbero."""
    giro = QEventLoop()
    QTimer.singleShot(ms, giro.quit)
    giro.exec()


def paesaggio(cartella: str, i: int) -> str:
    """Foto finta ma credibile, chiara o scura, verticale o orizzontale."""
    w, h = (900, 1200) if i % 2 else (1200, 900)
    alto, basso = [((142, 197, 252), (253, 226, 200)), ((27, 42, 73), (224, 122, 95)), ((247, 243, 236), (191, 216, 210)),
                   ((16, 20, 24), (62, 92, 118))][i % 4]
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * y / h) for a, b in zip(alto, basso)))
    sole = w * (0.25 + 0.15 * (i % 4))
    d.ellipse([sole - 80, h * 0.2, sole + 80, h * 0.2 + 160], fill=(255, 243, 214))
    for k in range(3):
        y, verde = h * (0.6 + 0.13 * k), 150 - 40 * k
        d.polygon([(0, h), (0, y), (w * 0.3, y - h * 0.1), (w * 0.6, y), (w, y - h * 0.06), (w, h)],
                  fill=(40 + i * 12 % 90, verde, 70 + i * 23 % 80))
    p = os.path.join(cartella, f"vacanza_{i + 1:02d}.jpg")
    img.save(p, quality=88)
    return p


class Fotografo:
    def __init__(self):
        self.gruppo, self.fatte, self.misure, self.mancate = "", {}, {}, []

    def scatta(self, nome: str, w: QWidget):
        aspetta()
        pm = w.grab()
        file = f"{self.gruppo}-{nome}.png"
        pm.save(os.path.join(USCITA, file))
        self.fatte.setdefault(self.gruppo, []).append(f"{file} ({pm.width()}×{pm.height()})")
        self._misura(nome, w)

    def _misura(self, nome: str, w: QWidget):
        note = self.misure.setdefault(self.gruppo, {})
        for c in w.findChildren(QWidget):
            if not c.isVisibleTo(w) or c.width() <= 1:
                continue
            if isinstance(c, QLabel) and c.text() and c.pixmap().isNull():
                testo = re.sub(r"<[^>]+>", "", c.text()).strip()
                largo = max((c.fontMetrics().horizontalAdvance(r) for r in testo.split("\n")), default=0)
                if not c.wordWrap() and largo > c.contentsRect().width() + 2:
                    note.setdefault(f"testo tagliato: «{testo[:70]}»", nome)
                elif c.wordWrap() and c.heightForWidth(c.width()) > c.height() + 3:
                    note.setdefault(f"testo su più righe tagliato: «{testo[:70]}»", nome)
            elif isinstance(c, QPushButton) and c.text() and c.sizeHint().width() > c.width() + 4:
                note.setdefault(f"pulsante più stretto del suo testo: «{c.text()}»", nome)
            if isinstance(c, (QToolButton, QPushButton)) and not c.text().strip() and not c.toolTip().strip():
                note.setdefault(f"pulsante con la sola icona e senza suggerimento: {c.objectName() or type(c).__name__}", nome)

    def prova(self, nome: str, azione):
        """Una schermata che non si apre non ferma le altre, ma resta scritta."""
        try:
            azione()
        except Exception as e:  # noqa: BLE001  (si riferisce e si continua)
            punto = traceback.extract_tb(e.__traceback__)[-1]
            self.mancate.append(f"{self.gruppo}-{nome}: {type(e).__name__}: {e} ({os.path.basename(punto.filename)}:{punto.lineno})")


def schede(win, f: Fotografo, scatto):
    """Seleziona ogni tipo di elemento e apre ogni scheda delle sue Proprietà."""
    def scegli(*elementi):
        win.scene.clearSelection()
        for e in elementi:
            e.setSelected(True)
        aspetta(80)

    foto = win.get_canvas_photos()
    video = [p for p in foto if hasattr(p, "trim_start")]
    ferme = [p for p in foto if p not in video]

    def barra(pagine):
        """I pulsanti delle schede che cambiano pagina in `pagine`."""
        return next(w for w in pagine.parentWidget().findChildren(QWidget) if hasattr(w, "_group"))._group.buttons()

    f.prova("niente", lambda: (scegli(), scatto("niente")))
    for tipo, elementi, pagine in [("foto", ferme[:1], win.photo_tabs), ("video", video[:1], win.photo_tabs),
                                   ("testo", win._testo_prova, win.text_tabs), ("forma", win._forma_prova, win.shape_tabs)]:
        for b in barra(pagine):
            nome = re.sub(r"\W+", "-", b.text().lower())
            # Di un video cambia solo la sua scheda, e una foto non ce l'ha
            if (tipo == "video") == (nome == "video"):
                f.prova(f"{tipo}-{nome}", lambda b=b, n=nome, e=elementi, t=tipo: (scegli(*e), b.click(), scatto(f"{t}-{n}")))
    f.prova("tre-foto", lambda: (scegli(*ferme[:3]), scatto("tre-foto")))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    gruppi = sys.argv[1:] or GRUPPI
    if any(x not in GRUPPI for x in gruppi):
        print(f"Gruppi: {', '.join(GRUPPI)}")
        return 2
    os.makedirs(USCITA, exist_ok=True)
    for x in os.listdir(USCITA):  # Via le schermate vecchie di questi gruppi
        if x.endswith(".png") and x.split("-")[0] in gruppi:
            os.remove(os.path.join(USCITA, x))
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)  # Le finestre di dialogo si aprono e si chiudono una dopo l'altra
    f = Fotografo()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        g.isola_finestra(tmp)
        win = g.MainWindow()
        for t in (win._autosave_timer, win._project_autosave_timer):
            t.stop()
        win._schedule_project_autosave = lambda *a: None
        win._confirm_discard_changes = lambda *a: True  # Aspetterebbe una risposta
        win.show()

        def finestra(nome):
            """Al posto di aspettare l'utente la finestra di dialogo si fotografa e si chiude."""
            def esegui(dlg):
                dlg.show()
                f.scatta(nome, dlg)
                dlg.close()
                return 0
            return esegui

        def apri(nome, azione):
            def prova():
                prima = len(f.fatte.get(f.gruppo, []))
                QDialog.exec = QMessageBox.exec = finestra(nome)
                azione()
                if len(f.fatte.get(f.gruppo, [])) == prima:
                    raise RuntimeError("la finestra non si è aperta")
            f.prova(nome, prova)

        if "editor" in gruppi:
            f.gruppo = "editor"
            win.resize(*MISURE["piccolo"])
            f.prova("vuoto", lambda: f.scatta("vuoto", win))
        foto = [paesaggio(tmp, i) for i in range(8)]
        caricate, errori = win._load_into_library(foto, "Vacanza")
        video = g.crea_video(tmp)
        win._load_into_library([video], "Video")
        for p in foto[:7]:
            win._spawn_photo_item(p)
        win._spawn_photo_item(video)
        win._set_frames_silently(3)
        win.redistribute_photos()
        win._testo_prova = [win._spawn_text_item()]
        win._forma_prova = [win._spawn_shape_item()]
        win._forma_prova[0].setPos(560, 1000)
        for e in win._testo_prova + win._forma_prova:
            e.setZValue(1000)  # Sopra le foto
        win.fit_canvas_in_view()
        win._schedule_commit()
        aspetta(600)

        if "editor" in gruppi:
            f.gruppo = "editor"
            for nome, misura in MISURE.items():
                win.resize(*misura)
                aspetta(300)
                win.fit_canvas_in_view()
                f.prova(nome, lambda n=nome: (win.scene.clearSelection(), f.scatta(f"foto-{n}", win)))
                f.prova(nome, lambda n=nome: (win.get_canvas_photos()[0].setSelected(True), f.scatta(f"selezione-{n}", win)))
            f.prova("scacchiera", lambda: (win.scene.clearSelection(), win._set_page_view(True), f.scatta("scacchiera", win)))
            win._set_page_view(False)
        if "pannelli" in gruppi:
            f.gruppo = "pannelli"
            win.resize(*MISURE["piccolo"])
            aspetta(300)
            laterali = [s for s in win.findChildren(QScrollArea) if s.objectName() == "PanelScroll"]
            destra = next(s for s in laterali if s.widget().isAncestorOf(win.insp_stack))
            sinistra = next(s for s in laterali if s is not destra)
            f.prova("sinistra", lambda: f.scatta("sinistra", sinistra.widget()))
            for chiave in win._folds:
                win._set_section_open(chiave, True)
            f.prova("sinistra-tutto-aperto", lambda: f.scatta("sinistra-tutto-aperto", sinistra.widget()))
            schede(win, f, lambda n: f.scatta(f"destra-{n}", destra.widget()))
        if "finestre" in gruppi:
            f.gruppo = "finestre"
            win.scene.clearSelection()
            una = next(p for p in win.get_canvas_photos() if not hasattr(p, "trim_start"))
            apri("avvio", win.show_start_dialog)
            apri("nuovo", win.new_project)
            apri("esporta", win.export)
            apri("anteprima", win.show_carousel_preview)
            apri("riordina", win.reorder_pages_dialog)
            apri("sfondo", win._open_background_dialog)
            win._testo_prova[0].setSelected(True)
            apri("colore", lambda: win._pick_text_color("box"))
            win.scene.clearSelection()
            apri("ritaglia", lambda: win._crop_photo(una))
            apri("scorciatoie", win.show_shortcuts)
            win.show_assistant_guide()  # Non è modale: si fotografa passo per passo
            guida = win._assistant_guide
            for passo in range(len(guida.STEPS)):
                f.prova(f"assistente-{passo + 1}", lambda n=passo: (guida.show_step(n), f.scatta(f"assistente-{n + 1}", guida)))
            guida.show_step(1)
            for i in (1, 2):
                f.prova(f"assistente-2-{i + 1}", lambda n=i: (guida._show_app(n), f.scatta(f"assistente-2-{n + 1}", guida)))
            guida.close()
        for x in gruppi:
            print(f"{x}: {len(f.fatte.get(x, []))} schermate in mobile/app/build/schermate-pc/")
            print("  " + "  ".join(f.fatte.get(x, [])))
            for nota, dove in f.misure.get(x, {}).items():
                print(f"  misura [{dove}] {nota}")
        for m in f.mancate:
            print(f"NON APERTA · {m}")
        sys.stdout.flush()
    codice = 1 if f.mancate else 0
    if sys.platform == "win32":
        # A lavoro finito: dopo l'anteprima coi video anche os._exit() resta appeso nello scaricare le librerie
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.TerminateProcess(ctypes.c_void_p(k.GetCurrentProcess()), codice)
    os._exit(codice)


if __name__ == "__main__":
    raise SystemExit(main())
