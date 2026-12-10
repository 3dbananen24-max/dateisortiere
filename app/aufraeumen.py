# -*- coding: utf-8 -*-
"""Löscht Installationsdateien (z. B. Bambu-Studio-Setup.exe) aus den überwachten Ordnern,
sobald das Programm installiert ist. Die Datei kommt in den Papierkorb.

Erkennung: Windows führt installierte Programme in der Registrierung (Liste unter
„Apps & Features“). Passt der Programmname zum Dateinamen und wurde das Programm nach
dem Herunterladen installiert, ist die Installationsdatei erledigt."""
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path

import kern

log = logging.getLogger("dateisortierer")
MINDESTALTER = 10 * 60          # Sekunden – laufende Installationen nicht stören
_UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _schluessel(anzeigename: str) -> str:
    """'Bambu Studio 02.04 (x64)' -> 'bambustudio' (Versionen und Klammern weg)."""
    name = re.sub(r"\(.*?\)", " ", anzeigename)
    woerter = [w for w in re.split(r"[\s_\-]+", name) if w and not re.search(r"\d", w)]
    return _norm("".join(woerter))


def installierte_programme():
    """Liste von (Anzeigename, Installationsdatum oder None)."""
    if os.name != "nt":
        return []
    import winreg
    ergebnis = []
    for wurzel in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for ansicht in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                k = winreg.OpenKey(wurzel, _UNINSTALL, 0, winreg.KEY_READ | ansicht)
            except OSError:
                continue
            with k:
                i = 0
                while True:
                    try:
                        unter = winreg.EnumKey(k, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(k, unter) as u:
                            name = winreg.QueryValueEx(u, "DisplayName")[0]
                            try:
                                datum = str(winreg.QueryValueEx(u, "InstallDate")[0])
                            except OSError:
                                datum = None
                            ergebnis.append((name, datum))
                    except OSError:
                        continue
    return ergebnis


def passendes_programm(datei: Path, programme):
    """Gibt den Programmnamen zurück, wenn die Installationsdatei erledigt ist."""
    dateiname = _norm(datei.stem)
    geaendert = datetime.fromtimestamp(datei.stat().st_mtime).strftime("%Y%m%d")
    bester = None
    for name, datum in programme:
        schl = _schluessel(name)
        if len(schl) < 4 or schl not in dateiname:
            continue
        if datum and re.fullmatch(r"\d{8}", datum) and datum < geaendert:
            continue        # vor dem Download installiert – das Setup ist (noch) nicht benutzt
        if bester is None or len(schl) > len(_schluessel(bester)):
            bester = name
    return bester


def in_papierkorb(pfad: Path):
    from send2trash import send2trash
    send2trash(str(pfad))


def aufraeumen(cfg, programme=None) -> list:
    """Gibt eine Liste von (Dateiname, Programmname) der gelöschten Dateien zurück."""
    if not cfg.get("installer_nach_installation_loeschen", True):
        return []
    kandidaten = []
    for ordner in cfg["_ueberwacht"]:
        try:
            for d in ordner.iterdir():
                if d.is_file() and d.suffix.lower() in kern.INSTALLER_TYPEN \
                        and time.time() - d.stat().st_mtime > MINDESTALTER:
                    kandidaten.append(d)
        except OSError:
            continue
    if not kandidaten:
        return []
    programme = installierte_programme() if programme is None else programme
    erledigt = []
    for d in kandidaten:
        name = passendes_programm(d, programme)
        if not name:
            continue
        try:
            in_papierkorb(d)
            erledigt.append((d.name, name))
            log.info("Installationsdatei in den Papierkorb: %s (installiert: %s)", d.name, name)
        except Exception as e:      # läuft gerade / gesperrt
            log.info("Installationsdatei noch in Benutzung: %s (%s)", d.name, e)
    return erledigt
