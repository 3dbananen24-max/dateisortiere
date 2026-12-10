# -*- coding: utf-8 -*-
"""
Dateisortierer – läuft unsichtbar im Hintergrund (Symbol unten rechts in der Taskleiste)
und sortiert neue Dateien ein. Bedient wird er über
  - das Symbol in der Taskleiste (Einstellungen, Pausieren, Rückgängig, Updates …)
  - den Rechtsklick im normalen Windows-Explorer (Dateisortierer → Jetzt einsortieren …)

  sortierer.py                    starten (oder, wenn er schon läuft: Einstellungen zeigen)
  sortierer.py --hintergrund      still starten (Autostart)
  sortierer.py --einsortieren DATEI     \
  sortierer.py --vorschau DATEI          > kommen aus dem Rechtsklick-Menü
  sortierer.py --regel DATEI            /
  sortierer.py --ordner ORDNER          alle Dateien in diesem Ordner einsortieren
"""
import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QObject, QPoint, QSettings, Qt, QTimer, QUrl, Signal  # noqa: E402
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap, QPolygon  # noqa
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtWidgets import (QApplication, QInputDialog, QMenu, QMessageBox,  # noqa: E402
                               QProgressDialog, QSystemTrayIcon)

import kern  # noqa: E402
from sortierdienst import SortierDienst  # noqa: E402

log = logging.getLogger("dateisortierer")
APP_NAME = "Dateisortierer"
SERVER_NAME = "dateisortierer-" + (os.environ.get("USERNAME") or os.environ.get("USER") or "x")
GITHUB = "https://github.com/3dbananen24-max/dateisortiere"
BLAU, GRAU, ORANGE = QColor(47, 120, 220), QColor(150, 150, 150), QColor(230, 140, 30)
AKTIONEN = ("--einsortieren", "--vorschau", "--regel", "--ordner")


# =================================================================== Hilfen
def oeffne(pfad):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(pfad)))


def symbol_pixmap(farbe: QColor, groesse=64) -> QPixmap:
    pm = QPixmap(groesse, groesse)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = groesse / 64
    p.setPen(Qt.NoPen)
    p.setBrush(farbe.darker(115))
    p.drawRoundedRect(4 * s, 10 * s, 26 * s, 14 * s, 4 * s, 4 * s)
    p.setBrush(farbe)
    p.drawRoundedRect(4 * s, 17 * s, 56 * s, 40 * s, 6 * s, 6 * s)
    p.setBrush(Qt.white)
    p.drawRect(int(28 * s), int(24 * s), int(8 * s), int(10 * s))
    p.drawPolygon(QPolygon([QPoint(int(21 * s), int(33 * s)), QPoint(int(43 * s), int(33 * s)),
                            QPoint(int(32 * s), int(48 * s))]))
    p.end()
    return pm


class Bruecke(QObject):
    """Bringt Meldungen aus Hintergrund-Threads sicher in die Oberfläche."""
    meldung = Signal(str, str)
    status = Signal()
    fertig = Signal(object)


_brueckenhalter = []


def im_hintergrund(fn, danach=None):
    b = Bruecke()
    if danach:
        b.fertig.connect(danach)
    _brueckenhalter.append(b)
    del _brueckenhalter[:-30]

    def lauf():
        try:
            erg = fn()
        except Exception as e:
            erg = e
        b.fertig.emit(erg)
    threading.Thread(target=lauf, daemon=True).start()


# =================================================================== Anwendung
class SortiererApp(QApplication):
    def __init__(self, argv):
        super().__init__(argv)
        self.setApplicationName(APP_NAME)
        self.setQuitOnLastWindowClosed(False)
        self.einst = QSettings(str(kern.DATEN_ORDNER / "oberflaeche.ini"), QSettings.IniFormat)
        self.setWindowIcon(QIcon(symbol_pixmap(BLAU)))

    def starten(self):
        """Erst aufrufen, wenn klar ist, dass kein anderer Dateisortierer läuft."""
        self.bruecke = Bruecke()
        self.bruecke.meldung.connect(lambda t, x: self._meldung(t, x, immer=True))
        self.bruecke.status.connect(self._status)
        self.dienst = SortierDienst(melde=lambda t, x: self.bruecke.meldung.emit(t, x),
                                    status_geaendert=lambda: self.bruecke.status.emit())
        self.dienst.start()
        self._sammlung = {}            # Aktion -> Liste von Pfaden (Mehrfachauswahl bündeln)
        self._sammel_timer = QTimer(self, singleShot=True, interval=700,
                                    timeout=self._sammlung_ausfuehren)
        self._dialog_offen = False
        self._tray()
        QTimer.singleShot(5000, lambda: self.update_pruefen(still=True))

    # ------------------------------------------------------------ Befehle
    def befehl(self, aktion, pfade):
        """Befehle aus dem Rechtsklick-Menü oder vom zweiten Programmstart."""
        if aktion in AKTIONEN:
            self._sammlung.setdefault(aktion, []).extend(p for p in pfade if p)
            self._sammel_timer.start()
        elif aktion == "einstellungen":
            self.einstellungen()

    def _sammlung_ausfuehren(self):
        sammlung, self._sammlung = self._sammlung, {}
        for aktion, pfade in sammlung.items():
            pfade = list(dict.fromkeys(pfade))  # doppelte raus, Reihenfolge behalten
            if aktion == "--einsortieren":
                dateien = [p for p in pfade if os.path.isfile(p)]
                self.dienst.sortiere_jetzt(dateien)
                if not self.dienst.cfg.get("benachrichtigung", True):
                    self._meldung(APP_NAME, f"{len(dateien)} Datei(en) werden einsortiert.", immer=True)
            elif aktion == "--ordner":
                for o in pfade:
                    dateien = [str(d) for d in Path(o).iterdir() if d.is_file()] if os.path.isdir(o) else []
                    self.dienst.sortiere_jetzt(dateien)
                    self._meldung(APP_NAME, f"{len(dateien)} Datei(en) aus „{Path(o).name}“ werden "
                                            "einsortiert (soweit der Dateityp passt).", immer=True)
            elif aktion == "--vorschau":
                self.sortier_vorschau([p for p in pfade if os.path.isfile(p)])
            elif aktion == "--regel":
                dateien = [p for p in pfade if os.path.isfile(p)]
                if dateien:
                    self.regel_erstellen(dateien[0])

    # ------------------------------------------------------------ Infobereich
    def _tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        m = QMenu()
        kopf = m.addAction(APP_NAME)
        kopf.setEnabled(False)
        self.t_status = m.addAction("")
        self.t_status.setEnabled(False)
        m.addSeparator()
        m.addAction("Einstellungen, Regeln && Verlauf …", self.einstellungen)
        self.t_pause = m.addAction("Pausieren")
        self.t_pause.setCheckable(True)
        self.t_pause.toggled.connect(self.dienst.setze_pause)
        m.addAction("Letzte Verschiebung rückgängig", self.rueckgaengig)
        m.addAction("Downloads jetzt komplett sortieren", self.dienst.alle_vorhandenen)
        m.addSeparator()
        m.addAction("Sortiert-Ordner öffnen", lambda: oeffne(self.dienst.cfg["_ziel"]))
        m.addAction("Ausgaben-Liste öffnen", lambda: oeffne(
            self.dienst.cfg["_ziel"] / self.dienst.cfg.get("ausgaben_datei", "Ausgaben.xlsx")))
        m.addAction("Protokoll öffnen", lambda: oeffne(kern.LOG_DATEI))
        m.addSeparator()
        m.addAction("Nach Updates suchen", lambda: self.update_pruefen(still=False))
        m.addAction("Beenden", self.beenden)
        self._tray_menue = m
        self.tray.setContextMenu(m)
        self.tray.activated.connect(
            lambda grund: self.einstellungen()
            if grund in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self._status()
        self.tray.show()

    def _status(self):
        d = self.dienst
        farbe = GRAU if d.pausiert else ORANGE if d.nas_fehlt else BLAU
        self.tray.setIcon(QIcon(symbol_pixmap(farbe)))
        self.tray.setToolTip(f"{APP_NAME} – {d.status_text()}")
        self.t_status.setText(d.status_text())
        self.t_pause.blockSignals(True)
        self.t_pause.setChecked(d.pausiert)
        self.t_pause.blockSignals(False)

    def _meldung(self, titel, text, immer=False):
        if immer or self.dienst.cfg.get("benachrichtigung", True):
            self.tray.showMessage(titel, text, self.windowIcon(), 4000)

    # ------------------------------------------------------------ Aktionen
    def rueckgaengig(self):
        self._meldung("Rückgängig", self.dienst.rueckgaengig(), immer=True)

    def einstellungen(self):
        if self._dialog_offen:
            for w in self.topLevelWidgets():
                if w.isVisible() and w.windowTitle().startswith(APP_NAME):
                    w.raise_()
                    w.activateWindow()
            return
        from einstellungen import EinstellungsDialog
        self._dialog_offen = True
        try:
            dlg = EinstellungsDialog(self.dienst, None)
            dlg.setWindowIcon(self.windowIcon())
            dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
            dlg.setWindowFlag(Qt.WindowStaysOnTopHint, False)
            dlg.show()
            dlg.exec()
        finally:
            self._dialog_offen = False
        self.dienst.cfg = kern.lade_config()

    def sortier_vorschau(self, dateien):
        if not dateien:
            return
        cfg = self.dienst.cfg

        def arbeit():
            zeilen = []
            for p in dateien[:20]:
                info = kern.plane(Path(p), cfg)
                if not info:
                    zeilen.append(f"<b>{Path(p).name}</b><br>&nbsp;&nbsp;wird nicht sortiert "
                                  "(Dateityp ist in den Einstellungen ausgeschaltet)")
                    continue
                z = info["ziel"]
                try:
                    z = z.relative_to(cfg["_ziel"])
                except ValueError:
                    pass
                extra = ""
                if info.get("text"):
                    import rechnungen
                    r = rechnungen.analysiere(info)
                    if r:
                        betrag = f"{r['betrag']:.2f} €".replace(".", ",") if r["betrag"] else "?"
                        faellig = r["faellig"].strftime("%d.%m.%Y") if r["faellig"] else "?"
                        extra = f"<br>&nbsp;&nbsp;Rechnung: {betrag}, fällig {faellig}"
                zeilen.append(f"<b>{Path(p).name}</b><br>&nbsp;&nbsp;→ Sortiert\\{z}{extra}")
            return zeilen

        def fertig(zeilen):
            if isinstance(zeilen, Exception):
                QMessageBox.warning(None, APP_NAME, str(zeilen))
                return
            box = QMessageBox(QMessageBox.Information, f"{APP_NAME} – Wohin würde das kommen?",
                              "<br><br>".join(zeilen) + "<br><br>(Noch nichts verschoben.)")
            jetzt = box.addButton("Jetzt einsortieren", QMessageBox.AcceptRole)
            box.addButton("Schließen", QMessageBox.RejectRole)
            box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
            box.exec()
            if box.clickedButton() is jetzt:
                self.dienst.sortiere_jetzt(dateien)
        im_hintergrund(arbeit, fertig)

    def regel_erstellen(self, datei):
        info = kern.plane(Path(datei), self.dienst.cfg) or {}
        vorschlag = info.get("firma") or Path(datei).stem.split(" ")[0]
        wort, ok = QInputDialog.getText(None, f"{APP_NAME} – Neue Regel",
                                        f"Datei: {Path(datei).name}\n\n"
                                        "Suchwort (steht im Dokument oder im Dateinamen):",
                                        text=vorschlag)
        if not ok or not wort.strip():
            return
        ordner, ok = QInputDialog.getText(None, f"{APP_NAME} – Neue Regel",
                                          "In welchen Ordner soll das?", text=info.get("firma") or wort)
        if not ok or not ordner.strip():
            return
        cfg = kern.lade_config_roh()
        cfg["regeln"] = [r for r in cfg.get("regeln", []) if r["suchwort"].lower() != wort.lower()]
        cfg["regeln"].append({"suchwort": wort.strip(), "ordner": ordner.strip()})
        kern.speichere_config_roh(cfg)
        self.dienst.cfg = kern.lade_config()
        if QMessageBox.question(None, APP_NAME, f"Regel gespeichert: „{wort}“ → {ordner}\n\n"
                                                "Datei jetzt gleich danach einsortieren?") == QMessageBox.Yes:
            self.dienst.sortiere_jetzt([datei])

    # ------------------------------------------------------------ Updates
    def update_pruefen(self, still=True, eltern=None, fertig_meldung=None):
        import updater
        if still:
            if not self.dienst.cfg.get("auto_update", True):
                return
            letzte = self.einst.value("update/letzte_pruefung", 0, type=float)
            if time.time() - letzte < 6 * 3600:
                return
        self.einst.setValue("update/letzte_pruefung", time.time())

        def melde(text):
            if fertig_meldung:
                fertig_meldung(text)
            elif not still:
                QMessageBox.information(eltern, "Updates", text)

        def fertig(daten):
            if isinstance(daten, Exception) or not isinstance(daten, dict):
                melde("Konnte nicht nach Updates suchen – keine Internetverbindung?")
                return
            if not daten.get("neuer"):
                melde(f"Du hast die neueste Version ({kern.VERSION}).")
                return
            if fertig_meldung:
                fertig_meldung(f"Version {daten['version']} ist verfügbar.")
            self.update_anbieten(daten, eltern)
        im_hintergrund(updater.pruefe, fertig)

    def update_anbieten(self, daten, eltern=None):
        import updater
        hinweise = daten.get("hinweise") or ""
        frage = (f"Version {daten['version']} ist verfügbar (du hast {kern.VERSION}).\n\n"
                 + (f"Neu:\n{hinweise}\n\n" if hinweise else "")
                 + "Jetzt herunterladen und installieren? Das Programm startet danach neu.")
        if QMessageBox.question(eltern, "Update verfügbar", frage) != QMessageBox.Yes:
            return
        if not updater.kann_selbst_installieren():
            QDesktopServices.openUrl(QUrl(daten["url"]))
            return
        dlg = QProgressDialog("Update wird heruntergeladen …", "Abbrechen", 0, 100, eltern)
        dlg.setWindowTitle("Update")
        dlg.setWindowModality(Qt.ApplicationModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)
        b = Bruecke()
        b.meldung.connect(lambda t, _x: dlg.setValue(int(t)))
        abgebrochen = {"ja": False}
        dlg.canceled.connect(lambda: abgebrochen.update(ja=True))
        stand = {"wert": -1}

        def fortschritt(geladen, gesamt):
            if gesamt:
                wert = int(geladen * 100 / gesamt)
                if wert != stand["wert"]:
                    stand["wert"] = wert
                    b.meldung.emit(str(wert), "")

        def arbeit():
            return updater.herunterladen(daten["url"], fortschritt, lambda: abgebrochen["ja"])

        def fertig(ergebnis):
            dlg.close()
            if isinstance(ergebnis, Exception):
                if not abgebrochen["ja"]:
                    QMessageBox.warning(eltern, "Update", f"Download fehlgeschlagen:\n{ergebnis}")
                return
            updater.installieren_und_neustarten(ergebnis)
            self._meldung("Update", "Wird installiert – das Programm startet gleich neu.", immer=True)
            QTimer.singleShot(800, self.beenden)
        self._update_bruecke = b
        im_hintergrund(arbeit, fertig)

    # ------------------------------------------------------------ Start/Ende
    def erster_start(self):
        """Erster Start – oder Umstellung von der Version mit eigenem Explorer (bis 3.1.1)."""
        if os.name != "nt":
            return
        import standard
        # Ordner sollen wieder im normalen Windows-Explorer aufgehen
        if standard.ist_standard():
            standard.standard_entfernen()
        if standard.autostart_gesetzt():
            standard.autostart_setzen(True)        # Befehl auf das neue Programm umstellen
        if self.einst.value("version4_eingerichtet", False, type=bool):
            return
        self.einst.setValue("version4_eingerichtet", True)
        standard.kontextmenue_setzen()
        neu = not self.einst.value("erster_start_fertig", False, type=bool)
        self.einst.setValue("erster_start_fertig", True)
        if not standard.autostart_gesetzt():
            if QMessageBox.question(None, f"Willkommen beim {APP_NAME}",
                                    "Soll der Dateisortierer mit Windows starten und neue Downloads "
                                    "automatisch im Hintergrund einsortieren?") == QMessageBox.Yes:
                standard.autostart_setzen(True)
        QMessageBox.information(
            None, APP_NAME,
            "Der Dateisortierer läuft jetzt unsichtbar im Hintergrund – Symbol unten rechts in der "
            "Taskleiste (evtl. unter dem kleinen Pfeil ^).\n\n"
            "Du benutzt ganz normal den Windows-Explorer. Per Rechtsklick auf eine Datei findest "
            "du „Dateisortierer“ (unter Windows 11 bei „Weitere Optionen anzeigen“).\n\n"
            + ("Als Nächstes bitte in den Einstellungen den Zielordner festlegen, z. B. auf "
               "deiner NAS." if neu else "Deine Einstellungen und Regeln sind unverändert."))
        if neu:
            self.einstellungen()

    def beenden(self):
        self.dienst.stop()
        self.tray.hide()
        self.quit()


# =================================================================== Start
def logging_einrichten():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s",
                        datefmt="%d.%m.%Y %H:%M:%S",
                        handlers=[logging.FileHandler(kern.LOG_DATEI, encoding="utf-8")]
                        + ([logging.StreamHandler(sys.stdout)] if sys.stdout else []))


def an_laufendes_programm_senden(daten: dict) -> bool:
    s = QLocalSocket()
    s.connectToServer(SERVER_NAME)
    if not s.waitForConnected(500):
        return False
    s.write(json.dumps(daten).encode("utf-8"))
    s.flush()
    s.waitForBytesWritten(1000)
    s.disconnectFromServer()
    return True


def befehl_aus_argumenten(args):
    """--einsortieren DATEI  ->  ("--einsortieren", [DATEI])"""
    for a in AKTIONEN:
        if a in args:
            i = args.index(a)
            return a, [p for p in args[i + 1:] if not p.startswith("--")]
    if "--hintergrund" in args:
        return "hintergrund", []
    return "einstellungen", []


def main():
    args = [a for a in sys.argv[1:] if a]
    aktion, pfade = befehl_aus_argumenten(args)
    app = SortiererApp(sys.argv)
    # Läuft er schon? Dann nur den Befehl schicken und sofort beenden.
    if an_laufendes_programm_senden({"aktion": aktion, "pfade": pfade}):
        return 0

    logging_einrichten()
    app.starten()
    server = QLocalServer(app)
    QLocalServer.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)

    def verbindung():
        sock = server.nextPendingConnection()

        def lesen():
            try:
                daten = json.loads(bytes(sock.readAll()).decode("utf-8") or "{}")
            except ValueError:
                daten = {}
            a = daten.get("aktion", "einstellungen")
            if a != "hintergrund":
                app.befehl(a, daten.get("pfade", []))
        sock.readyRead.connect(lesen)
    server.newConnection.connect(verbindung)

    QTimer.singleShot(600, app.erster_start)
    if aktion in AKTIONEN:
        QTimer.singleShot(900, lambda: app.befehl(aktion, pfade))
    elif aktion == "einstellungen" and app.einst.value("erster_start_fertig", False, type=bool):
        QTimer.singleShot(900, app.einstellungen)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
