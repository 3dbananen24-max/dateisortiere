# -*- coding: utf-8 -*-
"""Updates direkt aus dem Programm: prüfen, herunterladen, installieren, neu starten.

Auf GitHub liegt download/version.json, z. B.
  {"version": "3.1.0", "datei": "Dateisortierer-Setup.exe", "hinweise": "Was neu ist …"}
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import kern

REPO_ROH = "https://raw.githubusercontent.com/3dbananen24-max/dateisortiere/main/download/"
VERSION_URL = REPO_ROH + "version.json"


def _zahl(v: str):
    try:
        return tuple(int(x) for x in str(v).lstrip("vV").split("."))
    except ValueError:
        return (0,)


def ist_neuer(online: str, lokal: str = kern.VERSION) -> bool:
    return _zahl(online) > _zahl(lokal)


def pruefe() -> dict:
    """Liest die neueste Version von GitHub. Wirft eine Ausnahme ohne Verbindung."""
    req = urllib.request.Request(VERSION_URL, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=10) as r:
        daten = json.loads(r.read().decode("utf-8"))
    daten["url"] = REPO_ROH + daten.get("datei", "Dateisortierer-Setup.exe")
    daten["neuer"] = ist_neuer(daten.get("version", "0"))
    return daten


def herunterladen(url: str, fortschritt=None, abbrechen=None) -> Path:
    ziel = Path(tempfile.gettempdir()) / "Dateisortierer-Update-Setup.exe"
    with urllib.request.urlopen(url, timeout=30) as r, open(ziel, "wb") as f:
        gesamt = int(r.headers.get("Content-Length") or 0)
        geladen = 0
        while True:
            if abbrechen and abbrechen():
                raise RuntimeError("Abgebrochen")
            stueck = r.read(256 * 1024)
            if not stueck:
                break
            f.write(stueck)
            geladen += len(stueck)
            if fortschritt:
                fortschritt(geladen, gesamt)
    if ziel.stat().st_size < 1_000_000:
        raise RuntimeError("Download unvollständig")
    return ziel


def installationsordner() -> Path:
    # Installiert: <Ordner>\Python\pythonw.exe und <Ordner>\start_explorer.pyw
    return Path(sys.executable).resolve().parent.parent


def kann_selbst_installieren() -> bool:
    return os.name == "nt" and (installationsordner() / "start_explorer.pyw").exists()


def installieren_und_neustarten(setup: Path):
    """Startet das Setup still im Hintergrund und danach das Programm neu.
    Das aufrufende Programm muss sich direkt danach beenden."""
    ordner = installationsordner()
    lokal = os.environ.get("LOCALAPPDATA", "")
    modus = "/CurrentUser" if lokal and str(ordner).lower().startswith(lokal.lower()) else "/AllUsers"
    pythonw = ordner / "Python" / "pythonw.exe"
    start = ordner / "start_explorer.pyw"
    skript = Path(tempfile.gettempdir()) / "dateisortierer_update.cmd"
    skript.write_text(
        "@echo off\r\n"
        "timeout /t 3 /nobreak >nul\r\n"
        f'"{setup}" /S {modus}\r\n'
        f'start "" "{pythonw}" "{start}"\r\n'
        'del "%~f0"\r\n', encoding="mbcs" if os.name == "nt" else "utf-8")
    subprocess.Popen(["cmd.exe", "/c", str(skript)],
                     creationflags=0x08000000 | 0x00000008)  # kein Fenster, losgelöst
