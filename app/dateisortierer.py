# -*- coding: utf-8 -*-
"""
Dateisortierer – Befehlszeile (für Tests ohne Oberfläche)

  python dateisortierer.py --konsole           Sortierer ohne Fenster laufen lassen
  python dateisortierer.py --test DATEI ...    nur anzeigen, nichts verschieben

Die normale Oberfläche ist explorer.py.
"""
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kern  # noqa: E402


def logging_einrichten(konsole=True):
    handler = [logging.FileHandler(kern.LOG_DATEI, encoding="utf-8")]
    if konsole and sys.stdout:
        handler.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s",
                        datefmt="%d.%m.%Y %H:%M:%S", handlers=handler, force=True)


def test_modus(dateien):
    cfg = kern.lade_config()
    for p in dateien:
        pfad = Path(p)
        info = kern.plane(pfad, cfg)
        print(f"\nDatei:   {pfad.name}")
        if not info:
            print("         (Dateityp wird nicht sortiert)")
            continue
        if info["art"] == "dokument":
            print(f"Firma:   {info['firma'] or '(nicht erkannt)'}"
                  + ("   [per Texterkennung gelesen]" if info["ocr"] else ""))
        print(f"Ziel:    {info['ziel']}")
        if info["art"] == "dokument" and info["text"]:
            import rechnungen
            r = rechnungen.analysiere(info)
            if r:
                print(f"Rechnung: Nr. {r['nummer']}, Betrag {r['betrag']} €, "
                      f"fällig {r['faellig']}, {r['zahlart'] or 'Zahlart ?'}")
        elif info["art"] == "dokument":
            print("Hinweis: kein Text gefunden")


def main():
    args = sys.argv[1:]
    logging_einrichten()
    if args and args[0] == "--test":
        test_modus(args[1:])
        return
    from sortierdienst import SortierDienst
    d = SortierDienst(melde=lambda t, x: None)
    d.start()
    logging.getLogger("dateisortierer").info("Läuft. Beenden mit Strg+C")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        d.stop()


if __name__ == "__main__":
    main()
