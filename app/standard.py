# -*- coding: utf-8 -*-
"""Als Standard-Dateimanager für Ordner eintragen / wieder austragen.

Wie bei "Files" oder "Directory Opus": Ein Eintrag unter HKEY_CURRENT_USER sorgt dafür,
dass Doppelklicks auf Ordner und Laufwerke (und die meisten Programme, die einen
Ordner öffnen) dieses Programm statt des Windows-Explorers starten.
Braucht keine Admin-Rechte und lässt sich jederzeit rückgängig machen.
Hinweis: Win+E und die Taskleiste starten weiterhin den Windows-Explorer.
"""
import os
import sys
from pathlib import Path

VERB = "dateisortierer"
KLASSEN = ("Directory", "Drive")


def startbefehl() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        exe = exe.with_name("pythonw.exe")
    skript = Path(__file__).resolve().parent / "explorer.py"
    return f'"{exe}" "{skript}" "%1"'


def ist_standard() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\Directory\shell") as k:
            wert, _ = winreg.QueryValueEx(k, "")
            return wert == VERB
    except OSError:
        return False


def als_standard_setzen():
    import winreg
    befehl = startbefehl()
    for klasse in KLASSEN:
        basis = rf"Software\Classes\{klasse}\shell"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, basis) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, VERB)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{basis}\{VERB}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Mit Dateisortierer öffnen")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{basis}\{VERB}\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, befehl)
    _shell_benachrichtigen()


def standard_entfernen():
    import winreg
    for klasse in KLASSEN:
        basis = rf"Software\Classes\{klasse}\shell"
        for unter in (rf"{basis}\{VERB}\command", rf"{basis}\{VERB}"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, unter)
            except OSError:
                pass
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, basis, 0, winreg.KEY_ALL_ACCESS) as k:
                wert, _ = winreg.QueryValueEx(k, "")
                if wert == VERB:
                    winreg.DeleteValue(k, "")
        except OSError:
            pass
    _shell_benachrichtigen()


def _shell_benachrichtigen():
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
    except Exception:
        pass


def autostart_gesetzt() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            winreg.QueryValueEx(k, "Dateisortierer")
            return True
    except OSError:
        return False


def autostart_setzen(an: bool):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                          r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
        if an:
            winreg.SetValueEx(k, "Dateisortierer", 0, winreg.REG_SZ,
                              startbefehl().replace('"%1"', "--hintergrund"))
        else:
            try:
                winreg.DeleteValue(k, "Dateisortierer")
            except OSError:
                pass
