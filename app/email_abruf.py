# -*- coding: utf-8 -*-
"""Holt PDF-, Word- und Excel-Anhänge aus dem E-Mail-Postfach (IMAP) und legt sie zum
Einsortieren in den Eingangsordner. Die E-Mails selbst bleiben unverändert (nicht als
gelesen markiert, nicht gelöscht). Das Passwort liegt im Windows-Anmeldeinformations-
Tresor, nicht in einer Datei."""
import email
import imaplib
import json
import logging
import re
from datetime import date, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr
from pathlib import Path

import kern

log = logging.getLogger("dateisortierer")
STATUS = kern.DATEN_ORDNER / "email_status.json"
EINGANG = kern.DATEN_ORDNER / "E-Mail-Eingang"
TRESOR_DIENST = "Dateisortierer-E-Mail"
ENDUNGEN = {".pdf", ".docx", ".xlsx"}

ANBIETER = {
    "GMX": ("imap.gmx.net", 993),
    "WEB.DE": ("imap.web.de", 993),
    "Gmail (App-Passwort nötig)": ("imap.gmail.com", 993),
    "T-Online": ("secureimap.t-online.de", 993),
    "Outlook / Hotmail": ("outlook.office365.com", 993),
    "iCloud (App-Passwort nötig)": ("imap.mail.me.com", 993),
    "Freenet": ("mx.freenet.de", 993),
    "Eigener Server": ("", 993),
}


# ------------------------------------------------------------------ Passwort
def passwort_speichern(benutzer: str, passwort: str):
    import keyring
    keyring.set_password(TRESOR_DIENST, benutzer, passwort)


def passwort_lesen(benutzer: str):
    try:
        import keyring
        return keyring.get_password(TRESOR_DIENST, benutzer)
    except Exception as e:
        log.warning("E-Mail: Passwort nicht lesbar (%s)", e)
        return None


# ------------------------------------------------------------------ Hilfen
def _text(roh) -> str:
    if roh is None:
        return ""
    try:
        return str(make_header(decode_header(roh)))
    except Exception:
        return str(roh)


def _sauber(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\r\n\t]', "_", name).strip(" .")
    return name or "Anhang"


def _lade_status() -> dict:
    try:
        return json.loads(STATUS.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _speichere_status(s: dict):
    STATUS.write_text(json.dumps(s, indent=1), encoding="utf-8")


def _verbinden(cfg, passwort=None):
    server = cfg.get("email_server", "").strip()
    benutzer = cfg.get("email_benutzer", "").strip()
    passwort = passwort or passwort_lesen(benutzer)
    if not server or not benutzer or not passwort:
        raise RuntimeError("Server, Benutzername oder Passwort fehlen.")
    m = imaplib.IMAP4_SSL(server, int(cfg.get("email_port") or 993), timeout=30)
    m.login(benutzer, passwort)
    return m


def verbindung_testen(cfg, passwort=None) -> str:
    m = _verbinden(cfg, passwort)
    try:
        typ, daten = m.select(f'"{cfg.get("email_ordner") or "INBOX"}"', readonly=True)
        if typ != "OK":
            raise RuntimeError(f"Ordner „{cfg.get('email_ordner')}“ nicht gefunden.")
        return f"Verbindung klappt – {int(daten[0])} E-Mails im Ordner."
    finally:
        try:
            m.logout()
        except Exception:
            pass


def _absender_passt(absender: str, betreff: str, filter_text: str) -> bool:
    woerter = [w.strip().lower() for w in re.split(r"[,;]", filter_text or "") if w.strip()]
    if not woerter:
        return True
    suchtext = (absender + " " + betreff).lower()
    return any(w in suchtext for w in woerter)


# ------------------------------------------------------------------ Abrufen
def abrufen(cfg, tage_beim_ersten_mal=30) -> list:
    """Lädt neue Anhänge herunter. Gibt die Liste der gespeicherten Dateien zurück."""
    EINGANG.mkdir(parents=True, exist_ok=True)
    ordner = cfg.get("email_ordner") or "INBOX"
    konto = f'{cfg.get("email_benutzer")}@{cfg.get("email_server")}/{ordner}'
    status = _lade_status()
    stand = status.get(konto, {})
    gespeichert = []

    m = _verbinden(cfg)
    try:
        typ, _ = m.select(f'"{ordner}"', readonly=True)
        if typ != "OK":
            raise RuntimeError(f"Ordner „{ordner}“ nicht gefunden.")
        uidvalidity = None
        try:
            typ, d = m.response("UIDVALIDITY")
            uidvalidity = d[0].decode() if d and d[0] else None
        except Exception:
            pass
        if stand.get("uidvalidity") != uidvalidity:
            stand = {"uidvalidity": uidvalidity, "letzte_uid": 0}
        seit = (date.today() - timedelta(days=tage_beim_ersten_mal)).strftime("%d-%b-%Y")
        if stand["letzte_uid"]:
            typ, d = m.uid("search", None, f"UID {stand['letzte_uid'] + 1}:*")
        else:
            typ, d = m.uid("search", None, f"SINCE {seit}")
        uids = [int(u) for u in (d[0].split() if d and d[0] else [])]
        uids = [u for u in uids if u > stand["letzte_uid"]]

        filter_text = cfg.get("email_absender", "")
        for uid in sorted(uids):
            typ, teile = m.uid("fetch", str(uid), "(BODY.PEEK[])")
            if typ != "OK" or not teile or not isinstance(teile[0], tuple):
                stand["letzte_uid"] = uid
                continue
            nachricht = email.message_from_bytes(teile[0][1])
            von = _text(nachricht.get("From"))
            absender = parseaddr(von)[1] or von
            betreff = _text(nachricht.get("Subject"))
            if _absender_passt(von, betreff, filter_text):
                for teil in nachricht.walk():
                    if teil.get_content_maintype() == "multipart":
                        continue
                    name = _text(teil.get_filename())
                    if not name and teil.get_content_type() == "application/pdf":
                        name = "Anhang.pdf"
                    if not name or Path(name).suffix.lower() not in ENDUNGEN:
                        continue
                    inhalt = teil.get_payload(decode=True)
                    if not inhalt:
                        continue
                    ziel = kern.freier_pfad(EINGANG / _sauber(name))
                    ziel.write_bytes(inhalt)
                    gespeichert.append(ziel)
                    log.info("E-Mail: Anhang „%s“ von %s geholt", name, absender)
            stand["letzte_uid"] = uid
    finally:
        status[konto] = stand
        _speichere_status(status)
        try:
            m.logout()
        except Exception:
            pass
    return gespeichert
