# -*- coding: utf-8 -*-
"""Hintergrund-Dienst: überwacht Ordner und sortiert neue Dateien ein.
Unabhängig von der Oberfläche – meldet sich über Rückruf-Funktionen."""
import logging
import threading
import time
from pathlib import Path

import kern

log = logging.getLogger("dateisortierer")


class SortierDienst:
    def __init__(self, melde=None, status_geaendert=None):
        self.cfg = kern.lade_config()
        self.cfg_zeit = self._cfg_mtime()
        self.lock = threading.RLock()
        self.pausiert = False
        self.warteschlange = set()
        self.nas_fehlt = False
        self.observer = None
        self.laeuft = False
        self.zuletzt = {}
        self._melde = melde or (lambda t, x: None)
        self._status_geaendert = status_geaendert or (lambda: None)

    @staticmethod
    def _cfg_mtime():
        try:
            return kern.CONFIG_DATEI.stat().st_mtime
        except OSError:
            return 0

    def melde(self, titel, text):
        log.info("%s: %s", titel, text)
        if self.cfg.get("benachrichtigung", True):
            try:
                self._melde(titel, text)
            except Exception:
                pass

    def status_text(self):
        if self.pausiert:
            return "Sortierer pausiert"
        if self.nas_fehlt:
            return f"Ziel nicht erreichbar – {len(self.warteschlange)} Datei(en) warten"
        return "Sortierer aktiv"

    # ------------------------------------------------------------ Arbeit
    def neue_datei(self, pfad: Path, erzwingen=False):
        jetzt = time.time()
        if not erzwingen and jetzt - self.zuletzt.get(pfad, 0) < 5:
            return
        self.zuletzt[pfad] = jetzt
        if (self.pausiert and not erzwingen) or not kern.kommt_infrage(pfad, self.cfg):
            return
        threading.Thread(target=self._verarbeite, args=(pfad,), daemon=True).start()

    def _verarbeite(self, pfad: Path):
        with self.lock:
            try:
                status, ziel = kern.verarbeite(pfad, self.cfg)
            except Exception as e:
                log.error("Fehler bei %s: %s", pfad.name, e)
                return
        if status == "ok":
            self.warteschlange.discard(pfad)
            self.melde("Einsortiert", f"{ziel.parent.name}\\{ziel.name}")
        elif status == "warten":
            self.warteschlange.add(pfad)
            if not self.nas_fehlt:
                self.nas_fehlt = True
                self.melde("Zielordner nicht erreichbar",
                           "NAS aus oder nicht verbunden – Dateien bleiben liegen und werden "
                           "später einsortiert.")
            self._status_geaendert()

    def sortiere_jetzt(self, pfade):
        """Ausgewählte Dateien sofort einsortieren (auch außerhalb der überwachten Ordner)."""
        for p in pfade:
            p = Path(p)
            if p.is_file():
                self.neue_datei(p, erzwingen=True)

    def alle_vorhandenen(self):
        for ordner in self.cfg["_ueberwacht"]:
            try:
                for d in ordner.iterdir():
                    if d.is_file():
                        self.neue_datei(d, erzwingen=True)
            except OSError:
                pass

    def rueckgaengig(self, eintrag_id=None):
        with self.lock:
            try:
                return kern.rueckgaengig(self.cfg, eintrag_id)
            except Exception as e:
                return f"Fehler: {e}"

    def setze_pause(self, an: bool):
        self.pausiert = an
        log.info("Pausiert" if an else "Fortgesetzt")
        self._status_geaendert()

    # ------------------------------------------------------------ Überwachung
    def _starte_beobachter(self):
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
        dienst = self

        class Handler(FileSystemEventHandler):
            def on_created(self, e):
                if not e.is_directory:
                    dienst.neue_datei(Path(e.src_path))

            def on_moved(self, e):
                if not e.is_directory:
                    dienst.neue_datei(Path(e.dest_path))

        if self.observer:
            self.observer.stop()
            self.observer.join(5)
        self.observer = Observer()
        for o in self.cfg["_ueberwacht"]:
            if o.exists():
                self.observer.schedule(Handler(), str(o), recursive=False)
                log.info("Überwache: %s", o)
            else:
                log.warning("Ordner existiert nicht: %s", o)
        self.observer.start()
        log.info("Ziel: %s", self.cfg["_ziel"])

    def _hintergrund(self):
        letzte = 0
        while self.laeuft:
            time.sleep(3)
            m = self._cfg_mtime()
            if m != self.cfg_zeit:
                self.cfg_zeit = m
                alt = self.cfg["_ueberwacht"]
                try:
                    self.cfg = kern.lade_config()
                    log.info("Einstellungen neu geladen")
                    if alt != self.cfg["_ueberwacht"]:
                        self._starte_beobachter()
                except Exception as e:
                    log.error("config.json fehlerhaft: %s", e)
            if time.time() - letzte > 30:
                letzte = time.time()
                if self.warteschlange and kern.ziel_erreichbar(self.cfg):
                    self.nas_fehlt = False
                    self.melde("Zielordner wieder erreichbar",
                               f"{len(self.warteschlange)} Datei(en) werden einsortiert.")
                    for p in list(self.warteschlange):
                        if p.exists():
                            self.neue_datei(p, erzwingen=True)
                        else:
                            self.warteschlange.discard(p)
                    self._status_geaendert()
                try:
                    import rechnungen
                    rechnungen.nachtragen(self.cfg)
                except Exception:
                    pass

    def start(self):
        self.laeuft = True
        self._starte_beobachter()
        threading.Thread(target=self._hintergrund, daemon=True).start()
        if self.cfg.get("vorhandene_beim_start_sortieren"):
            self.alle_vorhandenen()

    def stop(self):
        self.laeuft = False
        if self.observer:
            self.observer.stop()
