# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - import / export Excel (.xlsx) et CSV, sans bibliothèque externe."""
import csv
import io
import re
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape


def _col(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def ecrire_xlsx(titre_feuille, lignes, largeurs=None):
    """lignes : liste de listes (la première ligne est l'en-tête). Retourne les octets du fichier .xlsx."""
    titre = re.sub(r"[\[\]\*\?/\\:]", " ", titre_feuille)[:31] or "Feuille"
    rows = []
    for i, ligne in enumerate(lignes):
        cells = []
        for j, v in enumerate(ligne):
            ref = f"{_col(j)}{i + 1}"
            style = ' s="1"' if i == 0 else ""
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cells.append(f'<c r="{ref}"{style}><v>{v}</v></c>')
            elif v is None or v == "":
                cells.append(f'<c r="{ref}"{style}/>')
            else:
                cells.append(f'<c r="{ref}"{style} t="inlineStr"><is><t xml:space="preserve">'
                             f'{escape(str(v))}</t></is></c>')
        rows.append(f'<row r="{i + 1}">{"".join(cells)}</row>')
    cols = ""
    if largeurs:
        cols = "<cols>" + "".join(f'<col min="{k + 1}" max="{k + 1}" width="{w}" customWidth="1"/>'
                                  for k, w in enumerate(largeurs)) + "</cols>"
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'{cols}<sheetData>{"".join(rows)}</sheetData></worksheet>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill>'
              '<fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF0B1F4B"/></patternFill></fill></fills>'
              '<borders count="1"><border/></borders>'
              '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
              '<cellXfs count="2"><xf/><xf fontId="1" fillId="2" applyFont="1" applyFill="1"/></cellXfs>'
              '</styleSheet>')
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          f'<sheets><sheet name="{escape(titre)}" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
               'relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
               'relationships/styles" Target="styles.xml"/></Relationships>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
             'spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-'
             'officedocument.spreadsheetml.worksheet+xml"/>'
             '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
             'spreadsheetml.styles+xml"/></Types>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/styles.xml", styles)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def ecrire_csv(lignes):
    """CSV lisible directement par Excel en français (séparateur ';', UTF-8 avec BOM)."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    for ligne in lignes:
        w.writerow(["" if v is None else v for v in ligne])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _ns(tag):
    return "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}" + tag


def lire_xlsx(octets):
    try:
        z = zipfile.ZipFile(io.BytesIO(octets))
    except zipfile.BadZipFile:
        raise ValueError("Fichier Excel illisible (format .xlsx attendu).")
    partages = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(_ns("si")):
            partages.append("".join(t.text or "" for t in si.iter(_ns("t"))))
    feuille = next((n for n in sorted(z.namelist()) if n.startswith("xl/worksheets/sheet")), None)
    if not feuille:
        raise ValueError("Aucune feuille trouvée dans le fichier Excel.")
    lignes = []
    for row in ET.fromstring(z.read(feuille)).iter(_ns("row")):
        cellules = {}
        for c in row.iter(_ns("c")):
            m = re.match(r"([A-Z]+)", c.get("r", ""))
            if not m:
                continue
            idx = 0
            for ch in m.group(1):
                idx = idx * 26 + ord(ch) - 64
            t = c.get("t")
            if t == "s":
                v = c.find(_ns("v"))
                val = partages[int(v.text)] if v is not None and v.text else ""
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(_ns("t")))
            else:
                v = c.find(_ns("v"))
                val = v.text if v is not None and v.text is not None else ""
                if re.fullmatch(r"-?\d+\.0", val):
                    val = val[:-2]
            cellules[idx - 1] = val.strip()
        if cellules:
            lignes.append([cellules.get(i, "") for i in range(max(cellules) + 1)])
    return lignes


def lire_csv(octets):
    try:
        texte = octets.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = octets.decode("cp1252")
    delim = ";" if texte.count(";") >= texte.count(",") else ","
    return [[c.strip() for c in ligne] for ligne in csv.reader(io.StringIO(texte), delimiter=delim)
            if any(c.strip() for c in ligne)]


def lire_tableur(nom_fichier, octets):
    if nom_fichier.lower().endswith(".xlsx"):
        return lire_xlsx(octets)
    if nom_fichier.lower().endswith((".csv", ".txt")):
        return lire_csv(octets)
    raise ValueError("Format non pris en charge : utilisez un fichier .xlsx ou .csv.")
