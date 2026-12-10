# Dateisortierer

Räumt Downloads automatisch auf – unsichtbar im Hintergrund, bedient über den normale## Was er kann

**Im Hintergrund** (Symbol unten rechts in der Taskleiste)
- PDF, Word und Excel landen im Ordner der Firma, z. B. `Sortiert\MDCC\MDCC Juni 2026.pdf`
- Eingescannte PDFs werden per Texterkennung gelesen
- Rechnungen kommen zusätzlich in `Ausgaben.xlsx` (Betrag, Rechnungsnummer, Fälligkeit, Zahlart)
- Fotos werden nach Aufnahmedatum sortiert: `Bilder\2026\06 Juni`
- Installationsdateien (.exe, .msi) bleiben liegen (einstellbar)
- Zielordner auch auf der NAS. Ist sie aus, warten die Dateien und werden später einsortiert.
- Eigene Regeln, Verlauf, Rückgängig, Updates direkt im Programm
- **Preiswarnung:** meldet sich, wenn eine Rechnung teurer ist als die letzte derselben Firma
- **E-Mail:** holt PDF-, Word- und Excel-Anhänge aus dem Postfach (IMAP) und sortiert sie ein,
  auf Wunsch nur von bestimmten Absendern. Das Passwort liegt im Windows-Tresor.
- **NAS-Spiegel:** kopiert ausgewählte PC-Ordner laufend auf die NAS
- Installationsdateien kommen nach dem Installieren in den Papierkorb
- **Ganzer PC:** überwacht auf Wunsch alle lokalen Laufwerke. Dort werden nur Dateien aus dem
  Internet oder aus E-Mails einsortiert (Windows-Markierung „Mark of the Web“). Selbst
  gespeicherte Dateien sowie Windows-, Programm- und Systemordner bleiben unberührt.

**Im Windows-Explorer** (Rechtsklick, unter Windows 11 bei „Weitere Optionen anzeigen“)
- Datei → *Dateisortierer → Jetzt einsortieren*, *Wohin würde das kommen?* oder *Regel aus dieser Datei erstellen*
- Freie Fläche im Ordner → *Dateisortierer: alle Dateien hier einsortieren*

**Symbol in der Taskleiste:** Einstellungen, Regeln, Verlauf, Pausieren, Rückgängig,
Sortiert-Ordner und Ausgaben-Liste öffnen, Updates, Beenden.

r *Regel erstellen*

## Installieren

1. **[Dateisortierer-Setup.exe herunterladen](https://github.com/3dbananen24-max/dateisortiere/raw/main/download/Dateisortierer-Setup.exe)**
   (oder unter **Releases** die neueste Version) und ausführen.
2. Windows zeigt eventuell „Der Computer wurde durch Windows geschützt“ an. Dann auf
   *Weitere Informationen* → *Trotzdem ausführen* klicken, weil die Datei nicht signiert ist.
3. Beim ersten Start fragt das Programm, ob es mit Windows starten soll.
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
python app/sortierer.py
python app/dateisortierer.py --test "C:\Pfad\Rechnung.pdf"   # nur anzeigen
```

| Datei | Aufgabe |
|---|---|
| `app/sortierer.py` | Hauptprogramm: Symbol in der Taskleiste, Rechtsklick-Befehle, Updates |
| `app/einstellungen.py` | Einstellungsfenster |
| `app/sortierdienst.py` | Überwachung der Ordner im Hintergrund |
| `app/kern.py` | Firma und Datum erkennen, verschieben, Verlauf, Rückgängig |
| `app/rechnungen.py` | Rechnungsdaten auslesen, Ausgaben-Liste |
| `app/ocr.py` | Texterkennung (Windows-OCR, sonst Tesseract) |
| `app/email_abruf.py` | Anhänge aus dem E-Mail-Postfach holen |
| `app/spiegel.py` | PC-Ordner auf die NAS spiegeln |
| `app/aufraeumen.py` | Installationsdateien nach dem Installieren löschen |
| `app/standard.py` | Rechtsklick-Menü, Autostart, Aufräumen der alten Explorer-Einstellung |
| `installer.cfg` | Bauplan für den Windows-Installer (pynsist) |
