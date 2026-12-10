# -*- coding: utf-8 -*-
"""Ab Version 4.0 gibt es keinen eigenen Explorer mehr – der Dateisortierer läuft im
Hintergrund und wird über den normalen Windows-Explorer (Rechtsklick) bedient.
Diese Datei bleibt nur, damit alte Verknüpfungen und Autostart-Einträge weiter
funktionieren; sie startet einfach sortierer.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    import sortierer
    # alte Aufrufe "explorer.py C:\Ordner" sollen einfach den Ordner im Windows-Explorer öffnen
    pfade = [a for a in sys.argv[1:] if not a.startswith("--")]
    if pfade and os.path.isdir(pfade[0]) and os.name == "nt":
        import subprocess
        import standard
        standard.standard_entfernen()   # zuerst: sonst würde das Öffnen wieder hier landen
        subprocess.Popen(["explorer.exe", pfade[0]])
        sys.argv = [sys.argv[0], "--hintergrund"]
    sys.exit(sortierer.main())
