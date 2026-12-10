# -*- coding: utf-8 -*-
"""Einstellungs-Dialog: Allgemein, Regeln, Verlauf, Windows-Integration."""
import os
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox,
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
        self.setWindowTitle("Dateisortierer – Einstellungen")
        self.resize(780, 600)
        self.cfg = kern.lade_config_roh()

        tabs = QTabWidget()
        tabs.addTab(self._allgemein(), "Allgemein")
        tabs.addTab(self._regeln(), "Regeln")
        tabs.addTab(self._verlauf(), "Verlauf")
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

    # ------------------------------------------------------------ Windows
    def _windows(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.c_standard = QCheckBox("Ordner immer mit dem Dateisortierer-Explorer öffnen "
                                    "(statt Windows-Explorer)")
        self.c_standard.setChecked(standard.ist_standard())
        l.addWidget(self.c_standard)
        l.addWidget(grau("Doppelklicks auf Ordner und Laufwerke – z. B. auf dem Desktop oder "
                         "„Ordner öffnen“ in anderen Programmen – öffnen dann dieses Programm. "
                         "Die Taste Win+E und das Explorer-Symbol in der Taskleiste starten "
                         "weiterhin den Windows-Explorer. Haken entfernen = alles wie vorher."))
        l.addSpacing(16)
        self.c_autostart = QCheckBox("Mit Windows starten (im Hintergrund sortieren)")
        self.c_autostart.setChecked(standard.autostart_gesetzt())
        l.addWidget(self.c_autostart)
        if os.name != "nt":
            for c in (self.c_standard, self.c_autostart):
                c.setEnabled(False)
            l.addWidget(grau("(Nur unter Windows verfügbar.)"))
        l.addSpacing(16)
        l.addWidget(QLabel(f"Version {kern.VERSION}"))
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
    def speichern(self):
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
                if self.c_standard.isChecked() != standard.ist_standard():
                    standard.als_standard_setzen() if self.c_standard.isChecked() \
                        else standard.standard_entfernen()
                if self.c_autostart.isChecked() != standard.autostart_gesetzt():
                    standard.autostart_setzen(self.c_autostart.isChecked())
            except OSError as e:
                QMessageBox.warning(self, "Windows-Einstellungen", f"Konnte nicht gesetzt werden:\n{e}")
        QMessageBox.information(self, "Gespeichert", "Gespeichert.")
        self.accept()
