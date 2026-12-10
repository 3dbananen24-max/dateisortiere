# -*- coding: utf-8 -*-
"""Texterkennung für eingescannte PDFs.

1. Wahl: die in Windows eingebaute Texterkennung (Paket "winocr", kein Extra-Programm nötig).
2. Wahl: Tesseract, falls installiert (https://github.com/UB-Mannheim/tesseract/wiki).
"""
import logging
import os
import shutil

log = logging.getLogger("dateisortierer")

_TESSERACT_PFADE = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


def _mit_windows(img):
    import winocr
    for sprache in ("de", "de-DE", "en"):
        try:
            ergebnis = winocr.recognize_pil_sync(img.convert("RGBA"), sprache)
            text = ergebnis.get("text", "") if isinstance(ergebnis, dict) else str(ergebnis)
            if text.strip():
                return text
        except Exception:
            continue
    return ""


def _mit_tesseract(img):
    import pytesseract
    if not shutil.which("tesseract"):
        for p in _TESSERACT_PFADE:
            if os.path.exists(p):
                pytesseract.pytesseract.tesseract_cmd = p
                break
    try:
        sprachen = pytesseract.get_languages(config="")
        lang = "+".join(s for s in ("deu", "eng") if s in sprachen) or "eng"
    except Exception:
        lang = "eng"
    return pytesseract.image_to_string(img, lang=lang)


def bild_text(img) -> str:
    for verfahren in (_mit_windows, _mit_tesseract):
        try:
            text = verfahren(img)
            if text and text.strip():
                return text
        except Exception:
            continue
    return ""


def pdf_text(pfad, max_seiten=2) -> str:
    try:
        import pypdfium2 as pdfium
    except ImportError:
        log.warning("Texterkennung: pypdfium2 fehlt")
        return ""
    texte = []
    try:
        pdf = pdfium.PdfDocument(str(pfad))
        for i in range(min(len(pdf), max_seiten)):
            img = pdf[i].render(scale=2.5).to_pil()
            texte.append(bild_text(img))
        pdf.close()
    except Exception as e:
        log.warning("Texterkennung fehlgeschlagen (%s): %s", pfad, e)
    text = "\n".join(texte)
    if not text.strip():
        log.info("Texterkennung: kein Text gefunden in %s", getattr(pfad, "name", pfad))
    return text
