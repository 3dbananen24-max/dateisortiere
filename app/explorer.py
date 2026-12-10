# -*- coding: utf-8 -*-
"""
Dateisortierer-Explorer
Ein Dateimanager im Stil des Windows-Explorers mit eingebautem automatischem Sortieren.

  explorer.py                 Fenster öffnen
  explorer.py "C:\\Ordner"     diesen Ordner öffnen (läuft das Programm schon: neuer Tab)
  explorer.py --hintergrund   nur im Infobereich (Taskleiste) starten
"""
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import (QDir, QFileInfo, QModelIndex, QObject, QSettings, QSize,  # noqa: E402
                            QStandardPaths, QStorageInfo, Qt, QTimer, QUrl, Signal, QMimeData,
                            QByteArray)
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence,  # noqa
                           QPainter, QPixmap, QPolygon, QImage, QGuiApplication)
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCompleter,  # noqa: E402
                               QFileSystemModel, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListView, QMainWindow, QMenu, QMessageBox, QSizePolicy,
                               QSplitter, QStackedWidget, QStyle, QSystemTrayIcon, QTabWidget,
                               QToolBar, QToolButton, QTreeView, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget, QFileIconProvider)

import kern  # noqa: E402
from sortierdienst import SortierDienst  # noqa: E402

log = logging.getLogger("dateisortierer")
APP_NAME = "Dateisortierer"
SERVER_NAME = "dateisortierer-explorer-" + (os.environ.get("USERNAME") or os.environ.get("USER") or "x")
DIESER_PC = ""  # leerer Pfad = Laufwerksübersicht
GITHUB = "https://github.com/3dbananen24-max/dateisortiere"


# =================================================================== Hilfen
def groesse_text(n):
    for einheit in ("Bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or einheit == "TB":
            return f"{n:.0f} {einheit}" if einheit == "Bytes" else f"{n:.1f} {einheit}".replace(".", ",")
        n /= 1024


def oeffne_extern(pfad):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(pfad)))


def windows_eigenschaften(pfad) -> bool:
    """Zeigt den echten Windows-Eigenschaften-Dialog."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong),
                    ("hwnd", wintypes.HANDLE), ("lpVerb", ctypes.c_wchar_p),
                    ("lpFile", ctypes.c_wchar_p), ("lpParameters", ctypes.c_wchar_p),
                    ("lpDirectory", ctypes.c_wchar_p), ("nShow", ctypes.c_int),
                    ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", ctypes.c_wchar_p), ("hKeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE),
                    ("hProcess", wintypes.HANDLE)]
    sei = SHELLEXECUTEINFO()
    sei.cbSize = ctypes.sizeof(sei)
    sei.fMask = 0x0000000C  # SEE_MASK_INVOKEIDLIST
    sei.lpVerb = "properties"
    sei.lpFile = str(pfad)
    sei.nShow = 1
    return bool(ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)))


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


def im_hintergrund(fn, danach=None):
    b = Bruecke()
    if danach:
        b.fertig.connect(danach)

    def lauf():
        try:
            erg = fn()
        except Exception as e:
            erg = e
        b.fertig.emit(erg)
    threading.Thread(target=lauf, daemon=True).start()
    im_hintergrund._halte = getattr(im_hintergrund, "_halte", [])[-20:] + [b]


# =================================================================== Modell
class DateiModell(QFileSystemModel):
    KOPF = ["Name", "Größe", "Typ", "Änderungsdatum"]

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and index.column() == 1:
            if self.isDir(index):
                return ""
            return groesse_text(self.size(index))
        if role == Qt.DisplayRole and index.column() == 3:
            return self.lastModified(index).toString("dd.MM.yyyy HH:mm")
        if role == Qt.TextAlignmentRole and index.column() == 1:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return super().data(index, role)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole and section < 4:
            return self.KOPF[section]
        return super().headerData(section, orientation, role)


# =================================================================== Ein Tab
class OrdnerAnsicht(QWidget):
    pfad_geaendert = Signal(str)
    auswahl_geaendert = Signal()

    def __init__(self, fenster, pfad, versteckte=False):
        super().__init__()
        self.fenster = fenster
        self.zurueck, self.vor = [], []
        self.pfad = None

        self.modell = DateiModell(self)
        self.modell.setReadOnly(False)            # Umbenennen (F2) und Ziehen & Ablegen
        self.modell.setNameFilterDisables(False)
        self.setze_versteckte(versteckte)
        self.modell.setRootPath(DIESER_PC)
        self.modell.directoryLoaded.connect(lambda _: self.auswahl_geaendert.emit())

        self.details = QTreeView()
        self.details.setModel(self.modell)
        self.details.setRootIsDecorated(False)
        self.details.setItemsExpandable(False)
        self.details.setUniformRowHeights(True)
        self.details.setSortingEnabled(True)
        self.details.sortByColumn(0, Qt.AscendingOrder)
        self.details.setColumnWidth(0, 340)
        self.details.setColumnWidth(1, 90)
        self.details.setColumnWidth(2, 140)
        self.details.header().moveSection(3, 1)   # wie im Explorer: Name, Datum, Typ, Größe
        self.details.header().moveSection(3, 2)

        self.symbole = QListView()
        self.symbole.setModel(self.modell)
        self.symbole.setViewMode(QListView.IconMode)
        self.symbole.setIconSize(QSize(64, 64))
        self.symbole.setGridSize(QSize(110, 100))
        self.symbole.setResizeMode(QListView.Adjust)
        self.symbole.setWordWrap(True)
        self.symbole.setMovement(QListView.Static)
        self.symbole.setUniformItemSizes(True)

        for v in (self.details, self.symbole):
            v.setSelectionMode(QAbstractItemView.ExtendedSelection)
            v.setDragDropMode(QAbstractItemView.DragDrop)
            v.setDefaultDropAction(Qt.MoveAction)
            v.setDragEnabled(True)
            v.setAcceptDrops(True)
            v.setDropIndicatorShown(True)
            v.setEditTriggers(QAbstractItemView.EditKeyPressed | QAbstractItemView.SelectedClicked)
            v.setContextMenuPolicy(Qt.CustomContextMenu)
            v.customContextMenuRequested.connect(self.kontextmenue)
            v.doubleClicked.connect(self.oeffnen_index)
            v.selectionModel().selectionChanged.connect(lambda *_: self.auswahl_geaendert.emit())

        self.stapel = QStackedWidget()
        self.stapel.addWidget(self.details)
        self.stapel.addWidget(self.symbole)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.stapel)
        self.gehe_zu(pfad, verlauf=False)

    # ------------------------------------------------------------ Ansicht
    @property
    def ansicht(self):
        return self.stapel.currentWidget()

    def setze_modus(self, symbole: bool):
        self.stapel.setCurrentIndex(1 if symbole else 0)

    def setze_versteckte(self, an: bool):
        f = QDir.AllEntries | QDir.NoDotAndDotDot | QDir.AllDirs | QDir.Drives
        if an:
            f |= QDir.Hidden | QDir.System
        self.modell.setFilter(f)

    def titel(self):
        if not self.pfad:
            return "Dieser PC"
        p = Path(self.pfad)
        return p.name or self.pfad

    def suche(self, text):
        self.modell.setNameFilters([f"*{text}*"] if text else [])

    # ------------------------------------------------------------ Navigation
    def gehe_zu(self, pfad, verlauf=True):
        pfad = "" if pfad in (None, "", "Dieser PC") else os.path.normpath(os.path.expandvars(pfad))
        if pfad and not os.path.isdir(pfad):
            if os.path.isfile(pfad):
                oeffne_extern(pfad)
            else:
                QMessageBox.warning(self, APP_NAME, f"Ordner nicht gefunden:\n{pfad}")
            return False
        if verlauf and self.pfad is not None and pfad != self.pfad:
            self.zurueck.append(self.pfad)
            self.vor.clear()
        self.pfad = pfad
        self.modell.setRootPath(pfad)
        idx = self.modell.index(pfad) if pfad else QModelIndex()
        self.details.setRootIndex(idx)
        self.symbole.setRootIndex(idx)
        self.pfad_geaendert.emit(pfad)
        return True

    def zurueck_gehen(self):
        if self.zurueck:
            self.vor.append(self.pfad)
            self.gehe_zu(self.zurueck.pop(), verlauf=False)

    def vor_gehen(self):
        if self.vor:
            self.zurueck.append(self.pfad)
            self.gehe_zu(self.vor.pop(), verlauf=False)

    def hoch(self):
        if not self.pfad:
            return
        eltern = os.path.dirname(self.pfad.rstrip("\\/"))
        if eltern == self.pfad.rstrip("\\/") or not eltern or self.pfad.startswith("\\\\") and \
                eltern.count("\\") < 3:
            eltern = ""
        self.gehe_zu(eltern)

    def oeffnen_index(self, idx):
        pfad = self.modell.filePath(idx)
        if self.modell.isDir(idx):
            self.gehe_zu(pfad)
        else:
            oeffne_extern(pfad)

    # ------------------------------------------------------------ Auswahl
    def ausgewaehlt(self):
        sm = self.ansicht.selectionModel()
        return [self.modell.filePath(i) for i in sm.selectedIndexes() if i.column() == 0]

    def aktueller_index(self):
        return self.ansicht.currentIndex()

    def alles_markieren(self):
        self.ansicht.selectAll()

    # ------------------------------------------------------------ Kontextmenü
    def kontextmenue(self, pos):
        f = self.fenster
        idx = self.ansicht.indexAt(pos)
        if idx.isValid() and not self.ansicht.selectionModel().isSelected(idx):
            self.ansicht.setCurrentIndex(idx)
        auswahl = self.ausgewaehlt() if idx.isValid() else []
        m = QMenu(self)
        if auswahl:
            erster = auswahl[0]
            m.addAction("Öffnen", lambda: [self.oeffnen_index(self.modell.index(p)) for p in auswahl])
            if os.path.isdir(erster):
                m.addAction("In neuem Tab öffnen", lambda: f.neuer_tab(erster))
                m.addAction("An Schnellzugriff anheften", lambda: f._favorit(erster, True))
            elif os.name == "nt":
                m.addAction("Öffnen mit …", lambda: subprocess.Popen(
                    ["rundll32.exe", "shell32.dll,OpenAs_RunDLL", erster]))
            m.addSeparator()
            dateien = [p for p in auswahl if os.path.isfile(p)]
            if dateien:
                s = m.addMenu(QIcon(symbol_pixmap(QColor(47, 120, 220), 32)), "Dateisortierer")
                s.addAction("Jetzt einsortieren", lambda: f.jetzt_einsortieren(dateien))
                s.addAction("Wohin würde das kommen? (Vorschau)", lambda: f.sortier_vorschau(dateien))
                s.addAction("Regel aus dieser Datei erstellen …", lambda: f.regel_erstellen(dateien[0]))
            m.addSeparator()
            m.addAction(f.a_ausschneiden)
            m.addAction(f.a_kopieren)
            if os.path.isdir(erster) and len(auswahl) == 1:
                m.addAction("Einfügen in diesen Ordner", lambda: f.einfuegen(erster))
            m.addSeparator()
            m.addAction(f.a_umbenennen)
            m.addAction(f.a_loeschen)
            m.addSeparator()
            m.addAction("Als Pfad kopieren", lambda: QApplication.clipboard().setText(
                "\n".join(f'"{p}"' for p in auswahl)))
            if os.name == "nt":
                m.addAction("Im Windows-Explorer zeigen",
                            lambda: subprocess.Popen(f'explorer.exe /select,"{erster}"'))
            m.addAction("Eigenschaften", lambda: f.eigenschaften(erster))
        else:
            ansicht = m.addMenu("Ansicht")
            ansicht.addAction(f.a_details)
            ansicht.addAction(f.a_symbole)
            m.addAction(f.a_aktualisieren)
            m.addSeparator()
            m.addAction(f.a_einfuegen)
            m.addAction(f.a_neuer_ordner)
            m.addSeparator()
            if self.pfad:
                m.addAction("Pfad kopieren", lambda: QApplication.clipboard().setText(self.pfad))
                if os.name == "nt":
                    m.addAction("Terminal hier öffnen",
                                lambda: subprocess.Popen(["cmd.exe", "/K"], cwd=self.pfad,
                                                         creationflags=0x10))
                m.addAction("Eigenschaften", lambda: f.eigenschaften(self.pfad))
        m.exec(self.ansicht.viewport().mapToGlobal(pos))


# =================================================================== Vorschau
class Vorschau(QWidget):
    def __init__(self):
        super().__init__()
        self.bild = QLabel(alignment=Qt.AlignCenter)
        self.bild.setMinimumHeight(160)
        self.bild.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.info = QLabel(wordWrap=True, alignment=Qt.AlignTop | Qt.AlignLeft)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay = QVBoxLayout(self)
        lay.addWidget(self.bild, 3)
        lay.addWidget(self.info, 1)
        self.icons = QFileIconProvider()
        self.zeige(None)

    def zeige(self, pfad):
        if not pfad:
            self.bild.setPixmap(QPixmap())
            self.bild.setText("Wählen Sie eine Datei aus,\num eine Vorschau anzuzeigen.")
            self.info.setText("")
            return
        fi = QFileInfo(pfad)
        pm = None
        endung = fi.suffix().lower()
        breite = max(self.bild.width(), 200)
        try:
            if fi.isFile() and ("." + endung) in kern.BILD_TYPEN:
                img = QImage(pfad)
                if not img.isNull():
                    pm = QPixmap.fromImage(img)
            elif fi.isFile() and endung == "pdf":
                import pypdfium2 as pdfium
                pdf = pdfium.PdfDocument(pfad)
                bild = pdf[0].render(scale=1.2).to_pil()
                pdf.close()
                daten = bild.convert("RGB").tobytes("raw", "RGB")
                img = QImage(daten, bild.width, bild.height, bild.width * 3, QImage.Format_RGB888)
                pm = QPixmap.fromImage(img.copy())
            elif fi.isFile() and endung in ("txt", "log", "md", "csv", "json", "ini", "py", "xml"):
                with open(pfad, encoding="utf-8", errors="replace") as fh:
                    self.bild.setPixmap(QPixmap())
                    self.bild.setText(fh.read(2500))
                    self.bild.setAlignment(Qt.AlignTop | Qt.AlignLeft)
                    self.bild.setWordWrap(True)
        except Exception:
            pm = None
        if pm is None and not self.bild.text():
            pm = self.icons.icon(fi).pixmap(96, 96)
        if pm is not None:
            self.bild.setAlignment(Qt.AlignCenter)
            self.bild.setText("")
            self.bild.setPixmap(pm.scaled(breite, max(self.bild.height(), 200),
                                          Qt.KeepAspectRatio, Qt.SmoothTransformation))
        zeilen = [f"<b>{fi.fileName() or pfad}</b>"]
        if fi.isFile():
            zeilen.append(f"Größe: {groesse_text(fi.size())}")
        zeilen.append(f"Geändert: {fi.lastModified().toString('dd.MM.yyyy HH:mm')}")
        self.info.setText("<br>".join(zeilen))

    def leeren_text(self):
        self.bild.setText("")


# =================================================================== Hauptfenster
class Fenster(QMainWindow):
    def __init__(self, app, start_pfad=None):
        super().__init__()
        self.app = app
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app.windowIcon())
        self.resize(1200, 720)
        self.einst = app.einst

        self._aktionen()
        self._werkzeugleiste()

        self.tabs = QTabWidget(documentMode=True, tabsClosable=True, movable=True)
        self.tabs.tabCloseRequested.connect(self.tab_schliessen)
        self.tabs.currentChanged.connect(lambda _: self._tab_gewechselt())
        plus = QToolButton(text="+", autoRaise=True)
        plus.setToolTip("Neuer Tab (Strg+T)")
        plus.clicked.connect(lambda: self.neuer_tab())
        self.tabs.setCornerWidget(plus, Qt.TopRightCorner)

        self.navi = QTreeWidget(headerHidden=True)
        self.navi.itemClicked.connect(self._navi_klick)
        self.navi.setContextMenuPolicy(Qt.CustomContextMenu)
        self.navi.customContextMenuRequested.connect(self._navi_menue)
        self._navi_fuellen()

        self.vorschau = Vorschau()
        self.split = QSplitter()
        self.split.addWidget(self.navi)
        self.split.addWidget(self.tabs)
        self.split.addWidget(self.vorschau)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([220, 760, 280])
        self.setCentralWidget(self.split)

        self.status_links = QLabel()
        self.status_rechts = QLabel()
        self.statusBar().addWidget(self.status_links, 1)
        self.statusBar().addPermanentWidget(self.status_rechts)
        self._vorschau_timer = QTimer(self, singleShot=True, interval=150,
                                      timeout=self._vorschau_aktualisieren)

        geo = self.einst.value("fenster/geometrie")
        if geo is not None:
            self.restoreGeometry(geo)
        sp = self.einst.value("fenster/split")
        if sp is not None:
            self.split.restoreState(sp)
        self.a_vorschau.setChecked(self.einst.value("ansicht/vorschau", True, type=bool))
        self.vorschau.setVisible(self.a_vorschau.isChecked())
        (self.a_symbole if self.einst.value("ansicht/symbole", False, type=bool)
         else self.a_details).setChecked(True)

        start = start_pfad if start_pfad is not None else \
            self.einst.value("letzter_pfad", QStandardPaths.writableLocation(
                QStandardPaths.DownloadLocation))
        self.neuer_tab(start)
        self.sortier_status()

    # ------------------------------------------------------------ Aufbau
    def _aktion(self, text, slot, kurz=None, icon=None, checkbar=False):
        a = QAction(text, self)
        if icon is not None:
            a.setIcon(self.style().standardIcon(icon))
        if kurz:
            a.setShortcuts(kurz if isinstance(kurz, list) else [QKeySequence(kurz)])
            a.setShortcutContext(Qt.WindowShortcut)
        a.setCheckable(checkbar)
        a.triggered.connect(slot)
        self.addAction(a)
        return a

    def _aktionen(self):
        S = QStyle
        self.a_zurueck = self._aktion("Zurück", lambda: self.tab.zurueck_gehen(),
                                      [QKeySequence("Alt+Left"), QKeySequence(Qt.Key_Back)],
                                      S.SP_ArrowBack)
        self.a_vor = self._aktion("Vor", lambda: self.tab.vor_gehen(), "Alt+Right", S.SP_ArrowForward)
        self.a_hoch = self._aktion("Übergeordneter Ordner", lambda: self.tab.hoch(),
                                   [QKeySequence("Alt+Up"), QKeySequence(Qt.Key_Backspace)],
                                   S.SP_ArrowUp)
        self.a_aktualisieren = self._aktion("Aktualisieren", self.aktualisieren, "F5",
                                            S.SP_BrowserReload)
        self.a_neuer_ordner = self._aktion("Neuer Ordner", self.neuer_ordner, "Ctrl+Shift+N",
                                           S.SP_FileDialogNewFolder)
        self.a_ausschneiden = self._aktion("Ausschneiden", lambda: self.zwischenablage(True), "Ctrl+X")
        self.a_kopieren = self._aktion("Kopieren", lambda: self.zwischenablage(False), "Ctrl+C")
        self.a_einfuegen = self._aktion("Einfügen", lambda: self.einfuegen(), "Ctrl+V")
        self.a_umbenennen = self._aktion("Umbenennen", self.umbenennen, "F2")
        self.a_loeschen = self._aktion("Löschen", lambda: self.loeschen(False), "Delete",
                                       S.SP_TrashIcon)
        self._aktion("Endgültig löschen", lambda: self.loeschen(True), "Shift+Delete")
        self._aktion("Alles markieren", lambda: self.tab.alles_markieren(), "Ctrl+A")
        self._aktion("Neuer Tab", lambda: self.neuer_tab(self.tab.pfad if self.tabs.count() else None),
                     "Ctrl+T")
        self._aktion("Tab schließen", lambda: self.tab_schliessen(self.tabs.currentIndex()), "Ctrl+W")
        self._aktion("Neues Fenster", lambda: self.app.neues_fenster(self.tab.pfad), "Ctrl+N")
        self._aktion("Adresse", lambda: (self.adresse.setFocus(), self.adresse.selectAll()),
                     [QKeySequence("Ctrl+L"), QKeySequence("Alt+D")])
        self._aktion("Suchen", lambda: self.suchfeld.setFocus(), [QKeySequence("Ctrl+F"),
                                                                    QKeySequence("Ctrl+E")])
        self._aktion("Öffnen", self._enter, [QKeySequence(Qt.Key_Return), QKeySequence(Qt.Key_Enter)])
        self.a_details = self._aktion("Details", lambda: self._modus(False), "Ctrl+Shift+6",
                                      S.SP_FileDialogDetailedView, True)
        self.a_symbole = self._aktion("Große Symbole", lambda: self._modus(True), "Ctrl+Shift+2",
                                      S.SP_FileDialogListView, True)
        from PySide6.QtGui import QActionGroup
        g = QActionGroup(self)
        g.addAction(self.a_details)
        g.addAction(self.a_symbole)
        self.a_vorschau = self._aktion("Vorschaufenster", self._vorschau_umschalten, "Alt+P",
                                       None, True)
        self.a_versteckt = self._aktion("Ausgeblendete Elemente", self._versteckte_umschalten,
                                        None, None, True)
        self.a_versteckt.setChecked(self.app.einst.value("ansicht/versteckt", False, type=bool))

        # Sortierer
        self.a_pause = self._aktion("Sortierer pausieren", lambda an: self.app.dienst.setze_pause(an),
                                    None, None, True)
        self.a_rueck = self._aktion("Letzte Verschiebung rückgängig", self.app.rueckgaengig,
                                    "Ctrl+Shift+Z")
        self.a_alle = self._aktion("Downloads jetzt komplett sortieren",
                                   lambda: self.app.dienst.alle_vorhandenen())
        self.a_einst = self._aktion("Einstellungen, Regeln && Verlauf …",
                                    lambda: self.app.einstellungen(self), "Ctrl+,")

    def _werkzeugleiste(self):
        mb = self.menuBar()
        m = mb.addMenu("&Datei")
        m.addAction("Neues Fenster", lambda: self.app.neues_fenster(self.tab.pfad))
        m.addAction("Neuer Tab", lambda: self.neuer_tab(self.tab.pfad))
        m.addAction(self.a_neuer_ordner)
        m.addSeparator()
        m.addAction("Fenster schließen", self.close)
        m.addAction("Programm beenden", self.app.beenden)
        m = mb.addMenu("&Bearbeiten")
        for a in (self.a_ausschneiden, self.a_kopieren, self.a_einfuegen, None, self.a_umbenennen,
                  self.a_loeschen):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Ansicht")
        for a in (self.a_details, self.a_symbole, None, self.a_vorschau, self.a_versteckt, None,
                  self.a_aktualisieren):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Sortierer")
        m.addAction(self.a_pause)
        m.addAction(self.a_rueck)
        m.addAction(self.a_alle)
        m.addSeparator()
        m.addAction("Sortiert-Ordner öffnen", lambda: self.neuer_tab(str(self.app.dienst.cfg["_ziel"])))
        m.addAction("Ausgaben-Liste öffnen", lambda: oeffne_extern(
            self.app.dienst.cfg["_ziel"] / self.app.dienst.cfg.get("ausgaben_datei", "Ausgaben.xlsx")))
        m.addAction("Protokoll öffnen", lambda: oeffne_extern(kern.LOG_DATEI))
        m.addSeparator()
        m.addAction(self.a_einst)
        m = mb.addMenu("&Hilfe")
        m.addAction("Nach Updates suchen", lambda: self.app.update_pruefen(still=False, eltern=self))
        m.addAction("Projektseite auf GitHub", lambda: QDesktopServices.openUrl(QUrl(GITHUB)))
        m.addAction(f"Über {APP_NAME}", lambda: QMessageBox.about(
            self, APP_NAME, f"<b>{APP_NAME}</b> Version {kern.VERSION}<br>"
                            f"Dateimanager mit automatischem Einsortieren.<br><a href='{GITHUB}'>{GITHUB}</a>"))

        tb = QToolBar("Navigation", movable=False)
        tb.setIconSize(QSize(18, 18))
        self.addToolBar(tb)
        for a in (self.a_zurueck, self.a_vor, self.a_hoch, self.a_aktualisieren):
            tb.addAction(a)
        self.adresse = QLineEdit()
        self.adresse.setPlaceholderText("Adresse")
        self.adresse.returnPressed.connect(lambda: self.tab.gehe_zu(self.adresse.text().strip('"')))
        comp_modell = QFileSystemModel(self)
        comp_modell.setFilter(QDir.AllDirs | QDir.NoDotAndDotDot | QDir.Drives)
        comp_modell.setRootPath("")
        comp = QCompleter(comp_modell, self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        self.adresse.setCompleter(comp)
        tb.addWidget(self.adresse)
        self.suchfeld = QLineEdit()
        self.suchfeld.setPlaceholderText("Durchsuchen")
        self.suchfeld.setClearButtonEnabled(True)
        self.suchfeld.setMaximumWidth(260)
        self.suchfeld.textChanged.connect(lambda t: self.tab.suche(t))
        tb.addWidget(self.suchfeld)

        tb2 = QToolBar("Befehle", movable=False)
        tb2.setIconSize(QSize(18, 18))
        tb2.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBarBreak()
        self.addToolBar(tb2)
        for a in (self.a_neuer_ordner, None, self.a_ausschneiden, self.a_kopieren,
                  self.a_einfuegen, self.a_umbenennen, self.a_loeschen, None,
                  self.a_details, self.a_symbole, self.a_vorschau):
            tb2.addSeparator() if a is None else tb2.addAction(a)
        tb2.addSeparator()
        knopf = QToolButton(text="Dateisortierer", popupMode=QToolButton.InstantPopup,
                            toolButtonStyle=Qt.ToolButtonTextBesideIcon)
        knopf.setIcon(QIcon(symbol_pixmap(QColor(47, 120, 220), 32)))
        km = QMenu(knopf)
        km.addAction("Markierte jetzt einsortieren", lambda: self.jetzt_einsortieren(
            [p for p in self.tab.ausgewaehlt() if os.path.isfile(p)]))
        km.addAction("Vorschau: wohin kämen die Markierten?", lambda: self.sortier_vorschau(
            [p for p in self.tab.ausgewaehlt() if os.path.isfile(p)]))
        km.addSeparator()
        for a in (self.a_pause, self.a_rueck, self.a_alle, None, self.a_einst):
            km.addSeparator() if a is None else km.addAction(a)
        knopf.setMenu(km)
        tb2.addWidget(knopf)

    def _navi_fuellen(self):
        self.navi.clear()
        ic = QFileIconProvider()
        orte = [
            ("Desktop", QStandardPaths.DesktopLocation),
            ("Downloads", QStandardPaths.DownloadLocation),
            ("Dokumente", QStandardPaths.DocumentsLocation),
            ("Bilder", QStandardPaths.PicturesLocation),
            ("Musik", QStandardPaths.MusicLocation),
            ("Videos", QStandardPaths.MoviesLocation),
        ]
        schnell = QTreeWidgetItem(self.navi, ["Schnellzugriff"])
        schnell.setIcon(0, self.style().standardIcon(QStyle.SP_DirLinkIcon))
        for name, ort in orte:
            p = QStandardPaths.writableLocation(ort)
            if p and os.path.isdir(p):
                it = QTreeWidgetItem(schnell, [name])
                it.setData(0, Qt.UserRole, p)
                it.setIcon(0, ic.icon(QFileInfo(p)))
        ziel = str(self.app.dienst.cfg["_ziel"])
        it = QTreeWidgetItem(schnell, ["Sortiert"])
        it.setData(0, Qt.UserRole, ziel)
        it.setIcon(0, QIcon(symbol_pixmap(QColor(47, 120, 220), 32)))
        for fav in self.einst.value("favoriten", [], type=list) or []:
            if os.path.isdir(fav):
                it = QTreeWidgetItem(schnell, [Path(fav).name or fav])
                it.setData(0, Qt.UserRole, fav)
                it.setIcon(0, ic.icon(QFileInfo(fav)))
        schnell.setExpanded(True)

        pc = QTreeWidgetItem(self.navi, ["Dieser PC"])
        pc.setData(0, Qt.UserRole, DIESER_PC)
        pc.setIcon(0, ic.icon(QFileIconProvider.Computer))
        for d in QDir.drives():
            pfad = d.absoluteFilePath()
            info = QStorageInfo(pfad)
            name = info.displayName() if info.isValid() else ""
            buchst = pfad.rstrip("/\\")
            text = f"{name} ({buchst})" if name and name != pfad else buchst or pfad
            it = QTreeWidgetItem(pc, [text])
            it.setData(0, Qt.UserRole, pfad)
            it.setIcon(0, ic.icon(QFileIconProvider.Drive))
        pc.setExpanded(True)

        if ziel.startswith("\\\\"):
            teile = ziel.strip("\\").split("\\")
            if teile:
                nas = QTreeWidgetItem(self.navi, ["Netzwerk"])
                nas.setIcon(0, ic.icon(QFileIconProvider.Network))
                freigabe = "\\\\" + "\\".join(teile[:2])
                it = QTreeWidgetItem(nas, [f"{teile[0]} – {teile[1] if len(teile) > 1 else ''}"])
                it.setData(0, Qt.UserRole, freigabe)
                it.setIcon(0, ic.icon(QFileIconProvider.Network))
                nas.setExpanded(True)


    def _navi_menue(self, pos):
        it = self.navi.itemAt(pos)
        if not it or it.data(0, Qt.UserRole) is None:
            return
        pfad = it.data(0, Qt.UserRole)
        m = QMenu(self)
        m.addAction("Öffnen", lambda: self.tab.gehe_zu(pfad))
        m.addAction("In neuem Tab öffnen", lambda: self.neuer_tab(pfad))
        favs = self.einst.value("favoriten", [], type=list) or []
        if pfad in favs:
            m.addAction("Aus Schnellzugriff entfernen", lambda: self._favorit(pfad, False))
        m.exec(self.navi.viewport().mapToGlobal(pos))

    def _favorit(self, pfad, an):
        favs = self.einst.value("favoriten", [], type=list) or []
        favs = [f for f in favs if f != pfad] + ([pfad] if an else [])
        self.einst.setValue("favoriten", favs)
        self._navi_fuellen()

    def _navi_klick(self, it, _):
        pfad = it.data(0, Qt.UserRole)
        if pfad is not None:
            self.tab.gehe_zu(pfad)

    # ------------------------------------------------------------ Tabs
    @property
    def tab(self) -> OrdnerAnsicht:
        return self.tabs.currentWidget()

    def neuer_tab(self, pfad=None):
        if pfad is None:
            pfad = DIESER_PC
        t = OrdnerAnsicht(self, pfad, self.a_versteckt.isChecked())
        t.setze_modus(self.a_symbole.isChecked())
        t.pfad_geaendert.connect(lambda _p, t=t: self._tab_pfad(t))
        t.auswahl_geaendert.connect(lambda t=t: self._auswahl(t))
        i = self.tabs.addTab(t, t.titel())
        self.tabs.setCurrentIndex(i)
        self._tab_pfad(t)
        return t

    def tab_schliessen(self, i):
        if self.tabs.count() <= 1:
            self.close()
            return
        w = self.tabs.widget(i)
        self.tabs.removeTab(i)
        w.deleteLater()

    def _tab_pfad(self, t):
        i = self.tabs.indexOf(t)
        if i < 0:
            return
        self.tabs.setTabText(i, t.titel())
        self.tabs.setTabToolTip(i, t.pfad or "Dieser PC")
        self.tabs.setTabIcon(i, QFileIconProvider().icon(QFileInfo(t.pfad)) if t.pfad
                             else QFileIconProvider().icon(QFileIconProvider.Computer))
        if t is self.tab:
            self._tab_gewechselt()

    def _tab_gewechselt(self):
        t = self.tab
        if not t:
            return
        self.adresse.setText(t.pfad or "Dieser PC")
        self.setWindowTitle(f"{t.titel()} – {APP_NAME}")
        self.a_zurueck.setEnabled(bool(t.zurueck))
        self.a_vor.setEnabled(bool(t.vor))
        self.a_hoch.setEnabled(bool(t.pfad))
        self.suchfeld.blockSignals(True)
        self.suchfeld.clear()
        self.suchfeld.blockSignals(False)
        t.suche("")
        self._auswahl(t)

    def _auswahl(self, t):
        if t is not self.tab:
            return
        root = t.ansicht.rootIndex()
        anzahl = t.modell.rowCount(root)
        sel = t.ausgewaehlt()
        text = f"{anzahl} Elemente"
        if sel:
            groesse = sum(os.path.getsize(p) for p in sel if os.path.isfile(p))
            text += f"     {len(sel)} Element(e) ausgewählt"
            if groesse:
                text += f"  {groesse_text(groesse)}"
        self.status_links.setText(text)
        self._vorschau_timer.start()

    def _vorschau_aktualisieren(self):
        if not self.vorschau.isVisible() or not self.tab:
            return
        sel = self.tab.ausgewaehlt()
        self.vorschau.zeige(sel[0] if sel else None)

    # ------------------------------------------------------------ Ansicht
    def _modus(self, symbole):
        for i in range(self.tabs.count()):
            self.tabs.widget(i).setze_modus(symbole)
        self.einst.setValue("ansicht/symbole", symbole)

    def _vorschau_umschalten(self, an):
        self.vorschau.setVisible(an)
        self.einst.setValue("ansicht/vorschau", an)
        if an:
            self._vorschau_aktualisieren()

    def _versteckte_umschalten(self, an):
        self.einst.setValue("ansicht/versteckt", an)
        for i in range(self.tabs.count()):
            self.tabs.widget(i).setze_versteckte(an)

    def aktualisieren(self):
        t = self.tab
        p = t.pfad
        t.modell.setRootPath("")
        t.gehe_zu(p, verlauf=False)
        self._navi_fuellen()

    def _enter(self):
        if self.adresse.hasFocus() or self.suchfeld.hasFocus():
            return
        for p in self.tab.ausgewaehlt():
            self.tab.oeffnen_index(self.tab.modell.index(p))

    # ------------------------------------------------------------ Dateiaktionen
    def neuer_ordner(self):
        t = self.tab
        if not t.pfad:
            return
        name, i = "Neuer Ordner", 2
        while os.path.exists(os.path.join(t.pfad, name)):
            name = f"Neuer Ordner ({i})"
            i += 1
        idx = t.modell.mkdir(t.modell.index(t.pfad), name)
        if idx.isValid():
            t.ansicht.setCurrentIndex(idx)
            QTimer.singleShot(50, lambda: t.ansicht.edit(idx))

    def umbenennen(self):
        t = self.tab
        sel = t.ausgewaehlt()
        if len(sel) == 1:
            t.ansicht.edit(t.modell.index(sel[0]))

    def loeschen(self, endgueltig):
        sel = self.tab.ausgewaehlt()
        if not sel:
            return
        from PySide6.QtCore import QFile
        if endgueltig:
            if QMessageBox.question(self, "Endgültig löschen",
                                    f"{len(sel)} Element(e) endgültig löschen?\n"
                                    "Das kann nicht rückgängig gemacht werden.") != QMessageBox.Yes:
                return
        fehler = []
        for p in sel:
            try:
                if endgueltig:
                    shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
                elif not QFile.moveToTrash(p):
                    fehler.append(p)
            except OSError:
                fehler.append(p)
        if fehler:
            QMessageBox.warning(self, "Löschen", "Konnte nicht gelöscht werden:\n" +
                                "\n".join(Path(p).name for p in fehler[:15]))

    def zwischenablage(self, ausschneiden):
        sel = self.tab.ausgewaehlt()
        if not sel:
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(p) for p in sel])
        # Wie der Windows-Explorer: 2 = Verschieben, 5 = Kopieren
        mime.setData('application/x-qt-windows-mime;value="Preferred DropEffect"',
                     QByteArray((2 if ausschneiden else 5).to_bytes(4, "little")))
        mime.setData("Preferred DropEffect", QByteArray((2 if ausschneiden else 5).to_bytes(4, "little")))
        QApplication.clipboard().setMimeData(mime)
        self.statusBar().showMessage(f"{len(sel)} Element(e) {'ausgeschnitten' if ausschneiden else 'kopiert'}", 3000)

    def einfuegen(self, ziel=None):
        ziel = ziel or self.tab.pfad
        if not ziel:
            return
        mime = QApplication.clipboard().mimeData()
        if not mime or not mime.hasUrls():
            return
        quellen = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
        effekt = 5
        for fmt in ('application/x-qt-windows-mime;value="Preferred DropEffect"', "Preferred DropEffect"):
            d = bytes(mime.data(fmt))
            if len(d) >= 4:
                effekt = int.from_bytes(d[:4], "little")
                break
        verschieben = effekt == 2

        def arbeit():
            fehler = []
            for q in quellen:
                try:
                    qp = Path(q)
                    zp = Path(ziel) / qp.name
                    if verschieben:
                        if zp.resolve() == qp.resolve():
                            continue
                        shutil.move(str(qp), str(kern.freier_pfad(zp)))
                    else:
                        if zp.exists():
                            zp = kern.freier_pfad(zp.with_name(f"{zp.stem} - Kopie{zp.suffix}")) \
                                if qp.is_file() else kern.freier_pfad(zp.with_name(zp.name + " - Kopie"))
                        if qp.is_dir():
                            shutil.copytree(qp, zp)
                        else:
                            shutil.copy2(qp, zp)
                except Exception as e:
                    fehler.append(f"{Path(q).name}: {e}")
            return fehler

        def fertig(fehler):
            QApplication.restoreOverrideCursor()
            if verschieben:
                QApplication.clipboard().clear()
            if isinstance(fehler, Exception) or fehler:
                QMessageBox.warning(self, "Einfügen", str(fehler if isinstance(fehler, Exception)
                                                         else "\n".join(fehler[:10])))
        QApplication.setOverrideCursor(Qt.BusyCursor)
        im_hintergrund(arbeit, fertig)

    def eigenschaften(self, pfad):
        if windows_eigenschaften(pfad):
            return
        fi = QFileInfo(pfad)
        if fi.isDir():
            gesamt = sum(f.stat().st_size for f in Path(pfad).rglob("*") if f.is_file())
        else:
            gesamt = fi.size()
        QMessageBox.information(self, "Eigenschaften",
                                f"{fi.fileName()}\n\nOrt: {fi.absolutePath()}\n"
                                f"Größe: {groesse_text(gesamt)}\n"
                                f"Geändert: {fi.lastModified().toString('dd.MM.yyyy HH:mm')}")

    # ------------------------------------------------------------ Sortierer
    def jetzt_einsortieren(self, dateien):
        if not dateien:
            QMessageBox.information(self, APP_NAME, "Bitte zuerst Dateien markieren.")
            return
        self.app.dienst.sortiere_jetzt(dateien)
        self.statusBar().showMessage(f"{len(dateien)} Datei(en) werden einsortiert …", 4000)

    def sortier_vorschau(self, dateien):
        if not dateien:
            return
        cfg = self.app.dienst.cfg
        QApplication.setOverrideCursor(Qt.BusyCursor)

        def arbeit():
            zeilen = []
            for p in dateien[:20]:
                info = kern.plane(Path(p), cfg)
                if not info:
                    zeilen.append(f"<b>{Path(p).name}</b><br>&nbsp;&nbsp;wird nicht sortiert (Dateityp)")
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
                zeilen.append(f"<b>{Path(p).name}</b><br>&nbsp;&nbsp;→ {z}{extra}")
            return zeilen

        def fertig(zeilen):
            QApplication.restoreOverrideCursor()
            if isinstance(zeilen, Exception):
                QMessageBox.warning(self, "Vorschau", str(zeilen))
                return
            QMessageBox.information(self, "Wohin würde das kommen?",
                                    "<br><br>".join(zeilen) + "<br><br>(Noch nichts verschoben.)")
        im_hintergrund(arbeit, fertig)

    def regel_erstellen(self, datei):
        info = kern.plane(Path(datei), self.app.dienst.cfg) or {}
        vorschlag = info.get("firma") or Path(datei).stem.split(" ")[0]
        wort, ok = QInputDialog.getText(self, "Neue Regel",
                                        "Suchwort (steht im Dokument oder Dateinamen):",
                                        text=vorschlag)
        if not ok or not wort.strip():
            return
        ordner, ok = QInputDialog.getText(self, "Neue Regel", "In welchen Ordner soll das?",
                                          text=info.get("firma") or wort)
        if not ok or not ordner.strip():
            return
        cfg = kern.lade_config_roh()
        cfg["regeln"] = [r for r in cfg.get("regeln", []) if r["suchwort"].lower() != wort.lower()]
        cfg["regeln"].append({"suchwort": wort.strip(), "ordner": ordner.strip()})
        kern.speichere_config_roh(cfg)
        self.statusBar().showMessage(f"Regel gespeichert: „{wort}“ → {ordner}", 5000)

    def sortier_status(self):
        d = self.app.dienst
        farbe = "#888" if d.pausiert else "#d9822b" if d.nas_fehlt else "#2f78dc"
        self.status_rechts.setText(f"<span style='color:{farbe}'>●</span> {d.status_text()}")
        self.a_pause.setChecked(d.pausiert)

    # ------------------------------------------------------------ Schließen
    def closeEvent(self, e):
        self.einst.setValue("fenster/geometrie", self.saveGeometry())
        self.einst.setValue("fenster/split", self.split.saveState())
        if self.tab:
            self.einst.setValue("letzter_pfad", self.tab.pfad)
        self.app.fenster_zu(self)
        e.accept()


# =================================================================== Anwendung
class ExplorerApp(QApplication):
    def __init__(self, argv):
        super().__init__(argv)
        self.setApplicationName(APP_NAME)
        self.setQuitOnLastWindowClosed(False)
        self.einst = QSettings(str(kern.DATEN_ORDNER / "oberflaeche.ini"), QSettings.IniFormat)
        self.setWindowIcon(QIcon(symbol_pixmap(QColor(47, 120, 220))))
        self.fenster = []
        self.bruecke = Bruecke()
        self.bruecke.meldung.connect(self._meldung)
        self.bruecke.status.connect(self._status)
        self.dienst = SortierDienst(melde=lambda t, x: self.bruecke.meldung.emit(t, x),
                                    status_geaendert=lambda: self.bruecke.status.emit())
        self.dienst.start()
        self._tray()
        QTimer.singleShot(5000, lambda: self.update_pruefen(still=True))

    # ------------------------------------------------------------ Fenster
    def neues_fenster(self, pfad=None):
        f = Fenster(self, pfad)
        self.fenster.append(f)
        f.show()
        f.raise_()
        f.activateWindow()
        return f

    def oeffne_pfad(self, pfad):
        """Wird aufgerufen, wenn Windows einen Ordner öffnen will."""
        if self.fenster:
            f = self.fenster[-1]
            f.neuer_tab(pfad)
            f.showNormal() if f.isMinimized() else f.show()
            f.raise_()
            f.activateWindow()
        else:
            self.neues_fenster(pfad)

    def fenster_zu(self, f):
        if f in self.fenster:
            self.fenster.remove(f)
        if not self.fenster and not self.einst.value("hinweis_hintergrund", False, type=bool):
            self.einst.setValue("hinweis_hintergrund", True)
            self._meldung(APP_NAME, "Läuft im Hintergrund weiter und sortiert neue Dateien. "
                                    "Beenden über das Symbol unten rechts.", immer=True)

    # ------------------------------------------------------------ Infobereich
    def _tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        m = QMenu()
        m.addAction("Explorer öffnen", lambda: self.neues_fenster())
        m.addSeparator()
        self.t_pause = m.addAction("Pausieren")
        self.t_pause.setCheckable(True)
        self.t_pause.toggled.connect(self.dienst.setze_pause)
        m.addAction("Letzte Verschiebung rückgängig", self.rueckgaengig)
        m.addAction("Downloads jetzt komplett sortieren", self.dienst.alle_vorhandenen)
        m.addSeparator()
        m.addAction("Einstellungen, Regeln && Verlauf …", lambda: self.einstellungen(None))
        m.addAction("Sortiert-Ordner öffnen", lambda: self.oeffne_pfad(str(self.dienst.cfg["_ziel"])))
        m.addAction("Ausgaben-Liste öffnen", lambda: oeffne_extern(
            self.dienst.cfg["_ziel"] / self.dienst.cfg.get("ausgaben_datei", "Ausgaben.xlsx")))
        m.addSeparator()
        m.addAction("Beenden", self.beenden)
        self._tray_menue = m
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda grund: self.neues_fenster()
                                    if grund in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick)
                                    else None)
        self._status()
        self.tray.show()

    def _status(self):
        d = self.dienst
        farbe = QColor(150, 150, 150) if d.pausiert else QColor(230, 140, 30) if d.nas_fehlt \
            else QColor(47, 120, 220)
        self.tray.setIcon(QIcon(symbol_pixmap(farbe)))
        self.tray.setToolTip(f"{APP_NAME} – {d.status_text()}")
        self.t_pause.blockSignals(True)
        self.t_pause.setChecked(d.pausiert)
        self.t_pause.blockSignals(False)
        for f in self.fenster:
            f.sortier_status()

    def _meldung(self, titel, text, immer=False):
        if immer or self.dienst.cfg.get("benachrichtigung", True):
            self.tray.showMessage(titel, text, self.windowIcon(), 4000)

    # ------------------------------------------------------------ Aktionen
    def rueckgaengig(self):
        self._meldung("Rückgängig", self.dienst.rueckgaengig(), immer=True)

    def einstellungen(self, eltern):
        from einstellungen import EinstellungsDialog
        dlg = EinstellungsDialog(self.dienst, eltern)
        dlg.exec()
        self.dienst.cfg = kern.lade_config()
        for f in self.fenster:
            f._navi_fuellen()

    def update_pruefen(self, still=True, eltern=None, fertig_meldung=None):
        """Sucht nach einer neuen Version. still=True: nur melden, wenn es eine gibt."""
        import updater
        if still:
            if not self.dienst.cfg.get("auto_update", True):
                return
            letzte = self.einst.value("update/letzte_pruefung", 0, type=float)
            if time.time() - letzte < 6 * 3600:
                return
        self.einst.setValue("update/letzte_pruefung", time.time())
        eltern = eltern or (self.fenster[-1] if self.fenster else None)

        def fertig(daten):
            if isinstance(daten, Exception) or not isinstance(daten, dict):
                text = "Konnte nicht nach Updates suchen – keine Internetverbindung?"
                if fertig_meldung:
                    fertig_meldung(text)
                elif not still:
                    QMessageBox.information(eltern, "Updates", text)
                return
            if not daten.get("neuer"):
                text = f"Du hast die neueste Version ({kern.VERSION})."
                if fertig_meldung:
                    fertig_meldung(text)
                elif not still:
                    QMessageBox.information(eltern, "Updates", text)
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
        from PySide6.QtWidgets import QProgressDialog
        dlg = QProgressDialog("Update wird heruntergeladen …", "Abbrechen", 0, 100, eltern)
        dlg.setWindowTitle("Update")
        dlg.setWindowModality(Qt.ApplicationModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)
        b = Bruecke()
        b.status.connect(lambda: None)
        stand = {"wert": 0}
        b.meldung.connect(lambda t, x: dlg.setValue(int(t)))
        abgebrochen = {"ja": False}
        dlg.canceled.connect(lambda: abgebrochen.update(ja=True))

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

    def erster_start(self):
        if self.einst.value("erster_start_fertig", False, type=bool) or os.name != "nt":
            return
        self.einst.setValue("erster_start_fertig", True)
        import standard
        eltern = self.fenster[-1] if self.fenster else None
        if QMessageBox.question(eltern, "Willkommen beim Dateisortierer",
                                "Soll der Dateisortierer mit Windows starten und neue Downloads "
                                "automatisch im Hintergrund einsortieren?") == QMessageBox.Yes:
            standard.autostart_setzen(True)
        if QMessageBox.question(eltern, "Willkommen beim Dateisortierer",
                                "Sollen Ordner ab jetzt immer in diesem Explorer statt im "
                                "Windows-Explorer geöffnet werden?\n\n"
                                "(Lässt sich jederzeit in Einstellungen → Windows ändern.)"
                                ) == QMessageBox.Yes:
            standard.als_standard_setzen()
        QMessageBox.information(eltern, "Fast fertig",
                                "Bitte noch in Sortierer → Einstellungen den Zielordner "
                                "festlegen, z. B. einen Ordner auf deiner NAS.")

    def beenden(self):
        self.dienst.stop()
        for f in list(self.fenster):
            f.close()
        self.tray.hide()
        self.quit()


# =================================================================== Start
def logging_einrichten():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s",
                        datefmt="%d.%m.%Y %H:%M:%S",
                        handlers=[logging.FileHandler(kern.LOG_DATEI, encoding="utf-8")]
                        + ([logging.StreamHandler(sys.stdout)] if sys.stdout else []))


def an_laufendes_programm_senden(nachricht: str) -> bool:
    s = QLocalSocket()
    s.connectToServer(SERVER_NAME)
    if not s.waitForConnected(500):
        return False
    s.write(nachricht.encode("utf-8"))
    s.flush()
    s.waitForBytesWritten(1000)
    s.disconnectFromServer()
    return True


def main():
    args = [a for a in sys.argv[1:] if a]
    hintergrund = "--hintergrund" in args
    pfade = [a for a in args if not a.startswith("--")]
    pfad = pfade[0] if pfade else None

    app = ExplorerApp(sys.argv)
    if an_laufendes_programm_senden(json.dumps({"pfad": pfad, "hintergrund": hintergrund})):
        return 0
    logging_einrichten()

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
            if daten.get("hintergrund"):
                return
            if daten.get("pfad"):
                app.oeffne_pfad(daten["pfad"])
            else:
                app.neues_fenster()
        sock.readyRead.connect(lesen)
    server.newConnection.connect(verbindung)

    if not hintergrund:
        app.neues_fenster(pfad)
        QTimer.singleShot(800, app.erster_start)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
