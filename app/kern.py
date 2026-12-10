# -*- coding: utf-8 -*-
"""Kern des Dateisortierers: Erkennen, Planen, Verschieben, Verlauf, Rückgängig."""

import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from collections import Counter
from datetime import datetime, date
from pathlib import Path

VERSION = "4.2.0"
PROGRAMM_ORDNER = Path(__file__).resolve().parent
# Benutzerdaten liegen in %APPDATA%\Dateisortierer (bleiben bei Updates erhalten)
if os.name == "nt":
    DATEN_ORDNER = Path(os.environ.get("APPDATA", Path.home())) / "Dateisortierer"
else:
    DATEN_ORDNER = Path(os.environ.get("DATEISORTIERER_DATEN", Path.home() / ".dateisortierer"))
DATEN_ORDNER.mkdir(parents=True, exist_ok=True)
CONFIG_DATEI = DATEN_ORDNER / "config.json"
VERLAUF_DATEI = DATEN_ORDNER / "verlauf.json"
LOG_DATEI = DATEN_ORDNER / "dateisortierer.log"
_STANDARD_DATEI = PROGRAMM_ORDNER / "config_standard.json"

log = logging.getLogger("dateisortierer")
_datei_lock = threading.Lock()

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember"]
MONAT_NACH_NAME = {m.lower(): i + 1 for i, m in enumerate(MONATE)}
MONAT_NACH_NAME.update({"maerz": 3, "marz": 3, "jan": 1, "feb": 2, "mär": 3, "apr": 4,
                        "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "okt": 10,
                        "nov": 11, "dez": 12, "january": 1, "february": 2, "march": 3,
                        "may": 5, "june": 6, "july": 7, "october": 10, "december": 12})

TEMP_ENDUNGEN = {".crdownload", ".part", ".tmp", ".download", ".partial", ".opdownload"}
WORD_TYPEN = {".docx"}
EXCEL_TYPEN = {".xlsx", ".xlsm"}
# Installationsdateien bleiben immer liegen (z. B. Bambu-Studio-Setup)
INSTALLER_TYPEN = {".exe", ".msi", ".msix", ".msixbundle", ".appx", ".appxbundle"}
BILD_TYPEN = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp", ".tif", ".tiff"}

RECHTSFORMEN = r"(GmbH\s*&\s*Co\.?\s*KG|GmbH|AG|KG|OHG|UG|e\.\s?V\.|SE|mbH|Ltd\.?|Inc\.?|LLC|S\.A\.|B\.V\.)"

STANDARD_CONFIG = {
    "ueberwachte_ordner": ["%USERPROFILE%\\Downloads"],
    "ziel_ordner": "%USERPROFILE%\\Documents\\Sortiert",
    "namensschema": "{firma} {monat} {jahr}",
    "unbekannt_ordner": "Unsortiert",
    "pdf_sortieren": True,
    "word_sortieren": True,
    "excel_sortieren": True,
    "bilder_sortieren": True,
    "bilder_ordner": "Bilder",
    "bilder_schema": "{jahr}/{monat_nr} {monat}",
    "andere_sortieren": False,
    "andere_typen": {
        "Archive": [".zip", ".rar", ".7z"],
        "Videos": [".mp4", ".mov", ".mkv", ".avi"],
        "Musik": [".mp3", ".wav", ".flac", ".m4a"],
        "3D-Druck": [".stl", ".3mf", ".gcode", ".step"],
    },
    "texterkennung": True,
    "ausgaben_liste": True,
    "ausgaben_datei": "Ausgaben.xlsx",
    "vorhandene_beim_start_sortieren": False,
    "benachrichtigung": True,
    "auto_update": True,
    "preiswarnung": True,
    "preiswarnung_ab_euro": 2.0,
    "installer_nach_installation_loeschen": True,
    "email_aktiv": False,
    "email_server": "",
    "email_port": 993,
    "email_benutzer": "",
    "email_ordner": "INBOX",
    "email_absender": "",
    "email_intervall_min": 15,
    "ganzer_pc": False,
    "spiegel": [],
    "spiegel_loeschen": False,
    "installer_liegen_lassen": True,
    "installer_ordner": "Programme",
    "regeln": [],
    "ignorierte_domains": [],
}


# =============================================================== Einstellungen
def pfad_aus(text: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(text)))


def lade_config_roh() -> dict:
    cfg = dict(STANDARD_CONFIG)
    if not CONFIG_DATEI.exists() and _STANDARD_DATEI.exists():
        import shutil as _sh
        _sh.copy(_STANDARD_DATEI, CONFIG_DATEI)
    try:
        with open(CONFIG_DATEI, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    return cfg


def speichere_config_roh(cfg: dict):
    tmp = CONFIG_DATEI.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_DATEI)


def lade_config() -> dict:
    cfg = lade_config_roh()
    cfg["_ueberwacht"] = [pfad_aus(p) for p in cfg["ueberwachte_ordner"]]
    cfg["_ziel"] = pfad_aus(cfg["ziel_ordner"])
    cfg["_ignoriert"] = [d.lower() for d in cfg.get("ignorierte_domains", [])]
    return cfg


# =============================================================== Text lesen
def lies_pdf_text(pfad: Path, max_seiten=3) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(pfad))
        return "\n".join((s.extract_text() or "") for s in reader.pages[:max_seiten])
    except Exception as e:
        log.warning("PDF-Text nicht lesbar (%s): %s", pfad.name, e)
        return ""


def lies_word_text(pfad: Path) -> str:
    try:
        import docx
        d = docx.Document(str(pfad))
        teile = [p.text for p in d.paragraphs]
        for sec in d.sections:  # Briefkopf steht oft in Kopf-/Fußzeile
            teile += [p.text for p in sec.header.paragraphs]
            teile += [p.text for p in sec.footer.paragraphs]
        for t in d.tables:
            for zeile in t.rows:
                teile.append(" ".join(c.text for c in zeile.cells))
        return "\n".join(teile)
    except Exception as e:
        log.warning("Word-Text nicht lesbar (%s): %s", pfad.name, e)
        return ""


def lies_excel_text(pfad: Path) -> str:
    try:
        import openpyxl
        wb = openpyxl.load_workbook(str(pfad), read_only=True, data_only=True)
        teile = []
        for ws in wb.worksheets[:2]:
            for zeile in ws.iter_rows(max_row=200, values_only=True):
                teile.append(" ".join(str(v) for v in zeile if v is not None))
        wb.close()
        return "\n".join(teile)
    except Exception as e:
        log.warning("Excel-Text nicht lesbar (%s): %s", pfad.name, e)
        return ""


def lies_text(pfad: Path, cfg) -> tuple:
    """Gibt (text, per_ocr_gelesen) zurück."""
    endung = pfad.suffix.lower()
    if endung == ".pdf":
        text = lies_pdf_text(pfad)
        if len(text.strip()) < 30 and cfg.get("texterkennung", True):
            from ocr import pdf_text
            ocr_text = pdf_text(pfad)
            if ocr_text.strip():
                return ocr_text, True
        return text, False
    if endung in WORD_TYPEN:
        return lies_word_text(pfad), False
    if endung in EXCEL_TYPEN:
        return lies_excel_text(pfad), False
    return "", False


# =============================================================== Firma
def schoener_name(roh: str) -> str:
    roh = roh.strip(" .-_,")
    if not roh:
        return roh
    if len(roh) <= 4 and roh.isalpha():
        return roh.upper()
    if roh.islower():
        return " ".join(w.capitalize() for w in re.split(r"[-_]", roh) if w)
    return roh


def firma_aus_regeln(suchtext, regeln):
    for r in regeln:
        if r.get("suchwort") and r["suchwort"].lower() in suchtext:
            return r["ordner"]
    return None


def firma_aus_vorhandenen_ordnern(suchtext, cfg):
    ziel = cfg["_ziel"]
    try:
        ordner = [o for o in ziel.iterdir() if o.is_dir()]
    except OSError:
        return None
    sperre = {cfg["unbekannt_ordner"].lower(), cfg["bilder_ordner"].lower()}
    sperre |= {k.lower() for k in cfg.get("andere_typen", {})}
    treffer = []
    for o in ordner:
        if o.name.lower() in sperre or len(o.name) < 3:
            continue
        muster = r"(?<![a-z0-9])" + re.escape(o.name.lower()) + r"(?![a-z0-9])"
        n = len(re.findall(muster, suchtext))
        if n:
            treffer.append((n, o.name))
    return max(treffer)[1] if treffer else None


def firma_aus_domain(text, ignoriert):
    domains = re.findall(r"(?:@|www\.|https?://)([a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.[a-z]{2,6})",
                         text.lower())
    namen = []
    for d in domains:
        teile = d.split(".")
        haupt = teile[-2] if len(teile) >= 2 else teile[0]
        if d in ignoriert or haupt in ignoriert or len(haupt) < 2:
            continue
        namen.append(haupt)
    return schoener_name(Counter(namen).most_common(1)[0][0]) if namen else None


def firma_aus_rechtsform(text):
    treffer = re.findall(r"([A-ZÄÖÜ][\wÄÖÜäöüß&\-\. ]{1,40}?)\s+" + RECHTSFORMEN + r"\b", text)
    namen = []
    for name, _ in treffer:
        name = " ".join(re.sub(r"\s+", " ", name).strip().split(" ")[-3:])
        if len(name) >= 2:
            namen.append(name)
    return schoener_name(Counter(namen).most_common(1)[0][0]) if namen else None


def finde_firma(text, dateiname, cfg):
    suchtext = (text + " " + dateiname).lower()
    return (firma_aus_regeln(suchtext, cfg.get("regeln", []))
            or firma_aus_vorhandenen_ordnern(suchtext, cfg)
            or firma_aus_domain(text, cfg["_ignoriert"])
            or firma_aus_rechtsform(text))


# =============================================================== Datum
def _gueltig(j, m, t=1):
    try:
        date(j, m, t)
    except ValueError:
        return False
    return 2000 <= j <= datetime.now().year + 1


def alle_daten(text):
    """Liste von (position, jahr, monat, tag|None)."""
    funde = []
    for m in re.finditer(r"(?<!\d)(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4}|\d{2})(?!\d)", text):
        j = int(m.group(3)); j += 2000 if j < 100 else 0
        funde.append((m.start(), j, int(m.group(2)), int(m.group(1))))
    for m in re.finditer(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", text):
        funde.append((m.start(), int(m.group(1)), int(m.group(2)), int(m.group(3))))
    for m in re.finditer(r"(?:(\d{1,2})\.\s*)?\b([A-Za-zÄäÖöÜü]{3,9})\.?\s+(\d{4})\b", text):
        mo = MONAT_NACH_NAME.get(m.group(2).lower())
        if mo:
            tag = int(m.group(1)) if m.group(1) else None
            funde.append((m.start(), int(m.group(3)), mo, tag))
    return sorted(f for f in funde if _gueltig(f[1], f[2], f[3] or 1))


def datum_nach_schluessel(text, schluessel, abstand=60):
    funde = alle_daten(text)
    for k in re.finditer(schluessel, text, re.IGNORECASE):
        naechste = [f for f in funde if 0 <= f[0] - k.end() <= abstand]
        if naechste:
            return min(naechste)[1:]
    return None


def finde_datum(text, dateiname, pfad: Path):
    """(jahr, monat, tag|None)"""
    treffer = datum_nach_schluessel(
        text, r"(Rechnungsdatum|Belegdatum|Datum|Abrechnungsmonat|Leistungszeitraum|"
              r"Abrechnungszeitraum|Zeitraum|Invoice date|Date)")
    if treffer:
        return treffer
    funde = alle_daten(text) or alle_daten(dateiname.replace("_", " "))
    if funde:
        return funde[0][1:]
    t = datetime.fromtimestamp(pfad.stat().st_mtime)
    return t.year, t.month, t.day


def bild_datum(pfad: Path):
    try:
        from PIL import Image
        with Image.open(pfad) as img:
            exif = img.getexif()
            wert = exif.get_ifd(0x8769).get(36867) or exif.get(306)
        if wert:
            t = datetime.strptime(str(wert)[:19], "%Y:%m:%d %H:%M:%S")
            return t.year, t.month
    except Exception:
        pass
    m = re.search(r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})", pfad.stem)
    if m and _gueltig(int(m.group(1)), int(m.group(2)), int(m.group(3))):
        return int(m.group(1)), int(m.group(2))
    t = datetime.fromtimestamp(pfad.stat().st_mtime)
    return t.year, t.month


# =============================================================== Planen
def sauberer_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    return re.sub(r"\s+", " ", name).strip(" .")


def freier_pfad(pfad: Path) -> Path:
    if not pfad.exists():
        return pfad
    i = 2
    while True:
        k = pfad.with_name(f"{pfad.stem} ({i}){pfad.suffix}")
        if not k.exists():
            return k
        i += 1


def art_der_datei(pfad: Path, cfg):
    e = pfad.suffix.lower()
    if e in INSTALLER_TYPEN:
        if cfg.get("installer_liegen_lassen", True):
            return None
        return "anderes:" + cfg.get("installer_ordner", "Programme")
    if e == ".pdf" and cfg["pdf_sortieren"]:
        return "dokument"
    if e in WORD_TYPEN and cfg["word_sortieren"]:
        return "dokument"
    if e in EXCEL_TYPEN and cfg["excel_sortieren"]:
        return "dokument"
    if e in BILD_TYPEN and cfg["bilder_sortieren"]:
        return "bild"
    if cfg["andere_sortieren"]:
        for ordner, endungen in cfg.get("andere_typen", {}).items():
            if e in [x.lower() for x in endungen]:
                return "anderes:" + ordner
    return None


def plane(pfad: Path, cfg) -> dict:
    """Ermittelt das Ziel. Gibt dict mit ziel, firma, text, art zurück (oder None)."""
    art = art_der_datei(pfad, cfg)
    if not art:
        return None
    ziel_root = cfg["_ziel"]
    info = {"art": art, "firma": None, "text": "", "ocr": False, "datum": None}

    if art == "bild":
        j, mo = bild_datum(pfad)
        unter = cfg["bilder_schema"].format(jahr=j, monat=MONATE[mo - 1], monat_nr=f"{mo:02d}")
        teile = [sauberer_name(t) for t in re.split(r"[\\/]", unter) if t.strip()]
        info["ziel"] = ziel_root.joinpath(cfg["bilder_ordner"], *teile, pfad.name)
        return info

    if art.startswith("anderes:"):
        info["ziel"] = ziel_root / art.split(":", 1)[1] / pfad.name
        return info

    text, per_ocr = lies_text(pfad, cfg)
    firma = finde_firma(text, pfad.stem, cfg)
    j, mo, tag = finde_datum(text, pfad.stem, pfad)
    info.update(text=text, ocr=per_ocr, firma=firma, datum=(j, mo, tag))
    if firma:
        name = sauberer_name(cfg["namensschema"].format(
            firma=firma, monat=MONATE[mo - 1], monat_nr=f"{mo:02d}", jahr=j,
            tag=f"{(tag or 1):02d}"))
        info["ziel"] = ziel_root / sauberer_name(firma) / (name + pfad.suffix.lower())
    else:
        info["ziel"] = ziel_root / cfg["unbekannt_ordner"] / pfad.name
    return info


# =============================================================== Ganzer PC
# Ordner, die beim Überwachen des ganzen PCs nie angefasst werden
PC_SPERRE = {"windows", "program files", "program files (x86)", "programdata", "appdata",
             "$recycle.bin", "system volume information", "recovery", "msocache", "perflogs",
             "$windows.~bt", "$windows.~ws", "$winreagent", "windows.old", "config.msi",
             "intel", "amd", "nvidia", "drivers", "boot", "efi",
             "node_modules", "__pycache__", "steamapps", "steamlibrary", "epic games",
             "xboxgames", "windowsapps", "onedrivetemp"}


def lokale_laufwerke():
    """Alle festen (lokalen) Laufwerke, z. B. C:\\ und D:\\ – keine Netzlaufwerke/USB-Sticks."""
    if os.name == "nt":
        import ctypes
        maske = ctypes.windll.kernel32.GetLogicalDrives()
        ergebnis = []
        for i in range(26):
            if maske & (1 << i):
                wurzel = f"{chr(65 + i)}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(wurzel) == 3:   # DRIVE_FIXED
                    ergebnis.append(Path(wurzel))
        return ergebnis
    test = os.environ.get("DATEISORTIERER_TEST_LAUFWERKE", "")
    return [Path(p) for p in test.split(os.pathsep) if p]


def _innerhalb(pfad: Path, ordner: Path) -> bool:
    try:
        pfad.relative_to(ordner)
        return True
    except ValueError:
        return False


def pc_weit_ausgeschlossen(pfad: Path, cfg) -> bool:
    teile = [t.lower() for t in pfad.parts[:-1]]
    if any(t in PC_SPERRE or t.startswith(".") for t in teile):
        return True
    gesperrt = [cfg["_ziel"], DATEN_ORDNER, PROGRAMM_ORDNER.parent]
    gesperrt += [pfad_aus(e.get("ziel", "")) for e in cfg.get("spiegel", []) or [] if e.get("ziel")]
    if any(_innerhalb(pfad, g) for g in gesperrt):
        return True
    # Dateien direkt in den normal überwachten Ordnern erledigt die normale Überwachung
    return any(pfad.parent == o for o in cfg["_ueberwacht"])


def ist_heruntergeladen(pfad: Path) -> bool:
    """Windows markiert Dateien aus dem Internet und aus E-Mails ("Mark of the Web")."""
    if os.name != "nt":
        return os.environ.get("DATEISORTIERER_TEST_HERUNTERGELADEN", "") in pfad.name \
            and bool(os.environ.get("DATEISORTIERER_TEST_HERUNTERGELADEN"))
    try:
        with open(str(pfad) + ":Zone.Identifier", encoding="utf-8", errors="ignore") as f:
            inhalt = f.read()
        m = re.search(r"ZoneId=(\d)", inhalt)
        return m is None or int(m.group(1)) >= 3      # 3 = Internet, 4 = nicht vertrauenswürdig
    except OSError:
        return False


# =============================================================== Verlauf
def lade_verlauf() -> dict:
    with _datei_lock:
        try:
            with open(VERLAUF_DATEI, encoding="utf-8") as f:
                v = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            v = {}
    v.setdefault("eintraege", [])
    v.setdefault("nicht_sortieren", [])
    return v


def speichere_verlauf(v: dict):
    v["eintraege"] = v["eintraege"][-300:]
    v["nicht_sortieren"] = [p for p in v["nicht_sortieren"] if Path(p).exists()]
    with _datei_lock:
        tmp = VERLAUF_DATEI.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False, indent=1)
        os.replace(tmp, VERLAUF_DATEI)


def soll_ignoriert_werden(pfad: Path) -> bool:
    return str(pfad) in lade_verlauf()["nicht_sortieren"]


# =============================================================== Ausführen
def ziel_erreichbar(cfg) -> bool:
    """Prüft, ob der Zielordner (z. B. auf der NAS) gerade erreichbar ist."""
    try:
        cfg["_ziel"].mkdir(parents=True, exist_ok=True)
        return cfg["_ziel"].is_dir()
    except OSError:
        return False


def warte_bis_fertig(pfad: Path, timeout=180) -> bool:
    letzte, start = -1, time.time()
    while time.time() - start < timeout:
        try:
            g = pfad.stat().st_size
            if g == letzte and g > 0:
                with open(pfad, "rb"):
                    return True
            letzte = g
        except FileNotFoundError:
            return False
        except OSError:
            pass
        time.sleep(1.5)
    return False


def kommt_infrage(pfad: Path, cfg) -> bool:
    n = pfad.name
    if pfad.suffix.lower() in TEMP_ENDUNGEN or n.startswith(("~$", ".")) or n.lower() == "desktop.ini":
        return False
    return art_der_datei(pfad, cfg) is not None


def verarbeite(pfad: Path, cfg) -> tuple:
    """Rückgabe: ("ok", ziel, warnung|None) | ("warten", None, None) wenn NAS fehlt |
    ("aus", grund, None)."""
    if not pfad.is_file() or not kommt_infrage(pfad, cfg):
        return ("aus", "kein passender Typ", None)
    if soll_ignoriert_werden(pfad):
        return ("aus", "rückgängig gemacht – bleibt liegen", None)
    if not warte_bis_fertig(pfad):
        log.warning("Übersprungen (nicht fertig oder gesperrt): %s", pfad.name)
        return ("aus", "gesperrt", None)
    if not ziel_erreichbar(cfg):
        log.warning("Zielordner nicht erreichbar (NAS aus?): %s – %s wartet", cfg["_ziel"], pfad.name)
        return ("warten", None, None)

    info = plane(pfad, cfg)
    if not info:
        return ("aus", "kein Ziel", None)
    ziel = info["ziel"]

    # Welche Ordner werden neu angelegt? (für Rückgängig)
    neue_ordner, p = [], ziel.parent
    while not p.exists() and p != cfg["_ziel"]:
        neue_ordner.append(str(p))
        p = p.parent
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel = freier_pfad(ziel)
    shutil.move(str(pfad), str(ziel))

    eintrag = {"id": uuid.uuid4().hex[:10], "zeit": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
               "von": str(pfad), "nach": str(ziel), "neue_ordner": neue_ordner,
               "firma": info.get("firma"), "rechnung": False}
    if info["ocr"]:
        log.info("Per Texterkennung gelesen: %s", pfad.name)

    if info["art"] == "dokument" and cfg.get("ausgaben_liste", True) and info["text"]:
        try:
            import rechnungen
            if rechnungen.eintragen(info, ziel, cfg):
                eintrag["rechnung"] = True
        except Exception as e:
            log.error("Ausgaben-Liste: %s", e)

    v = lade_verlauf()
    v["eintraege"].append(eintrag)
    speichere_verlauf(v)
    log.info("%s  ->  %s", pfad.name, ziel)
    return ("ok", ziel, info.get("warnung"))


def rueckgaengig(cfg, eintrag_id=None) -> str:
    """Macht den letzten (oder einen bestimmten) Eintrag rückgängig. Gibt Meldung zurück."""
    v = lade_verlauf()
    if not v["eintraege"]:
        return "Es gibt nichts rückgängig zu machen."
    if eintrag_id:
        kandidaten = [e for e in v["eintraege"] if e["id"] == eintrag_id]
        if not kandidaten:
            return "Eintrag nicht gefunden."
        e = kandidaten[0]
    else:
        e = v["eintraege"][-1]
    nach, von = Path(e["nach"]), Path(e["von"])
    if not nach.exists():
        v["eintraege"].remove(e)
        speichere_verlauf(v)
        return f"Datei existiert nicht mehr: {nach.name}"
    zurueck = freier_pfad(von)
    # zuerst merken, damit die Überwachung die Datei nicht gleich wieder einsortiert
    v["nicht_sortieren"].append(str(zurueck))
    v["eintraege"].remove(e)
    with _datei_lock:
        tmp = VERLAUF_DATEI.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False, indent=1)
        os.replace(tmp, VERLAUF_DATEI)
    shutil.move(str(nach), str(zurueck))
    for o in e.get("neue_ordner", []):  # tiefste zuerst
        try:
            Path(o).rmdir()
        except OSError:
            pass
    if e.get("rechnung"):
        try:
            import rechnungen
            rechnungen.entfernen(nach, cfg)
        except Exception as ex:
            log.error("Ausgaben-Liste (Entfernen): %s", ex)
    log.info("Rückgängig: %s  ->  %s", nach.name, zurueck)
    return f"Zurück verschoben: {zurueck.name}"
