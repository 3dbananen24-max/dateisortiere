# -*- coding: utf-8 -*-
"""Liest aus Rechnungen Betrag, Rechnungsnummer und Fälligkeit und trägt sie in Ausgaben.xlsx ein."""
import json
import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from kern import DATEN_ORDNER, alle_daten, datum_nach_schluessel

log = logging.getLogger("dateisortierer")
AUSSTEHEND = DATEN_ORDNER / "ausgaben_ausstehend.json"
PREISE = DATEN_ORDNER / "preise.json"   # Verlauf der Beträge je Firma (für die Preiswarnung)

SPALTEN = ["Eingang", "Firma", "Rechnungsdatum", "Rechnungsnr.", "Betrag",
           "Fällig am", "Zahlart", "Bezahlt", "Datei"]
BREITEN = [18, 22, 15, 18, 13, 13, 13, 9, 60]

BETRAG = r"(-?\d{1,3}(?:[.\s]\d{3})*,\d{2}|-?\d+,\d{2}|-?\d{1,3}(?:,\d{3})*\.\d{2})"
STARKE_SCHLUESSEL = [r"Rechnungsbetrag", r"Gesamtbetrag", r"Endbetrag", r"Zahlbetrag",
                     r"zu\s+zahlen(?:der\s+Betrag)?", r"Gesamtsumme", r"Summe\s+brutto",
                     r"Bruttobetrag", r"Total", r"Gesamt", r"Summe", r"Betrag"]


def _zahl(s: str) -> float:
    s = s.replace(" ", "")
    if re.search(r",\d{2}$", s):
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    return float(s)


def ist_rechnung(text: str) -> bool:
    return bool(re.search(r"\bRechnung\b|Rechnungsnummer|Rechnungs-?Nr|\bInvoice\b", text, re.I))


def finde_betrag(text: str):
    for k in STARKE_SCHLUESSEL:
        for m in re.finditer(k, text, re.I):
            danach = text[m.end():m.end() + 80]
            z = re.search(BETRAG, danach)
            if z:
                try:
                    return _zahl(z.group(1))
                except ValueError:
                    pass
    # Notlösung: größter Betrag mit €-Zeichen
    werte = []
    for m in re.finditer(BETRAG + r"\s*(?:€|EUR)|(?:€|EUR)\s*" + BETRAG, text):
        try:
            werte.append(_zahl(m.group(1) or m.group(2)))
        except ValueError:
            pass
    return max(werte) if werte else None


def finde_nummer(text: str):
    m = re.search(r"Rechnungs?\s*-?\s*(?:nummer|nr\.?|no\.?)\s*[:#.]?\s*([A-Z0-9][A-Z0-9\-/]{2,})",
                  text, re.I)
    if not m:
        m = re.search(r"Invoice\s*(?:number|no\.?|#)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/]{2,})", text, re.I)
    return m.group(1) if m else None


def finde_faelligkeit(text: str, rechnungsdatum):
    t = datum_nach_schluessel(text, r"(fällig\s*(?:am|bis|zum)?|Fälligkeit(?:sdatum)?|zahlbar\s+bis"
                                    r"(?:\s+zum)?|Zahlungsziel|spätestens(?:\s+am|\s+bis)?|"
                                    r"Abbuchung\s+(?:am|ab)|abgebucht\s+(?:am|ab)|Due date)", 40)
    if t and t[2]:
        return date(t[0], t[1], t[2])
    # "Der Betrag wird am 15.06.2026 per Lastschrift abgebucht" – Datum steht davor
    funde = alle_daten(text)
    for k in re.finditer(r"abgebucht|eingezogen|Lastschrift|belastet", text, re.I):
        davor = [f for f in funde if 0 <= k.start() - f[0] <= 60 and f[3]]
        if davor:
            _, j, mo, tag = max(davor)
            return date(j, mo, tag)
    m = re.search(r"innerhalb\s+(?:von\s+)?(\d{1,3})\s+Tagen", text, re.I)
    if m and rechnungsdatum:
        return rechnungsdatum + timedelta(days=int(m.group(1)))
    return None


def finde_zahlart(text: str):
    if re.search(r"Lastschrift|abgebucht|Abbuchung|SEPA-Mandat", text, re.I):
        return "Lastschrift"
    if re.search(r"PayPal", text, re.I):
        return "PayPal"
    if re.search(r"Kreditkarte", text, re.I):
        return "Kreditkarte"
    if re.search(r"überweisen|Überweisung|IBAN", text, re.I):
        return "Überweisung"
    return ""


def analysiere(info: dict) -> dict:
    text = info["text"]
    if not ist_rechnung(text):
        return None
    j, mo, tag = info["datum"]
    rdatum = date(j, mo, tag) if tag else None
    return {"firma": info.get("firma") or "?", "rechnungsdatum": rdatum,
            "nummer": finde_nummer(text), "betrag": finde_betrag(text),
            "faellig": finde_faelligkeit(text, rdatum), "zahlart": finde_zahlart(text)}


# --------------------------------------------------------------- Excel
def _excel_pfad(cfg) -> Path:
    return cfg["_ziel"] / cfg.get("ausgaben_datei", "Ausgaben.xlsx")


def _oeffne(pfad: Path):
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    if pfad.exists():
        wb = openpyxl.load_workbook(pfad)
        return wb, wb.active
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ausgaben"
    ws.append(SPALTEN)
    for i, b in enumerate(BREITEN, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = b
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="2F5496")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = "A1:I1"
    return wb, ws


def _schreibe_zeile(cfg, daten: dict):
    pfad = _excel_pfad(cfg)
    wb, ws = _oeffne(pfad)
    ws.append([datetime.fromisoformat(daten["eingang"]), daten["firma"],
               date.fromisoformat(daten["rechnungsdatum"]) if daten["rechnungsdatum"] else None,
               daten["nummer"], daten["betrag"],
               date.fromisoformat(daten["faellig"]) if daten["faellig"] else None,
               daten["zahlart"], "", daten["datei"]])
    r = ws.max_row
    ws.cell(r, 1).number_format = "DD.MM.YYYY HH:MM"
    ws.cell(r, 3).number_format = "DD.MM.YYYY"
    ws.cell(r, 5).number_format = '#,##0.00 "€"'
    ws.cell(r, 6).number_format = "DD.MM.YYYY"
    ws.cell(r, 9).hyperlink = daten["datei"]
    ws.cell(r, 9).style = "Hyperlink"
    ws.auto_filter.ref = f"A1:I{r}"
    wb.save(pfad)


def _lade_ausstehend():
    try:
        return json.loads(AUSSTEHEND.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _speichere_ausstehend(liste):
    if liste:
        AUSSTEHEND.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
    elif AUSSTEHEND.exists():
        AUSSTEHEND.unlink()


def eintragen(info: dict, ziel: Path, cfg) -> bool:
    r = analysiere(info)
    if not r:
        return False
    daten = {"eingang": datetime.now().isoformat(timespec="seconds"), "firma": r["firma"],
             "rechnungsdatum": r["rechnungsdatum"].isoformat() if r["rechnungsdatum"] else None,
             "nummer": r["nummer"], "betrag": r["betrag"],
             "faellig": r["faellig"].isoformat() if r["faellig"] else None,
             "zahlart": r["zahlart"], "datei": str(ziel)}
    info["warnung"] = preis_pruefen(daten, cfg)
    try:
        _schreibe_zeile(cfg, daten)
        log.info("Ausgaben-Liste: %s %s €", r["firma"], r["betrag"])
    except PermissionError:
        log.warning("Ausgaben.xlsx ist geöffnet – Eintrag wird später nachgetragen")
        liste = _lade_ausstehend()
        liste.append(daten)
        _speichere_ausstehend(liste)
    return True


# --------------------------------------------------------------- Preiswarnung
def _lade_preise() -> dict:
    try:
        return json.loads(PREISE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _speichere_preise(p: dict):
    PREISE.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")


def _euro(x: float) -> str:
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def preis_pruefen(daten: dict, cfg):
    """Merkt sich den Betrag und gibt eine Warnung zurück, wenn er deutlich über der
    letzten Rechnung derselben Firma liegt."""
    betrag, firma = daten.get("betrag"), (daten.get("firma") or "").strip()
    if betrag is None or not firma or firma == "?":
        return None
    preise = _lade_preise()
    schluessel = firma.lower()
    liste = preise.setdefault(schluessel, [])
    stichtag = daten.get("rechnungsdatum") or daten["eingang"][:10]
    frueher = sorted((e for e in liste if e["datum"] <= stichtag and e["datei"] != daten["datei"]),
                     key=lambda e: e["datum"])
    liste.append({"datum": stichtag, "betrag": betrag, "datei": daten["datei"]})
    del liste[:-36]
    _speichere_preise(preise)
    if not frueher or not cfg.get("preiswarnung", True):
        return None
    alt = frueher[-1]["betrag"]
    grenze = float(cfg.get("preiswarnung_ab_euro", 2.0))
    if betrag - alt >= grenze:
        prozent = f" (+{(betrag - alt) / alt * 100:.0f} %)" if alt > 0 else ""
        text = (f"{firma}: Die neue Rechnung ist {_euro(betrag - alt)} teurer als die letzte"
                f"{prozent} – {_euro(alt)} → {_euro(betrag)}.")
        log.warning("Preiswarnung: %s", text)
        return text
    return None


def preis_entfernen(datei: Path):
    preise = _lade_preise()
    geaendert = False
    for liste in preise.values():
        vorher = len(liste)
        liste[:] = [e for e in liste if e["datei"] != str(datei)]
        geaendert |= len(liste) != vorher
    if geaendert:
        _speichere_preise(preise)


def nachtragen(cfg):
    """Trägt Einträge nach, die nicht geschrieben werden konnten (Datei war geöffnet)."""
    liste = _lade_ausstehend()
    if not liste:
        return
    rest = []
    for d in liste:
        try:
            _schreibe_zeile(cfg, d)
        except (PermissionError, OSError):
            rest.append(d)
    _speichere_ausstehend(rest)


def entfernen(datei: Path, cfg):
    preis_entfernen(datei)
    liste = _lade_ausstehend()
    neu = [d for d in liste if d["datei"] != str(datei)]
    if len(neu) != len(liste):
        _speichere_ausstehend(neu)
        return
    pfad = _excel_pfad(cfg)
    if not pfad.exists():
        return
    wb, ws = _oeffne(pfad)
    for r in range(ws.max_row, 1, -1):
        if ws.cell(r, 9).value == str(datei):
            ws.delete_rows(r)
            break
    wb.save(pfad)
