# -*- coding: utf-8 -*-
"""Einstellungs-Dialog: Allgemein, Regeln, Verlauf, Windows-Integration."""
import os
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QSpinBox,
                               QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

import kern
import standard

HAKEN = [
    ("pdf_sortieren", "PDFs sortieren"),
    ("word_sortieren", "Word-Dateien sortieren (.docx)"),
    ("excel_sortieren", "Excel-Dateien sortieren (.xlsx)"),
    ("bilder_sortieren", "Bilder nach Jahr/Monat sortieren"),
    ("andere_sortieren", "Weitere Typen sortieren (ZIP, Videos, Musik, 3D-Druck)"),
    ("installer_liegen_lassen", "Installationsdateien (.exe, .msi) in Downloads liegen lassen "
                                "(aus = in den Ordner „Programme“ sortieren)"),
    ("installer_nach_installation_loeschen", "Installationsdateien nach dem Installieren "
                                             "in den Papierkorb verschieben"),
    ("texterkennung", "Eingescannte PDFs per Texterkennung lesen"),
    ("ausgaben_liste", "Rechnungen in die Ausgaben-Liste (Excel) eintragen"),
    ("benachrichtigung", "Benachrichtigung bei jeder einsortierten Datei"),
    ("vorhandene_beim_start_sortieren", "Beim Start auch schon vorhandene Dateien sortieren"),
]


def grau(text):
    l = QLabel(text)
    l.setWordWrap(True)
    l.setStyleSheet("color: gray;")
    return l


class EinstellungsDialog(QDialog):
    def __init__(self, dienst, eltern=None):
        super().__init__(eltern)
        self.dienst = dienst
        self.setWindowTitle(f"Dateisortierer {kern.VERSION} – Einstellungen")
        self.resize(780, 600)
        self.cfg = kern.lade_config_roh()

        tabs = QTabWidget()
        tabs.addTab(self._allgemein(), "Allgemein")
        tabs.addTab(self._regeln(), "Regeln")
        tabs.addTab(self._verlauf(), "Verlauf")
        tabs.addTab(self._email(), "E-Mail")
        tabs.addTab(self._spiegel(), "NAS-Spiegel")
        tabs.addTab(self._windows(), "Windows")
        tabs.addTab(self._updates(), "Updates")

        knoepfe = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        knoepfe.button(QDialogButtonBox.Save).setText("Speichern")
        knoepfe.button(QDialogButtonBox.Close).setText("Schließen")
        knoepfe.accepted.connect(self.speichern)
        knoepfe.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(knoepfe)

    # ------------------------------------------------------------ Allgemein
    def _allgemein(self):
        w = QWidget()
        f = QFormLayout(w)

        self.ordner = QListWidget()
        self.ordner.addItems(self.cfg["ueberwachte_ordner"])
        self.ordner.setMaximumHeight(90)
        zeile = QHBoxLayout()
        zeile.addWidget(self.ordner)
        spalte = QVBoxLayout()
        b = QPushButton("Hinzufügen …")
        b.clicked.connect(self._ordner_dazu)
        spalte.addWidget(b)
        b = QPushButton("Entfernen")
        b.clicked.connect(lambda: [self.ordner.takeItem(self.ordner.row(i))
                                   for i in self.ordner.selectedItems()])
        spalte.addWidget(b)
        spalte.addStretch()
        zeile.addLayout(spalte)
        f.addRow("Überwachte Ordner:", zeile)
        self.c_ganzer_pc = QCheckBox("Ganzen PC überwachen (alle lokalen Laufwerke)")
        self.c_ganzer_pc.setChecked(bool(self.cfg.get("ganzer_pc")))
        f.addRow("", self.c_ganzer_pc)
        f.addRow("", grau("Überall auf dem PC werden nur Dateien einsortiert, die aus dem Internet "
                          "oder einer E-Mail stammen. Selbst gespeicherte Dokumente bleiben, wo sie "
                          "sind. Windows-, Programm- und Systemordner werden nie angefasst."))

        self.ziel = QLineEdit(self.cfg["ziel_ordner"])
        zeile = QHBoxLayout()
        zeile.addWidget(self.ziel)
        b = QPushButton("Durchsuchen …")
        b.clicked.connect(self._ziel_waehlen)
        zeile.addWidget(b)
        b = QPushButton("Verbindung testen")
        b.clicked.connect(self._testen)
        zeile.addWidget(b)
        f.addRow("Zielordner:", zeile)
        f.addRow("", grau("Für die NAS z. B.  \\\\NAS\\Dokumente\\Sortiert  oder  Z:\\Sortiert. "
                          "Ist die NAS aus, bleiben Dateien liegen und werden später automatisch "
                          "einsortiert."))

        self.schema = QLineEdit(self.cfg["namensschema"])
        f.addRow("Dateiname:", self.schema)
        f.addRow("", grau("Platzhalter: {firma} {monat} {monat_nr} {jahr} {tag}  –  "
                          "z. B. „{firma} {jahr}-{monat_nr}“ ergibt „MDCC 2026-06“"))

        box = QGroupBox("Was soll sortiert werden?")
        bl = QVBoxLayout(box)
        self.haken = {}
        for k, text in HAKEN:
            c = QCheckBox(text)
            c.setChecked(bool(self.cfg.get(k)))
            self.haken[k] = c
            bl.addWidget(c)
        zeile = QHBoxLayout()
        self.c_preis = QCheckBox("Warnen, wenn eine Rechnung mindestens")
        self.c_preis.setChecked(bool(self.cfg.get("preiswarnung", True)))
        self.preis_euro = QDoubleSpinBox(suffix=" €", decimals=2, minimum=0.01, maximum=9999)
        self.preis_euro.setValue(float(self.cfg.get("preiswarnung_ab_euro", 2.0)))
        zeile.addWidget(self.c_preis)
        zeile.addWidget(self.preis_euro)
        zeile.addWidget(QLabel("teurer ist als die letzte derselben Firma"))
        zeile.addStretch()
        bl.addLayout(zeile)
        f.addRow(box)
        return w

    def _ordner_dazu(self):
        o = QFileDialog.getExistingDirectory(self, "Ordner zum Überwachen wählen")
        if o:
            self.ordner.addItem(os.path.normpath(o))

    def _ziel_waehlen(self):
        o = QFileDialog.getExistingDirectory(self, "Zielordner wählen (auch auf der NAS möglich)",
                                             str(kern.pfad_aus(self.ziel.text())))
        if o:
            self.ziel.setText(os.path.normpath(o))

    def _testen(self):
        p = kern.pfad_aus(self.ziel.text())
        try:
            p.mkdir(parents=True, exist_ok=True)
            t = p / ".dateisortierer_test"
            t.write_text("ok")
            t.unlink()
            QMessageBox.information(self, "Verbindung testen", f"Alles gut – erreichbar:\n{p}")
        except OSError as e:
            QMessageBox.warning(self, "Verbindung testen",
                                f"Nicht erreichbar:\n{p}\n\n{e}\n\nIst die NAS an und im Explorer "
                                "einmal mit gespeicherten Anmeldedaten geöffnet worden?")

    # ------------------------------------------------------------ Regeln
    def _regeln(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(grau("Steht das Suchwort im Dokument oder im Dateinamen, kommt die Datei in "
                         "diesen Ordner. Regeln haben Vorrang vor der automatischen Erkennung. "
                         "Tipp: Im Explorer per Rechtsklick → Dateisortierer → „Regel aus dieser "
                         "Datei erstellen“."))
        self.tab_regeln = QTableWidget(0, 2)
        self.tab_regeln.setHorizontalHeaderLabels(["Suchwort", "Ordner / Firmenname"])
        self.tab_regeln.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab_regeln.verticalHeader().hide()
        for r in self.cfg.get("regeln", []):
            self._regel_zeile(r["suchwort"], r["ordner"])
        l.addWidget(self.tab_regeln)
        z = QHBoxLayout()
        b = QPushButton("Neue Regel")
        b.clicked.connect(lambda: (self._regel_zeile("", ""),
                                   self.tab_regeln.editItem(self.tab_regeln.item(
                                       self.tab_regeln.rowCount() - 1, 0))))
        z.addWidget(b)
        b = QPushButton("Markierte löschen")
        b.clicked.connect(lambda: [self.tab_regeln.removeRow(r) for r in sorted(
            {i.row() for i in self.tab_regeln.selectedItems()}, reverse=True)])
        z.addWidget(b)
        z.addStretch()
        l.addLayout(z)
        return w

    def _regel_zeile(self, wort, ordner):
        r = self.tab_regeln.rowCount()
        self.tab_regeln.insertRow(r)
        self.tab_regeln.setItem(r, 0, QTableWidgetItem(wort))
        self.tab_regeln.setItem(r, 1, QTableWidgetItem(ordner))

    # ------------------------------------------------------------ Verlauf
    def _verlauf(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.tab_verlauf = QTableWidget(0, 3)
        self.tab_verlauf.setHorizontalHeaderLabels(["Zeit", "Ursprünglich", "Jetzt hier"])
        self.tab_verlauf.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tab_verlauf.setColumnWidth(0, 140)
        self.tab_verlauf.setColumnWidth(1, 200)
        self.tab_verlauf.verticalHeader().hide()
        self.tab_verlauf.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab_verlauf.setSelectionBehavior(QAbstractItemView.SelectRows)
        l.addWidget(self.tab_verlauf)
        z = QHBoxLayout()
        b = QPushButton("Markierte rückgängig machen")
        b.clicked.connect(self._rueck)
        z.addWidget(b)
        b = QPushButton("Ordner öffnen")
        b.clicked.connect(self._verlauf_oeffnen)
        z.addWidget(b)
        b = QPushButton("Aktualisieren")
        b.clicked.connect(self._verlauf_laden)
        z.addWidget(b)
        z.addStretch()
        l.addLayout(z)
        self._verlauf_laden()
        return w

    def _verlauf_laden(self):
        self.tab_verlauf.setRowCount(0)
        for e in reversed(kern.lade_verlauf()["eintraege"]):
            r = self.tab_verlauf.rowCount()
            self.tab_verlauf.insertRow(r)
            for s, text in enumerate((e["zeit"], Path(e["von"]).name, e["nach"])):
                it = QTableWidgetItem(text)
                it.setData(Qt.UserRole, e["id"])
                self.tab_verlauf.setItem(r, s, it)

    def _markierte_ids(self):
        zeilen = sorted({i.row() for i in self.tab_verlauf.selectedItems()})
        return [self.tab_verlauf.item(r, 0).data(Qt.UserRole) for r in zeilen]

    def _rueck(self):
        ids = self._markierte_ids()
        if not ids:
            QMessageBox.information(self, "Rückgängig", "Bitte zuerst einen Eintrag markieren.")
            return
        meldungen = [self.dienst.rueckgaengig(i) for i in ids]
        self._verlauf_laden()
        QMessageBox.information(self, "Rückgängig", "\n".join(meldungen))

    def _verlauf_oeffnen(self):
        zeilen = sorted({i.row() for i in self.tab_verlauf.selectedItems()})
        if zeilen:
            ordner = Path(self.tab_verlauf.item(zeilen[0], 2).text()).parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(ordner)))

    # ------------------------------------------------------------ E-Mail
    def _email(self):
        import email_abruf
        w = QWidget()
        f = QFormLayout(w)
        self.c_email = QCheckBox("Rechnungen und Dokumente aus dem E-Mail-Postfach holen")
        self.c_email.setChecked(bool(self.cfg.get("email_aktiv")))
        f.addRow(self.c_email)
        f.addRow("", grau("Anhänge (PDF, Word, Excel) werden geholt und wie Downloads einsortiert. "
                          "Deine E-Mails bleiben dabei unverändert."))
        self.anbieter = QComboBox()
        self.anbieter.addItems(list(email_abruf.ANBIETER))
        self.anbieter.setCurrentIndex(-1)
        for name, (server, _p) in email_abruf.ANBIETER.items():
            if server and server == self.cfg.get("email_server"):
                self.anbieter.setCurrentText(name)
        self.anbieter.currentTextChanged.connect(self._anbieter_gewaehlt)
        f.addRow("Anbieter:", self.anbieter)
        self.e_server = QLineEdit(self.cfg.get("email_server", ""))
        self.e_server.setPlaceholderText("z. B. imap.gmx.net")
        self.e_port = QSpinBox(minimum=1, maximum=65535)
        self.e_port.setValue(int(self.cfg.get("email_port") or 993))
        z = QHBoxLayout()
        z.addWidget(self.e_server)
        z.addWidget(QLabel("Port:"))
        z.addWidget(self.e_port)
        f.addRow("IMAP-Server:", z)
        self.e_benutzer = QLineEdit(self.cfg.get("email_benutzer", ""))
        self.e_benutzer.setPlaceholderText("deine E-Mail-Adresse")
        f.addRow("Benutzername:", self.e_benutzer)
        self.e_passwort = QLineEdit()
        self.e_passwort.setEchoMode(QLineEdit.Password)
        gespeichert = bool(self.cfg.get("email_benutzer")) and bool(
            email_abruf.passwort_lesen(self.cfg.get("email_benutzer", "")))
        self.e_passwort.setPlaceholderText("gespeichert – nur zum Ändern eingeben" if gespeichert
                                           else "Passwort")
        f.addRow("Passwort:", self.e_passwort)
        f.addRow("", grau("Das Passwort liegt sicher in der Windows-Anmeldeinformationsverwaltung, "
                          "nicht in einer Datei. Bei Gmail und iCloud brauchst du ein App-Passwort. "
                          "Bei GMX und WEB.DE muss „POP3/IMAP-Zugriff“ in den Einstellungen des "
                          "Postfachs erlaubt sein."))
        self.e_ordner = QLineEdit(self.cfg.get("email_ordner") or "INBOX")
        f.addRow("Postfach-Ordner:", self.e_ordner)
        self.e_absender = QLineEdit(self.cfg.get("email_absender", ""))
        self.e_absender.setPlaceholderText("leer = alle E-Mails; z. B. mdcc, stadtwerke, amazon")
        f.addRow("Nur von:", self.e_absender)
        f.addRow("", grau("Mehrere Wörter mit Komma trennen. Geprüft werden Absender und Betreff."))
        self.e_intervall = QSpinBox(minimum=5, maximum=1440, suffix=" Minuten")
        self.e_intervall.setValue(int(self.cfg.get("email_intervall_min") or 15))
        f.addRow("Abrufen alle:", self.e_intervall)
        z = QHBoxLayout()
        b = QPushButton("Verbindung testen")
        b.clicked.connect(self._email_testen)
        z.addWidget(b)
        b = QPushButton("Jetzt abrufen")
        b.clicked.connect(self._email_jetzt)
        z.addWidget(b)
        z.addStretch()
        f.addRow(z)
        self.e_status = QLabel("")
        self.e_status.setWordWrap(True)
        f.addRow(self.e_status)
        return w

    def _anbieter_gewaehlt(self, name):
        import email_abruf
        server, port = email_abruf.ANBIETER.get(name, ("", 993))
        if server:
            self.e_server.setText(server)
        self.e_port.setValue(port)

    def _email_cfg(self):
        cfg = dict(self.cfg)
        cfg.update(email_server=self.e_server.text().strip(), email_port=self.e_port.value(),
                   email_benutzer=self.e_benutzer.text().strip(),
                   email_ordner=self.e_ordner.text().strip() or "INBOX")
        return cfg

    def _email_testen(self):
        import email_abruf
        from PySide6.QtWidgets import QApplication
        self.e_status.setText("Verbinde …")
        QApplication.processEvents()
        try:
            self.e_status.setText("✔ " + email_abruf.verbindung_testen(
                self._email_cfg(), self.e_passwort.text() or None))
        except Exception as ex:
            self.e_status.setText(f"✘ Hat nicht geklappt: {ex}")

    def _email_jetzt(self):
        self._passwort_sichern()
        self.speichern(still=True)
        from PySide6.QtCore import QTimer
        ergebnis = {}
        self.e_status.setText("Rufe ab …")
        self.dienst.cfg = kern.lade_config()
        self.dienst.email_abrufen(lambda t: ergebnis.update(text=t))

        def pruefen():
            if "text" in ergebnis:
                self.e_status.setText(ergebnis["text"])
            else:
                QTimer.singleShot(500, pruefen)
        QTimer.singleShot(500, pruefen)

    def _passwort_sichern(self):
        import email_abruf
        pw, benutzer = self.e_passwort.text(), self.e_benutzer.text().strip()
        if pw and benutzer:
            try:
                email_abruf.passwort_speichern(benutzer, pw)
                self.e_passwort.clear()
                self.e_passwort.setPlaceholderText("gespeichert – nur zum Ändern eingeben")
            except Exception as ex:
                QMessageBox.warning(self, "Passwort", f"Konnte nicht gespeichert werden:\n{ex}")

    # ------------------------------------------------------------ NAS-Spiegel
    def _spiegel(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(grau("Ordner vom PC werden laufend auf die NAS kopiert: Neue und geänderte "
                         "Dateien landen sofort dort, dazu alle 30 Minuten ein kompletter Abgleich "
                         "(z. B. wenn die NAS aus war)."))
        self.tab_spiegel = QTableWidget(0, 2)
        self.tab_spiegel.setHorizontalHeaderLabels(["Ordner auf dem PC", "Ziel auf der NAS"])
        self.tab_spiegel.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab_spiegel.verticalHeader().hide()
        self.tab_spiegel.setSelectionBehavior(QAbstractItemView.SelectRows)
        for p in self.cfg.get("spiegel", []) or []:
            self._spiegel_zeile(p.get("quelle", ""), p.get("ziel", ""))
        l.addWidget(self.tab_spiegel)
        z = QHBoxLayout()
        b = QPushButton("Ordner hinzufügen …")
        b.clicked.connect(self._spiegel_dazu)
        z.addWidget(b)
        b = QPushButton("Markierte entfernen")
        b.clicked.connect(lambda: [self.tab_spiegel.removeRow(r) for r in sorted(
            {i.row() for i in self.tab_spiegel.selectedItems()}, reverse=True)])
        z.addWidget(b)
        b = QPushButton("Jetzt abgleichen")
        b.clicked.connect(self._spiegel_jetzt)
        z.addWidget(b)
        z.addStretch()
        l.addLayout(z)
        self.c_spiegel_loeschen = QCheckBox("Dateien, die ich auf dem PC lösche, auch auf der NAS löschen")
        self.c_spiegel_loeschen.setChecked(bool(self.cfg.get("spiegel_loeschen")))
        l.addWidget(self.c_spiegel_loeschen)
        l.addWidget(grau("Aus (empfohlen): Die NAS behält alles – auch was du am PC versehentlich "
                         "löschst. An: PC und NAS bleiben genau gleich."))
        self.s_status = QLabel(self.dienst.spiegel.status if hasattr(self.dienst, "spiegel") else "")
        l.addWidget(self.s_status)
        return w

    def _spiegel_zeile(self, quelle, ziel):
        r = self.tab_spiegel.rowCount()
        self.tab_spiegel.insertRow(r)
        self.tab_spiegel.setItem(r, 0, QTableWidgetItem(quelle))
        self.tab_spiegel.setItem(r, 1, QTableWidgetItem(ziel))

    def _spiegel_dazu(self):
        q = QFileDialog.getExistingDirectory(self, "Welcher Ordner auf dem PC soll gespiegelt werden?")
        if not q:
            return
        start = str(kern.pfad_aus(self.ziel.text()).parent)
        z = QFileDialog.getExistingDirectory(self, "Wohin auf der NAS? (Ziel-Ordner wählen)", start)
        if not z:
            return
        q, z = os.path.normpath(q), os.path.normpath(z)
        if os.path.normcase(z).startswith(os.path.normcase(q) + os.sep) or \
                os.path.normcase(z) == os.path.normcase(q):
            QMessageBox.warning(self, "NAS-Spiegel", "Das Ziel darf nicht im Ordner selbst liegen.")
            return
        # Ordnername anhängen, damit z. B. Dokumente -> \\NAS\Backup\Dokumente landet
        if Path(z).name.lower() != Path(q).name.lower():
            z = str(Path(z) / Path(q).name)
        self._spiegel_zeile(q, z)

    def _spiegel_jetzt(self):
        self.speichern(still=True)
        import threading
        cfg = kern.lade_config()
        self.dienst.spiegel.starten(cfg)
        self.s_status.setText("Abgleich läuft im Hintergrund …")
        threading.Thread(target=self.dienst.spiegel.abgleich, daemon=True).start()

    # ------------------------------------------------------------ Windows
    def _windows(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.c_menue = QCheckBox("„Dateisortierer“ im Rechtsklick-Menü des Windows-Explorers anzeigen")
        self.c_menue.setChecked(standard.ist_kontextmenue())
        l.addWidget(self.c_menue)
        l.addWidget(grau("Rechtsklick auf eine Datei → Dateisortierer → Jetzt einsortieren, "
                         "„Wohin würde das kommen?“ oder „Regel aus dieser Datei erstellen“. "
                         "Rechtsklick auf eine freie Fläche im Ordner → alle Dateien hier "
                         "einsortieren. Unter Windows 11 steht das bei „Weitere Optionen anzeigen“."))
        l.addSpacing(16)
        self.c_autostart = QCheckBox("Mit Windows starten (im Hintergrund sortieren)")
        self.c_autostart.setChecked(standard.autostart_gesetzt())
        l.addWidget(self.c_autostart)
        if os.name != "nt":
            for c in (self.c_menue, self.c_autostart):
                c.setEnabled(False)
            l.addWidget(grau("(Nur unter Windows verfügbar.)"))
        l.addSpacing(16)
        l.addWidget(grau(f"Einstellungen und Verlauf liegen in:  {kern.DATEN_ORDNER}"))
        l.addStretch()
        return w

    # ------------------------------------------------------------ Updates
    def _updates(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(QLabel(f"<b>Installierte Version: {kern.VERSION}</b>"))
        l.addSpacing(8)
        self.c_auto_update = QCheckBox("Automatisch nach Updates suchen (beim Start)")
        self.c_auto_update.setChecked(bool(self.cfg.get("auto_update", True)))
        l.addWidget(self.c_auto_update)
        l.addSpacing(8)
        b = QPushButton("Jetzt nach Updates suchen")
        b.clicked.connect(self._update_suchen)
        b.setMaximumWidth(260)
        l.addWidget(b)
        self.update_status = QLabel("")
        l.addWidget(self.update_status)
        l.addSpacing(8)
        l.addWidget(grau("Gibt es eine neue Version, wird sie heruntergeladen und installiert. "
                         "Das Programm startet danach von selbst neu. Einstellungen, Regeln und "
                         "Verlauf bleiben erhalten."))
        l.addStretch()
        return w

    def _update_suchen(self):
        from PySide6.QtWidgets import QApplication
        self.update_status.setText("Suche …")
        app = QApplication.instance()
        if hasattr(app, "update_pruefen"):
            app.update_pruefen(still=False, eltern=self,
                               fertig_meldung=self.update_status.setText)
        else:
            self.update_status.setText("Nur im laufenden Programm möglich.")

    # ------------------------------------------------------------ Speichern
    def speichern(self, still=False):
        ordner = [self.ordner.item(i).text() for i in range(self.ordner.count())]
        if not ordner:
            QMessageBox.warning(self, "Speichern", "Mindestens ein überwachter Ordner wird gebraucht.")
            return
        schema = self.schema.text().strip() or "{firma} {monat} {jahr}"
        try:
            schema.format(firma="X", monat="Juni", monat_nr="06", jahr=2026, tag="01")
        except (KeyError, IndexError, ValueError):
            QMessageBox.warning(self, "Speichern", "Im Dateinamen ist ein unbekannter Platzhalter.")
            return
        self.cfg["ueberwachte_ordner"] = ordner
        self.cfg["ziel_ordner"] = self.ziel.text().strip()
        self.cfg["namensschema"] = schema
        for k, c in self.haken.items():
            self.cfg[k] = c.isChecked()
        self.cfg["auto_update"] = self.c_auto_update.isChecked()
        self.cfg["ganzer_pc"] = self.c_ganzer_pc.isChecked()
        self.cfg["preiswarnung"] = self.c_preis.isChecked()
        self.cfg["preiswarnung_ab_euro"] = self.preis_euro.value()
        self._passwort_sichern()
        for k, v in self._email_cfg().items():
            if k.startswith("email_"):
                self.cfg[k] = v
        self.cfg["email_aktiv"] = self.c_email.isChecked()
        self.cfg["email_absender"] = self.e_absender.text().strip()
        self.cfg["email_intervall_min"] = self.e_intervall.value()
        spiegel = []
        for r in range(self.tab_spiegel.rowCount()):
            q = (self.tab_spiegel.item(r, 0) or QTableWidgetItem("")).text().strip()
            z = (self.tab_spiegel.item(r, 1) or QTableWidgetItem("")).text().strip()
            if q and z:
                spiegel.append({"quelle": q, "ziel": z})
        self.cfg["spiegel"] = spiegel
        self.cfg["spiegel_loeschen"] = self.c_spiegel_loeschen.isChecked()
        regeln = []
        for r in range(self.tab_regeln.rowCount()):
            wort = (self.tab_regeln.item(r, 0) or QTableWidgetItem("")).text().strip()
            ziel = (self.tab_regeln.item(r, 1) or QTableWidgetItem("")).text().strip()
            if wort and ziel:
                regeln.append({"suchwort": wort, "ordner": ziel})
        self.cfg["regeln"] = regeln
        kern.speichere_config_roh(self.cfg)

        if os.name == "nt":
            try:
                if self.c_menue.isChecked() != standard.ist_kontextmenue():
                    standard.kontextmenue_setzen() if self.c_menue.isChecked() \
                        else standard.kontextmenue_entfernen()
                if self.c_autostart.isChecked() != standard.autostart_gesetzt():
                    standard.autostart_setzen(self.c_autostart.isChecked())
            except OSError as e:
                QMessageBox.warning(self, "Windows-Einstellungen", f"Konnte nicht gesetzt werden:\n{e}")
        if not still:
            QMessageBox.information(self, "Gespeichert", "Gespeichert.")
            self.accept()
