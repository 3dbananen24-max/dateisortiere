# Dateisortierer

Ein Dateimanager im Stil des Windows-Explorers, der Downloads automatisch aufräumt.

## Was er kann

**Explorer**
- Tabs, Zurück/Vor/Hoch, Adressleiste mit Vervollständigung, Suche im Ordner
- Navigation: Schnellzugriff (Ordner anheften), Dieser PC, Laufwerke, NAS
- Ansicht Details oder große Symbole, Vorschaufenster für Bilder, PDFs und Text
- Kopieren, Ausschneiden, Einfügen (auch mit dem Windows-Explorer), Umbenennen (F2),
  Löschen in den Papierkorb, Ziehen und Ablegen, Neuer Ordner, Eigenschaften
- Kann als Standard für Ordner eingestellt werden (Einstellungen → Windows)

**Sortierer** (läuft im Hintergrund, Symbol unten rechts)
- PDF, Word und Excel landen im Ordner der Firma, z. B. `Sortiert\MDCC\MDCC Juni 2026.pdf`
- Eingescannte PDFs werden per Texterkennung gelesen
- Rechnungen kommen zusätzlich in `Ausgaben.xlsx` (Betrag, Rechnungsnummer, Fälligkeit, Zahlart)
- Fotos werden nach Aufnahmedatum sortiert: `Bilder\2026\06 Juni`
- Eigene Regeln, Verlauf, Rückgängig
- Zielordner auch auf der NAS. Ist sie aus, warten die Dateien und werden später einsortiert.
- Rechtsklick auf eine Datei → Dateisortierer → *Jetzt einsortieren*, *Vorschau* oder *Regel erstellen*

## Installieren

1. **[Dateisortierer-Setup.exe herunterladen](https://github.com/3dbananen24-max/dateisortiere/raw/main/download/Dateisortierer-Setup.exe)**
   (oder unter **Releases** die neueste Version) und ausführen.
2. Windows zeigt eventuell „Der Computer wurde durch Windows geschützt“ an. Dann auf
   *Weitere Informationen* → *Trotzdem ausführen* klicken, weil die Datei nicht signiert ist.
3. Beim ersten Start fragt das Programm, ob es mit Windows starten und Ordner öffnen soll.
4. Unter *Sortierer → Einstellungen* den Zielordner festlegen, z. B. `\\NAS\Dokumente\Sortiert`.

Einstellungen, Regeln und Verlauf liegen in `%APPDATA%\Dateisortierer` und bleiben bei Updates erhalten.

## Updates

Das Programm sucht beim Start selbst nach neuen Versionen. Von Hand geht das unter
*Sortierer → Einstellungen → Updates → Jetzt nach Updates suchen*. Gibt es eine neue Version,
wird sie heruntergeladen und installiert, danach startet das Programm neu.

**Neue Version veröffentlichen:** `VERSION` in `app/kern.py` und `version` in `installer.cfg`
erhöhen, Installer bauen (`python -m nsist installer.cfg`), dann `Dateisortierer-Setup.exe`
und `version.json` im Ordner `download/` ersetzen und hochladen.

## Entwickeln

```
pip install -r requirements-windows.txt
python app/explorer.py
python app/dateisortierer.py --test "C:\Pfad\Rechnung.pdf"   # nur anzeigen
```

| Datei | Aufgabe |
|---|---|
| `app/explorer.py` | Explorer-Oberfläche, Infobereich, Start |
| `app/einstellungen.py` | Einstellungsfenster |
| `app/sortierdienst.py` | Überwachung der Ordner im Hintergrund |
| `app/kern.py` | Firma und Datum erkennen, verschieben, Verlauf, Rückgängig |
| `app/rechnungen.py` | Rechnungsdaten auslesen, Ausgaben-Liste |
| `app/ocr.py` | Texterkennung (Windows-OCR, sonst Tesseract) |
| `app/standard.py` | Als Standard-Dateimanager eintragen, Autostart |
| `installer.cfg` | Bauplan für den Windows-Installer (pynsist) |
