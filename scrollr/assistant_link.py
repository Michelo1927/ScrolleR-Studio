"""Collegamento degli assistenti AI a ScrolleR Studio: il comando da avviare e la configurazione di Claude Desktop."""
import glob
import json
import os
import sys
from typing import List, Tuple

from scrollr.config import ASSISTANT_COMMAND

SERVER_NAME = "scroller"
MAC_APP = "/Applications/ScrolleR Studio.app/Contents/MacOS/ScrolleR Studio"


class LinkError(Exception):
    """La configurazione di Claude non si può cambiare: il messaggio è per l'utente."""


def server_command() -> Tuple[str, List[str]]:
    """Programma e argomenti con cui l'assistente avvia il collegamento (vedi main.py e mcp_server.py)."""
    if not getattr(sys, "frozen", False):
        main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
        return sys.executable, [main, ASSISTANT_COMMAND]
    program = sys.executable
    if sys.platform == "darwin" and ("/AppTranslocation/" in program or program.startswith("/Volumes/")):
        program = MAC_APP  # Aperta dal .dmg o da Download: quel percorso sparisce, vale quello in Applicazioni
    return program, [ASSISTANT_COMMAND]


def claude_code_command() -> str:
    """Comando per il terminale. Senza «--»: PowerShell lo toglierebbe, e qui nessun argomento inizia con un trattino."""
    program, args = server_command()
    return f'claude mcp add {SERVER_NAME} -s user "{program}" ' + " ".join(
        f'"{a}"' if a != ASSISTANT_COMMAND else a for a in args)


def server_entry() -> dict:
    program, args = server_command()
    return {"command": program, "args": args}


def config_text() -> str:
    """La configurazione intera, da copiare a mano nei programmi che usano questo formato."""
    entry = json.dumps(server_entry(), ensure_ascii=False)
    return f'{{\n  "mcpServers": {{\n    "{SERVER_NAME}": {entry}\n  }}\n}}'


def claude_desktop_configs() -> List[str]:
    """
    I file di configurazione di Claude Desktop, uno per ogni sua cartella che esiste (il file può mancare).
    Su Windows, installato dallo Store, legge quello dentro Packages e non quello che apre dalle sue impostazioni.
    """
    if sys.platform == "darwin":
        folders = [os.path.expanduser("~/Library/Application Support/Claude")]
    else:
        folders = [os.path.join(os.environ.get("APPDATA", ""), "Claude")]
        packages = os.path.join(glob.escape(os.environ.get("LOCALAPPDATA", "")), "Packages")
        folders += sorted(glob.glob(os.path.join(packages, "Claude_*", "LocalCache", "Roaming", "Claude")))
    return [os.path.join(f, "claude_desktop_config.json") for f in folders if os.path.isabs(f) and os.path.isdir(f)]


def _merged(path: str) -> Tuple[dict, bool]:
    """La configurazione con ScrolleR Studio aggiunto e tutto il resto com'era; False se c'era già uguale."""
    data = {}
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8-sig") as f:
                text = f.read()
            data = json.loads(text) if text.strip() else {}
        except OSError as e:
            raise LinkError(f"Il file di configurazione di Claude non si può leggere: {e.strerror}") from None
        except ValueError:
            data = None
    servers = data.get("mcpServers", {}) if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        raise LinkError("Il file di configurazione di Claude contiene un errore e non è stato toccato:\n" + path)
    if servers.get(SERVER_NAME) == server_entry():
        return data, False
    return {**data, "mcpServers": {**servers, SERVER_NAME: server_entry()}}, True


def add_to_claude_desktop() -> bool:
    """Aggiunge ScrolleR Studio a Claude Desktop; False se c'era già. Dei file cambiati resta una copia «.bak»."""
    paths = claude_desktop_configs()
    if not paths:
        raise LinkError("Claude Desktop non si trova su questo computer. Installalo e aprilo una volta, poi riprova.")
    changes = [(path, data) for path, (data, changed) in ((p, _merged(p)) for p in paths) if changed]
    for path, data in changes:
        temp = path + ".tmp"
        try:
            if os.path.isfile(path):
                with open(path, "rb") as f, open(path + ".bak", "wb") as copy:
                    copy.write(f.read())
            with open(temp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(temp, path)  # O tutto il file nuovo, o quello di prima
        except (OSError, UnicodeEncodeError) as e:
            if os.path.exists(temp):
                os.remove(temp)
            raise LinkError(f"Il file di configurazione di Claude non si può scrivere: {e}\n{path}") from None
    return bool(changes)
