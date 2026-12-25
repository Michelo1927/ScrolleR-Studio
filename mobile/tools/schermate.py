"""
Schermate dell'app mobile da guardare, senza telefono né emulatore: le usa l'agente `ux-telefono`.

    python mobile/tools/schermate.py                    # tutte, poco più di un minuto
    python mobile/tools/schermate.py editor strumenti   # solo questi gruppi

Le immagini vanno in `mobile/app/build/schermate/` (fuori da git): ognuna mostra la schermata con il testo normale e, a
destra, con il testo del sistema a 1,3×. Stampa l'elenco dei file e le misure (testo tagliato, aree toccabili piccole,
comandi senza etichetta). Il lavoro lo fa `mobile/app/test/schermate.dart`.
Uscita: 0 fatto, 1 qualche schermata manca, 2 non è partito.
"""
import os
import shutil
import subprocess
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
USCITA = os.path.join(APP, "build", "schermate")
GRUPPI = ["home", "editor", "strumenti", "menu", "pagine"]
TEMPO_MASSIMO = 280  # Secondi: la prima volta Flutter compila


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    gruppi = sys.argv[1:] or GRUPPI
    if any(g not in GRUPPI for g in gruppi):
        print(f"Gruppi: {', '.join(GRUPPI)}")
        return 2
    flutter = shutil.which("flutter")
    if flutter is None:
        print("flutter non trovato nel PATH")
        return 2
    os.makedirs(USCITA, exist_ok=True)
    for f in os.listdir(USCITA):  # Via le schermate vecchie di questi gruppi: non si confondono con le nuove
        if f.endswith((".png", ".txt")) and f.removeprefix("misure-").split("-")[0].split(".")[0] in gruppi:
            os.remove(os.path.join(USCITA, f))
    ambiente = dict(os.environ, SCRL_SCHERMATE=USCITA, SCRL_SOLO=",".join(gruppi))
    try:
        r = subprocess.run([flutter, "test", "test/schermate.dart"], cwd=APP, env=ambiente, capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=TEMPO_MASSIMO, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        print(f"Non finito in {TEMPO_MASSIMO} s: provare un gruppo alla volta")
        return 2
    manca = r.returncode != 0
    for g in gruppi:
        immagini = sorted(f for f in os.listdir(USCITA) if f.startswith(f"{g}-") and f.endswith(".png"))
        print(f"{g}: {len(immagini)} schermate in mobile/app/build/schermate/")
        print("  " + " ".join(immagini))
        misure = os.path.join(USCITA, f"misure-{g}.txt")
        if not os.path.isfile(misure):
            manca = True
            print("  NON FINITO")
            continue
        with open(misure, encoding="utf-8") as m:
            for riga in m.read().splitlines():
                if riga:
                    manca = manca or riga.startswith("NON APERTA")
                    print("  misura " + riga)
    if r.returncode != 0:
        print((r.stdout + r.stderr)[-1500:])
    return 1 if manca else 0


if __name__ == "__main__":
    raise SystemExit(main())
