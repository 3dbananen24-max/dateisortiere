# -*- coding: utf-8 -*-
"""Spiegelt Ordner vom PC auf die NAS: Neue und geänderte Dateien werden sofort kopiert,
dazu ein regelmäßiger kompletter Abgleich (z. B. nachdem die NAS aus war).
Gelöschte Dateien werden auf der NAS nur gelöscht, wenn das eingeschaltet ist."""
import logging
import os
import shutil
import threading
import time
from pathlib import Path

import kern

log = logging.getLogger("dateisortierer")
IGNORIEREN = {"desktop.ini", "thumbs.db", ".ds_store"}
TEMP = {".tmp", ".crdownload", ".part", ".partial", ".download", ".lock"}


def _ignorieren(pfad: Path) -> bool:
    n = pfad.name.lower()
    return n in IGNORIEREN or n.startswith(("~$", ".~")) or pfad.suffix.lower() in TEMP


def _paare(cfg):
    for e in cfg.get("spiegel", []) or []:
        q, z = e.get("quelle", "").strip(), e.get("ziel", "").strip()
        if q and z:
            yield kern.pfad_aus(q), kern.pfad_aus(z)


def _braucht_kopie(q: Path, z: Path) -> bool:
    try:
        sq = q.stat()
    except OSError:
        return False
    try:
        sz = z.stat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    # Netzlaufwerke speichern Zeiten oft nur auf 2 Sekunden genau
    return sq.st_size != sz.st_size or sq.st_mtime - sz.st_mtime > 2


def _kopiere(q: Path, z: Path) -> bool:
    if _ignorieren(q) or not _braucht_kopie(q, z):
        return False
    z.parent.mkdir(parents=True, exist_ok=True)
    tmp = z.with_name(z.name + ".dsort-tmp")
    shutil.copy2(q, tmp)
    os.replace(tmp, z)
    return True


class Spiegel:
    def __init__(self, melde=None):
        self.cfg = None
        self.observer = None
        self.lock = threading.Lock()
        self.ausstehend = {}           # Quelle -> Zeitpunkt der letzten Änderung
        self.letzter_abgleich = 0
        self.laeuft = False
        self.status = ""
        self._melde = melde or (lambda t, x: None)

    # ------------------------------------------------------------ Zuordnung
    def _ziel_fuer(self, pfad: Path):
        for q, z in _paare(self.cfg):
            try:
                rel = pfad.relative_to(q)
            except ValueError:
                continue
            return q, z / rel
        return None, None

    # ------------------------------------------------------------ Abgleich
    def abgleich(self):
        """Kompletter Abgleich aller Paare. Gibt die Zahl der kopierten Dateien zurück."""
        if not self.cfg:
            return 0
        kopiert = geloescht = 0
        for q, z in _paare(self.cfg):
            if not q.is_dir():
                continue
            try:
                z.mkdir(parents=True, exist_ok=True)
            except OSError:
                self.status = f"NAS nicht erreichbar: {z}"
                log.warning("Spiegel: Ziel nicht erreichbar: %s", z)
                continue
            for wurzel, ordner, dateien in os.walk(q):
                ordner[:] = [o for o in ordner if not o.startswith("$")]
                for d in dateien:
                    qp = Path(wurzel) / d
                    try:
                        if _kopiere(qp, z / qp.relative_to(q)):
                            kopiert += 1
                    except OSError as e:
                        log.warning("Spiegel: %s nicht kopiert: %s", qp, e)
            if self.cfg.get("spiegel_loeschen"):
                for wurzel, _o, dateien in os.walk(z):
                    for d in dateien:
                        zp = Path(wurzel) / d
                        if zp.name.endswith(".dsort-tmp"):
                            continue
                        if not (q / zp.relative_to(z)).exists():
                            try:
                                zp.unlink()
                                geloescht += 1
                            except OSError:
                                pass
        self.letzter_abgleich = time.time()
        if kopiert or geloescht:
            log.info("Spiegel: Abgleich fertig – %d kopiert, %d gelöscht", kopiert, geloescht)
        self.status = time.strftime("Spiegel zuletzt abgeglichen: %H:%M")
        return kopiert

    # ------------------------------------------------------------ Live
    def _aenderung(self, pfad):
        p = Path(pfad)
        if not _ignorieren(p):
            with self.lock:
                self.ausstehend[p] = time.time()

    def _geloescht(self, pfad):
        if not self.cfg.get("spiegel_loeschen"):
            return
        q, z = self._ziel_fuer(Path(pfad))
        if z is None:
            return
        try:
            if z.is_dir():
                shutil.rmtree(z)
            elif z.exists():
                z.unlink()
            log.info("Spiegel: auf der NAS gelöscht: %s", z)
        except OSError as e:
            log.warning("Spiegel: Löschen fehlgeschlagen %s: %s", z, e)

    def _abarbeiten(self):
        """Kopiert Dateien, an denen sich 3 Sekunden nichts mehr geändert hat."""
        jetzt = time.time()
        with self.lock:
            fertig = [p for p, t in self.ausstehend.items() if jetzt - t > 3]
            for p in fertig:
                del self.ausstehend[p]
        for p in fertig:
            if not p.is_file():
                continue
            _q, z = self._ziel_fuer(p)
            if z is None:
                continue
            try:
                if _kopiere(p, z):
                    log.info("Spiegel: %s  ->  %s", p.name, z.parent)
            except OSError as e:
                log.warning("Spiegel: %s nicht kopiert (%s) – nächster Abgleich versucht es erneut",
                            p.name, e)

    def starten(self, cfg):
        self.stoppen()
        self.cfg = cfg
        paare = [(q, z) for q, z in _paare(cfg) if q.is_dir()]
        if not paare:
            self.status = ""
            return
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
        sp = self

        class Handler(FileSystemEventHandler):
            def on_created(self, e):
                if not e.is_directory:
                    sp._aenderung(e.src_path)

            def on_modified(self, e):
                if not e.is_directory:
                    sp._aenderung(e.src_path)

            def on_moved(self, e):
                sp._geloescht(e.src_path)
                if e.is_directory:
                    for w, _o, ds in os.walk(e.dest_path):
                        for d in ds:
                            sp._aenderung(os.path.join(w, d))
                else:
                    sp._aenderung(e.dest_path)

            def on_deleted(self, e):
                sp._geloescht(e.src_path)

        self.observer = Observer()
        for q, _z in paare:
            self.observer.schedule(Handler(), str(q), recursive=True)
            log.info("Spiegel: %s  ->  %s", q, _z)
        self.observer.start()
        self.laeuft = True
        threading.Thread(target=self._schleife, daemon=True).start()

    def _schleife(self):
        self.abgleich()
        while self.laeuft:
            time.sleep(2)
            self._abarbeiten()
            if time.time() - self.letzter_abgleich > 30 * 60:
                self.abgleich()

    def stoppen(self):
        self.laeuft = False
        if self.observer:
            self.observer.stop()
            self.observer = None
