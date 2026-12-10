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
        from spiegel import Spiegel
        self.spiegel = Spiegel()
        self._letzte_mail = 0
        self._letztes_aufraeumen = 0
        self._mail_laeuft = False

    @staticmethod
    def _cfg_mtime():
        try:
            return kern.CONFIG_DATEI.stat().st_mtime
        except OSError:
            return 0

    def melde(self, titel, text, immer=False):
        log.info("%s: %s", titel, text)
        if immer or self.cfg.get("benachrichtigung", True):
            try:
                self._melde(titel, text)
            except Exception:
                pass

    def status_text(self):
        if self.pausiert:
            return "Sortierer pausiert"
        if self.nas_fehlt:
            return f"Ziel nicht erreichbar – {len(self.warteschlange)} Datei(en) warten"
        return "Sortierer aktiv" + (f" · {self.spiegel.status}" if self.spiegel.status else "")

    # ------------------------------------------------------------ Arbeit
    def neue_datei(self, pfad: Path, erzwingen=False):
        jetzt = time.time()
        if not erzwingen and jetzt - self.zuletzt.get(pfad, 0) < 5:
            return
        self.zuletzt[pfad] = jetzt
        if (self.pausiert and not erzwingen) or not kern.kommt_infrage(pfad, self.cfg):
            return
        threading.Thread(target=self._verarbeite, args=(pfad,), daemon=True).start()

    def neue_datei_pc_weit(self, pfad: Path):
        """Aus der Überwachung des ganzen PCs: nur heruntergeladene Dateien einsortieren."""
        if self.pausiert or kern.pc_weit_ausgeschlossen(pfad, self.cfg) \
                or not kern.kommt_infrage(pfad, self.cfg):
            return
        jetzt = time.time()
        if jetzt - self.zuletzt.get(pfad, 0) < 5:
            return
        self.zuletzt[pfad] = jetzt

        def lauf():
            # Der Browser setzt die Download-Markierung manchmal erst kurz nach dem Speichern
            for _ in range(6):
                time.sleep(1.5)
                if not pfad.exists():
                    return
                if kern.ist_heruntergeladen(pfad):
                    log.info("Ganzer PC: heruntergeladene Datei gefunden: %s", pfad)
                    self._verarbeite(pfad)
                    return
        threading.Thread(target=lauf, daemon=True).start()

    def _verarbeite(self, pfad: Path):
        with self.lock:
            try:
                status, ziel, warnung = kern.verarbeite(pfad, self.cfg)
            except Exception as e:
                log.error("Fehler bei %s: %s", pfad.name, e)
                return
        if status == "ok":
            self.warteschlange.discard(pfad)
            if warnung:
                self.melde("⚠ Rechnung ist teurer geworden", warnung, immer=True)
            else:
                self.melde("Einsortiert", f"{ziel.parent.name}\\{ziel.name}")
        elif status == "warten":
            self.warteschlange.add(pfad)
            if not self.nas_fehlt:
                self.nas_fehlt = True
                self.melde("Zielordner nicht erreichbar",
                           "NAS aus oder nicht verbunden – Dateien bleiben liegen und werden "
                           "später einsortiert.", immer=True)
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

    def email_abrufen(self, rueckmeldung=None):
        """Holt neue Anhänge und sortiert sie ein. rueckmeldung(text) für die Oberfläche."""
        if self._mail_laeuft:
            return
        self._mail_laeuft = True
        self._letzte_mail = time.time()

        def lauf():
            try:
                import email_abruf
                dateien = email_abruf.abrufen(self.cfg)
                if dateien:
                    self.melde("E-Mail", f"{len(dateien)} Anhang/Anhänge aus dem Postfach geholt – "
                                         "werden einsortiert.")
                    self.sortiere_jetzt(dateien)
                text = f"{len(dateien)} neue Anhänge geholt."
            except Exception as e:
                log.warning("E-Mail-Abruf fehlgeschlagen: %s", e)
                text = f"E-Mail-Abruf fehlgeschlagen: {e}"
            finally:
                self._mail_laeuft = False
            if rueckmeldung:
                rueckmeldung(text)
        threading.Thread(target=lauf, daemon=True).start()

    def installer_aufraeumen(self):
        try:
            import aufraeumen
            for datei, programm in aufraeumen.aufraeumen(self.cfg):
                self.melde("Aufgeräumt", f"{datei} ist installiert ({programm}) und liegt jetzt "
                                         "im Papierkorb.")
        except Exception as e:
            log.warning("Aufräumen fehlgeschlagen: %s", e)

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
        class PcHandler(FileSystemEventHandler):
            def on_created(self, e):
                if not e.is_directory:
                    dienst.neue_datei_pc_weit(Path(e.src_path))

            def on_moved(self, e):
                if not e.is_directory:
                    dienst.neue_datei_pc_weit(Path(e.dest_path))

        self.observer = Observer()
        for o in self.cfg["_ueberwacht"]:
            if o.exists():
                self.observer.schedule(Handler(), str(o), recursive=False)
                log.info("Überwache: %s", o)
            else:
                log.warning("Ordner existiert nicht: %s", o)
        if self.cfg.get("ganzer_pc"):
            for lw in kern.lokale_laufwerke():
                try:
                    self.observer.schedule(PcHandler(), str(lw), recursive=True)
                    log.info("Überwache ganzen PC: %s (nur heruntergeladene Dateien)", lw)
                except Exception as e:
                    log.warning("Laufwerk %s nicht überwachbar: %s", lw, e)
        self.observer.start()
        log.info("Ziel: %s", self.cfg["_ziel"])

    def _hintergrund(self):
        letzte = 0
        while self.laeuft:
            time.sleep(3)
            m = self._cfg_mtime()
            if m != self.cfg_zeit:
                self.cfg_zeit = m
                alt = (self.cfg["_ueberwacht"], self.cfg.get("ganzer_pc"))
                alt_spiegel = (self.cfg.get("spiegel"), self.cfg.get("spiegel_loeschen"))
                try:
                    self.cfg = kern.lade_config()
                    log.info("Einstellungen neu geladen")
                    if alt != (self.cfg["_ueberwacht"], self.cfg.get("ganzer_pc")):
                        self._starte_beobachter()
                    if alt_spiegel != (self.cfg.get("spiegel"), self.cfg.get("spiegel_loeschen")):
                        self.spiegel.starten(self.cfg)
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
            # E-Mails abholen
            intervall = max(5, int(self.cfg.get("email_intervall_min") or 15)) * 60
            if self.cfg.get("email_aktiv") and not self.pausiert and \
                    time.time() - self._letzte_mail > intervall:
                self.email_abrufen()
            # Installationsdateien aufräumen (alle 10 Minuten)
            if time.time() - self._letztes_aufraeumen > 600 and not self.pausiert:
                self._letztes_aufraeumen = time.time()
                self.installer_aufraeumen()

    def start(self):
        self.laeuft = True
        self._starte_beobachter()
        threading.Thread(target=self._hintergrund, daemon=True).start()
        try:
            self.spiegel.starten(self.cfg)
        except Exception as e:
            log.error("Spiegel konnte nicht starten: %s", e)
        if self.cfg.get("vorhandene_beim_start_sortieren"):
            self.alle_vorhandenen()

    def stop(self):
        self.laeuft = False
        self.spiegel.stoppen()
        if self.observer:
            self.observer.stop()
