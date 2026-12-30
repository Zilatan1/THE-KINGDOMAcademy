# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - génération des documents PDF (nécessite reportlab)."""
import io
from datetime import datetime
from xml.sax.saxutils import escape

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, A5, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader, simpleSplit
    from reportlab.pdfgen import canvas as pdfcanvas
    from reportlab.platypus import (Image, KeepInFrame, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                    Table, TableStyle)
    DISPONIBLE = True
except ImportError:  # l'application reste utilisable : pages imprimables à la place
    DISPONIBLE = False

if DISPONIBLE:
    BLEU = colors.HexColor("#0B1F4B")
    OR = colors.HexColor("#D4A017")
    OR_CLAIR = colors.HexColor("#F8EBBE")
    ZEBRE = colors.HexColor("#EEF1F8")
    ROUGE = colors.HexColor("#B3261E")
    VERT = colors.HexColor("#1E7B4A")


def _p(texte, style):
    return Paragraph(escape(str(texte)), style)


def _styles():
    s = {}
    s["n"] = ParagraphStyle("n", fontName="Helvetica", fontSize=9, leading=11)
    s["g"] = ParagraphStyle("g", parent=s["n"], fontName="Helvetica-Bold")
    s["petit"] = ParagraphStyle("petit", parent=s["n"], fontSize=7, leading=8.5)
    s["c"] = ParagraphStyle("c", parent=s["n"], alignment=1)
    s["th"] = ParagraphStyle("th", parent=s["n"], fontName="Helvetica-Bold", fontSize=8, leading=9,
                             textColor=colors.white, alignment=1)
    s["etab"] = ParagraphStyle("etab", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=BLEU,
                               alignment=1)
    s["adr"] = ParagraphStyle("adr", parent=s["n"], alignment=1, textColor=colors.HexColor("#555555"))
    s["titre"] = ParagraphStyle("titre", fontName="Helvetica-Bold", fontSize=11.5, leading=14, textColor=BLEU,
                                alignment=1, backColor=OR_CLAIR, borderPadding=(4, 4, 4, 4))
    s["h2"] = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11, leading=13, textColor=BLEU,
                             spaceBefore=8, spaceAfter=3)
    return s


def _logo(ctx, hauteur):
    chemin = ctx.get("logo")
    if not chemin:
        return None
    try:
        from reportlab.lib.utils import ImageReader
        w, h = ImageReader(chemin).getSize()
        return Image(chemin, width=hauteur * w / h, height=hauteur)
    except Exception:
        return None


def _entete(ctx, largeur, S, hauteur_logo=17 * mm):
    texte = [Paragraph(escape(ctx["etablissement"]), S["etab"])]
    ligne2 = ctx["adresse"] + (f"  -  Tél : {ctx['telephone']}" if ctx.get("telephone") else "")
    texte.append(Paragraph(escape(ligne2), S["adr"]))
    logo = _logo(ctx, hauteur_logo)
    if logo:
        t = Table([[logo, texte, ""]], colWidths=[logo.drawWidth + 4 * mm, largeur - 2 * (logo.drawWidth + 4 * mm),
                                                   logo.drawWidth + 4 * mm])
    else:
        t = Table([[texte]], colWidths=[largeur])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 2.2, OR),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t


def _construire(story, pagesize, ctx, titre_doc, marge=12 * mm, cadre=True):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=marge, rightMargin=marge, topMargin=marge,
                            bottomMargin=marge + 4 * mm, title=titre_doc, author=ctx["etablissement"])

    def deco(canvas, d):
        w, h = pagesize
        canvas.saveState()
        if cadre:
            canvas.setStrokeColor(BLEU)
            canvas.setLineWidth(1.1)
            canvas.rect(marge - 4 * mm, marge - 4 * mm + 2 * mm, w - 2 * (marge - 4 * mm),
                        h - 2 * (marge - 4 * mm) - 2 * mm)
        filigrane = ctx.get("filigrane") or ("PROVISOIRE" if ctx.get("provisoire") else None)
        if filigrane:
            canvas.setFont("Helvetica-Bold", 78 if w < h else 90)
            canvas.setFillColor(ROUGE)
            canvas.setFillAlpha(0.10)
            canvas.translate(w / 2, h / 2)
            canvas.rotate(33)
            canvas.drawCentredString(0, 0, filigrane)
        canvas.restoreState()
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(marge, 7 * mm, f"{ctx['sigle']} SCHOOL MANAGER - édité le {datetime.now():%d/%m/%Y à %H:%M}")
        canvas.drawRightString(w - marge, 7 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue()


def _note(v, a):
    return "ABS" if a else ("-" if v is None else f"{v:g}")


def _f(x):
    return "-" if x is None else f"{x:.2f}"


def _coul_decision(d):
    return {"Admis": VERT, "Ajourné": ROUGE}.get(d, colors.HexColor("#8A6D00"))


# ---------------------------------------------------------------- bulletin individuel
def _story_bulletin(res, e, ctx, S, largeur):
    el = [_entete(ctx, largeur, S), Spacer(1, 4 * mm),
          _p(f"BULLETIN DE NOTES - SEMESTRE {ctx['semestre']} - ANNÉE ACADÉMIQUE {ctx['annee']}", S["titre"]),
          Spacer(1, 4 * mm)]
    info = Table([[_p("Nom et prénom :", S["g"]), _p(f"{e['nom']} {e['prenom']}", S["n"]),
                   _p("Matricule :", S["g"]), _p(e["matricule"], S["n"])],
                  [_p("Filière :", S["g"]), _p(ctx["filiere"], S["n"]), _p("Niveau :", S["g"]),
                   _p(ctx["niveau"], S["n"])]],
                 colWidths=[28 * mm, largeur - 28 * mm - 24 * mm - 45 * mm, 24 * mm, 45 * mm])
    info.setStyle(TableStyle([("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3)]))
    el += [info, Spacer(1, 3 * mm)]
    entetes = ["Matière", "Coef.", "TPE", "CC", "Examen final", "Moyenne /20", "Points", "Appréciation"]
    data = [[_p(h, S["th"]) for h in entetes]]
    from sm_calc import mention
    for m, d in zip(res["matieres"], e["details"]):
        data.append([_p(m["nom"], S["n"]), f"{m['coef']:g}", _note(d["tpe"], d["abs_tpe"]),
                     _note(d["cc"], d["abs_cc"]), _note(d["examen"], d["abs_examen"]),
                     _f(d["moyenne"]), _f(d["points"]), mention(d["moyenne"])])
    data.append([_p("TOTAL", S["g"]), f"{e['total_coef']:g}", "", "", "", "", _f(e["total_points"]), ""])
    cw = [largeur - 120 * mm - 28 * mm, 13 * mm, 14 * mm, 14 * mm, 20 * mm, 22 * mm, 17 * mm, 28 * mm]
    cw[0] = largeur - sum(cw[1:])
    t = Table(data, colWidths=cw, repeatRows=1)
    st = [("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
          ("ALIGN", (1, 1), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
          ("FONTSIZE", (0, 0), (-1, -1), 9), ("BACKGROUND", (0, -1), (-1, -1), OR_CLAIR),
          ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("TOPPADDING", (0, 0), (-1, -1), 4),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    for i in range(1, len(data) - 1):
        if i % 2 == 0:
            st.append(("BACKGROUND", (0, i), (-1, i), ZEBRE))
        st.append(("FONTNAME", (5, i), (5, i), "Helvetica-Bold"))
    t.setStyle(TableStyle(st))
    el += [t, Spacer(1, 5 * mm)]
    rang = f"{e['rang']} / {res['nb_classes']}" if e["rang"] else "-"
    dec = Paragraph(f'<font color="{_coul_decision(e["decision"]).hexval().replace("0x", "#")}"><b>'
                    f'{escape(e["decision"])}</b></font>', S["n"])
    resume = Table([[_p("Moyenne générale :", S["g"]), _p(f"{_f(e['moyenne'])} / 20", S["g"]),
                     _p("Rang :", S["g"]), _p(rang, S["g"])],
                    [_p("Moyenne de la classe :", S["n"]), _p(f"{_f(res['moyenne_classe'])} / 20", S["n"]),
                     _p("Mention :", S["g"]), _p(e["mention"] or "-", S["n"])],
                    [_p("Décision du conseil de classe :", S["g"]), dec, "", ""]],
                   colWidths=[50 * mm, 40 * mm, 25 * mm, largeur - 115 * mm])
    resume.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, BLEU), ("BACKGROUND", (0, 0), (-1, -1), ZEBRE),
                                ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                                ("SPAN", (1, 2), (3, 2))]))
    el += [resume, Spacer(1, 12 * mm)]
    sig = Table([[_p("Cachet de l'établissement", S["c"]), _p(ctx["signataire"], S["c"])]],
                colWidths=[largeur / 2, largeur / 2], rowHeights=[28 * mm])
    sig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEABOVE", (0, 0), (0, 0), 0.6, BLEU),
                             ("LINEABOVE", (1, 0), (1, 0), 0.6, BLEU), ("LEFTPADDING", (0, 0), (-1, -1), 20),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 20)]))
    el.append(sig)
    return el


def pdf_bulletins(res, etudiants, ctx):
    S = _styles()
    largeur = A4[0] - 24 * mm
    story = []
    for i, e in enumerate(etudiants):
        if i:
            story.append(PageBreak())
        story += _story_bulletin(res, e, ctx, S, largeur)
    return _construire(story, A4, ctx, "Bulletins de notes")


# ---------------------------------------------------------------- résultats d'une classe sur UNE page
def pdf_resultats_classe(res, ctx):
    S = _styles()
    page = landscape(A4)
    marge = 8 * mm
    largeur = page[0] - 2 * marge
    ets, mats = res["etudiants"], res["matieres"]
    n = len(ets)
    fs = 9 if n <= 20 else 8 if n <= 28 else 7 if n <= 38 else 6 if n <= 48 else 5
    pad = 2.2 if n <= 28 else 1.4 if n <= 45 else 0.8
    fixes = [10 * mm, 54 * mm, 17 * mm, 23 * mm, 20 * mm]
    wm = max(11 * mm, (largeur - sum(fixes)) / max(len(mats), 1))
    cw = [fixes[0], fixes[1]] + [wm] * len(mats) + fixes[2:]
    th = ParagraphStyle("th2", parent=S["th"], fontSize=fs, leading=fs + 1)
    thc = ParagraphStyle("thc", parent=th, fontSize=max(fs - 2, 4), leading=max(fs - 1, 5), textColor=OR)
    data = [[_p("Rang", th), _p("Nom et prénom", th)] +
            [[_p(m["nom"], th), _p(f"coef {m['coef']:g}", thc)] for m in mats] +
            [_p("Moyenne /20", th), _p("Mention", th), _p("Décision", th)]]
    for e in ets:
        data.append([str(e["rang"]) if e["rang"] else "-", f"{e['nom']} {e['prenom']}"] +
                    [_f(d["moyenne"]) for d in e["details"]] +
                    [_f(e["moyenne"]), e["mention"], e["decision"]])
    data.append(["", "Moyenne de la classe"] + [_f(x) for x in res["moy_matieres"]] +
                [_f(res["moyenne_classe"]), "", ""])
    t = Table(data, colWidths=cw, repeatRows=1)
    st = [("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#999999")),
          ("FONTSIZE", (0, 1), (-1, -1), fs), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
          ("ALIGN", (1, 1), (1, -1), "LEFT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
          ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
          ("BACKGROUND", (0, -1), (-1, -1), BLEU), ("TEXTCOLOR", (0, -1), (-1, -1), colors.white),
          ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
          ("FONTNAME", (len(mats) + 2, 1), (len(mats) + 2, -2), "Helvetica-Bold")]
    for i, e in enumerate(ets, start=1):
        if e["rang"] and e["rang"] <= 3:
            st.append(("BACKGROUND", (0, i), (-1, i), OR_CLAIR))
        elif i % 2 == 0:
            st.append(("BACKGROUND", (0, i), (-1, i), ZEBRE))
        if e["decision"] == "Ajourné":
            st.append(("TEXTCOLOR", (len(mats) + 2, i), (-1, i), ROUGE))
    t.setStyle(TableStyle(st))
    r = {"eff": n, "adm": sum(1 for e in ets if e["decision"] == "Admis"),
         "aj": sum(1 for e in ets if e["decision"] == "Ajourné"),
         "att": sum(1 for e in ets if e["decision"] == "En attente")}
    avec = r["adm"] + r["aj"]
    taux = f"{100 * r['adm'] / avec:.1f} %" if avec else "-"
    pied = Table([[_p(f"Effectif : {r['eff']}", S["n"]), _p(f"Admis : {r['adm']}", S["n"]),
                   _p(f"Ajournés : {r['aj']}", S["n"]), _p(f"En attente : {r['att']}", S["n"]),
                   _p(f"Taux de réussite : {taux}", S["n"]), _p(ctx["signataire"] + " : ____________", S["n"])]],
                 colWidths=[largeur / 6] * 6)
    contenu = [_entete(ctx, largeur, S, 12 * mm), Spacer(1, 2 * mm),
               _p(f"RÉSULTATS - {ctx['filiere'].upper()} - {ctx['niveau'].upper()} - SEMESTRE {ctx['semestre']} - "
                  f"ANNÉE ACADÉMIQUE {ctx['annee']}", S["titre"]), Spacer(1, 2 * mm), t, Spacer(1, 2 * mm), pied]
    h_dispo = page[1] - marge - (marge + 4 * mm) - 14
    story = [KeepInFrame(largeur, h_dispo, contenu, mode="shrink")]
    return _construire(story, page, ctx, "Résultats de la classe", marge=marge, cadre=False)


# ---------------------------------------------------------------- résultats par niveau / filière
def pdf_resultats_multi(blocs, ctx, titre):
    """blocs : liste de (libellé de classe, résultat calculer_classe)."""
    S = _styles()
    page = landscape(A4)
    largeur = page[0] - 24 * mm
    ctx = dict(ctx, provisoire=ctx.get("exiger", True) and any(not r["tout_valide"] for _, r in blocs))
    story = [_entete(ctx, largeur, S), Spacer(1, 3 * mm), _p(titre, S["titre"])]
    for libelle, res in blocs:
        story.append(_p(f"{libelle} - effectif {len(res['etudiants'])} - moyenne de la classe "
                        f"{_f(res['moyenne_classe'])}", S["h2"]))
        data = [[_p(h, S["th"]) for h in ("Rang", "Matricule", "Nom et prénom", "Moyenne /20", "Mention",
                                          "Décision")]]
        for e in res["etudiants"]:
            data.append([str(e["rang"]) if e["rang"] else "-", e["matricule"], f"{e['nom']} {e['prenom']}",
                         _f(e["moyenne"]), e["mention"], e["decision"]])
        if len(data) == 1:
            story.append(_p("Aucun étudiant inscrit.", S["n"]))
            continue
        t = Table(data, colWidths=[16 * mm, 32 * mm, largeur - 150 * mm, 26 * mm, 36 * mm, 40 * mm], repeatRows=1)
        st = [("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#999999")),
              ("FONTSIZE", (0, 1), (-1, -1), 8.5), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
              ("ALIGN", (2, 1), (2, -1), "LEFT"), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
              ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
        for i, e in enumerate(res["etudiants"], start=1):
            if e["rang"] and e["rang"] <= 3:
                st.append(("BACKGROUND", (0, i), (-1, i), OR_CLAIR))
            elif i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), ZEBRE))
        t.setStyle(TableStyle(st))
        story.append(t)
    return _construire(story, page, ctx, titre)


# ---------------------------------------------------------------- liste des étudiants
def pdf_liste_etudiants(lignes, ctx, titre):
    S = _styles()
    page = landscape(A4)
    largeur = page[0] - 24 * mm
    story = [_entete(ctx, largeur, S), Spacer(1, 3 * mm), _p(titre, S["titre"]), Spacer(1, 3 * mm)]
    data = [[_p(h, S["th"]) for h in ("N°", "Matricule", "Nom", "Prénom", "Sexe", "Filière", "Niveau", "Groupe",
                                      "Statut")]]
    for i, r in enumerate(lignes, start=1):
        data.append([str(i), r["matricule"], r["nom"], r["prenom"], r["sexe"] or "", r["filiere"], r["niveau"],
                     r["groupe"] or "", r["statut"]])
    t = Table(data, colWidths=[10 * mm, 28 * mm, 45 * mm, 45 * mm, 13 * mm, largeur - 235 * mm + 30 * mm,
                               32 * mm, 20 * mm, 22 * mm], repeatRows=1)
    st = [("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#999999")),
          ("FONTSIZE", (0, 1), (-1, -1), 8.5), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5), ("ALIGN", (0, 0), (1, -1), "CENTER")]
    for i in range(2, len(data), 2):
        st.append(("BACKGROUND", (0, i), (-1, i), ZEBRE))
    t.setStyle(TableStyle(st))
    story += [t, Spacer(1, 3 * mm), _p(f"Total : {len(lignes)} étudiant(s)", S["g"])]
    return _construire(story, page, ctx, titre)


# ---------------------------------------------------------------- fiche étudiant
def pdf_fiche_etudiant(e, inscriptions, historique, ctx, chemin_photo=None):
    S = _styles()
    largeur = A4[0] - 24 * mm
    story = [_entete(ctx, largeur, S), Spacer(1, 4 * mm), _p("FICHE INDIVIDUELLE DE L'ÉTUDIANT", S["titre"]),
             Spacer(1, 4 * mm)]
    champs = [("Matricule", e["matricule"]), ("Nom", e["nom"]), ("Prénom", e["prenom"]),
              ("Sexe", {"M": "Masculin", "F": "Féminin"}.get(e["sexe"], "")),
              ("Date de naissance", _date_fr(e["date_naissance"])), ("Lieu de naissance", e["lieu_naissance"]),
              ("Téléphone", e["telephone"]), ("E-mail", e["email"]), ("Parent / tuteur", e["tuteur"]),
              ("Date d'inscription", _date_fr(e["date_inscription"])), ("Statut", e["statut"])]
    lignes = [[_p(k + " :", S["g"]), _p(v or "-", S["n"])] for k, v in champs]
    t = Table(lignes, colWidths=[42 * mm, 90 * mm])
    t.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#CCCCCC"))]))
    photo = None
    if chemin_photo:
        try:
            photo = Image(chemin_photo, width=34 * mm, height=42 * mm)
        except Exception:
            photo = None
    corps = Table([[t, photo or ""]], colWidths=[largeur - 40 * mm, 40 * mm])
    corps.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [corps, _p("Inscriptions", S["h2"])]
    data = [[_p(h, S["th"]) for h in ("Année", "Filière", "Niveau", "Groupe")]]
    for i in inscriptions:
        data.append([i["annee"], i["filiere"], i["niveau"], i["groupe"] or "-"])
    t2 = Table(data, colWidths=[28 * mm, largeur - 28 * mm - 45 * mm - 25 * mm, 45 * mm, 25 * mm], repeatRows=1)
    t2.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                            ("FONTSIZE", (0, 1), (-1, -1), 9)]))
    story += [t2, _p("Historique académique", S["h2"])]
    if historique:
        data = [[_p(h, S["th"]) for h in ("Année", "Semestre", "Filière / niveau", "Moyenne", "Rang", "Décision")]]
        for h in historique:
            data.append([h["annee"], f"S{h['semestre']}", f"{h['filiere']} / {h['niveau']}", _f(h["moyenne"]),
                         f"{h['rang']} / {h['sur']}" if h["rang"] else "-", h["decision"]])
        t3 = Table(data, colWidths=[24 * mm, 22 * mm, largeur - 24 * mm - 22 * mm - 76 * mm, 24 * mm, 22 * mm,
                                    30 * mm], repeatRows=1)
        t3.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                                ("FONTSIZE", (0, 1), (-1, -1), 9)]))
        story.append(t3)
    else:
        story.append(_p("Aucun résultat enregistré.", S["n"]))
    return _construire(story, A4, ctx, "Fiche étudiant")


def _date_fr(d):
    if d and len(d) == 10 and d[4] == "-":
        return f"{d[8:]}/{d[5:7]}/{d[:4]}"
    return d or ""


# ---------------------------------------------------------------- relevé de notes
def pdf_releve(etudiant, annee, semestres, ctx):
    """semestres : liste de (numéro, résultat classe, ligne étudiante, filière, niveau)."""
    S = _styles()
    largeur = A4[0] - 24 * mm
    ctx = dict(ctx, provisoire=ctx.get("exiger", True) and any(not r["tout_valide"] for _, r, _, _, _ in semestres))
    story = [_entete(ctx, largeur, S), Spacer(1, 4 * mm),
             _p(f"RELEVÉ DE NOTES - ANNÉE ACADÉMIQUE {annee}", S["titre"]), Spacer(1, 3 * mm),
             _p(f"{etudiant['nom']} {etudiant['prenom']}  -  Matricule {etudiant['matricule']}", S["g"])]
    from sm_calc import mention
    for num, res, e, filiere, niveau in semestres:
        story.append(_p(f"Semestre {num} - {filiere} / {niveau}", S["h2"]))
        data = [[_p(h, S["th"]) for h in ("Matière", "Coef.", "TPE", "CC", "Examen final", "Moyenne /20",
                                          "Appréciation")]]
        for m, d in zip(res["matieres"], e["details"]):
            data.append([_p(m["nom"], S["n"]), f"{m['coef']:g}", _note(d["tpe"], d["abs_tpe"]),
                         _note(d["cc"], d["abs_cc"]), _note(d["examen"], d["abs_examen"]),
                         _f(d["moyenne"]), mention(d["moyenne"])])
        rang = f"{e['rang']} / {res['nb_classes']}" if e["rang"] else "-"
        data.append([_p("Moyenne générale / Rang / Décision", S["g"]), "", "", "", "", _f(e["moyenne"]),
                     f"{rang} - {e['decision']}"])
        t = Table(data, colWidths=[largeur - 118 * mm, 14 * mm, 14 * mm, 14 * mm, 22 * mm, 24 * mm, 30 * mm],
                  repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                               ("ALIGN", (1, 1), (-1, -1), "CENTER"), ("FONTSIZE", (0, 1), (-1, -1), 8.5),
                               ("BACKGROUND", (0, -1), (-1, -1), OR_CLAIR), ("SPAN", (0, -1), (4, -1)),
                               ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")]))
        story.append(t)
    if not semestres:
        story.append(_p("Aucune note enregistrée pour cette année.", S["n"]))
    story.append(Spacer(1, 14 * mm))
    sig = Table([[_p("Cachet de l'établissement", S["c"]), _p(ctx["signataire"], S["c"])]],
                colWidths=[largeur / 2] * 2, rowHeights=[24 * mm])
    sig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEABOVE", (0, 0), (-1, 0), 0.6, BLEU),
                             ("LEFTPADDING", (0, 0), (-1, -1), 20), ("RIGHTPADDING", (0, 0), (-1, -1), 20)]))
    story.append(sig)
    return _construire(story, A4, ctx, "Relevé de notes")


# ================================================================ scolarité : reçus, état des paiements
def _fcfa(n):
    return f"{int(n or 0):,}".replace(",", " ") + " FCFA"


def pdf_recu(r, ctx):
    from sm_scolarite import montant_en_lettres
    S = _styles()
    page = A5
    largeur = page[0] - 20 * mm
    ctx = dict(ctx, filigrane="ANNULÉ" if r["annule"] else None)
    story = [_entete(ctx, largeur, S, 14 * mm), Spacer(1, 3 * mm),
             _p(f"REÇU DE PAIEMENT N° {r['numero']}", S["titre"]), Spacer(1, 3 * mm)]
    d = r["date"]
    lignes = [("Date", f"{d[8:]}/{d[5:7]}/{d[:4]}"), ("Reçu de", f"{r['nom']} {r['prenom']}"),
              ("Matricule", r["matricule"]), ("Classe", f"{r['filiere']} - {r['niveau']}"),
              ("Année académique", r["annee"]), ("Objet", "Scolarité" + (f" ({r['motif']})" if r["motif"] else "")),
              ("Mode de paiement", r["mode"] + (f" - réf. {r['reference']}" if r["reference"] else ""))]
    t = Table([[_p(k + " :", S["g"]), _p(v, S["n"])] for k, v in lignes], colWidths=[38 * mm, largeur - 38 * mm])
    t.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#CCCCCC"))]))
    montant = Table([[_p("MONTANT REÇU", S["g"]), _p(_fcfa(r["montant"]), ParagraphStyle("m", parent=S["g"], fontSize=14, textColor=BLEU))],
                     [_p("Arrêté la présente somme à :", S["n"]), _p(montant_en_lettres(r["montant"]) + " francs CFA", S["n"])]],
                    colWidths=[48 * mm, largeur - 48 * mm])
    montant.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.9, OR), ("BACKGROUND", (0, 0), (-1, -1), OR_CLAIR),
                                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    bilan = Table([[_p("Scolarité totale", S["n"]), _p(_fcfa(r["du"]), S["g"])],
                   [_p("Total versé (y compris ce reçu)", S["n"]), _p(_fcfa(r["cumul"]), S["g"])],
                   [_p("Reste à payer", S["n"]), _p(_fcfa(r["reste"]), S["g"])],
                   [_p("Situation", S["n"]), _p(r["statut"], S["g"])]], colWidths=[largeur - 45 * mm, 45 * mm])
    bilan.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.35, colors.grey), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                               ("BACKGROUND", (0, 0), (0, -1), ZEBRE)]))
    sig = Table([[_p("Le caissier : " + (r["caissier"] or ""), S["c"]), _p("Cachet et signature", S["c"])]],
                colWidths=[largeur / 2] * 2, rowHeights=[22 * mm])
    sig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEABOVE", (0, 0), (-1, 0), 0.6, BLEU),
                             ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10)]))
    story += [t, Spacer(1, 4 * mm), montant, Spacer(1, 4 * mm), bilan, Spacer(1, 8 * mm), sig]
    if r["annule"]:
        story += [Spacer(1, 3 * mm), _p(f"Paiement annulé. Motif : {r['motif_annulation']}", S["n"])]
    return _construire(story, page, ctx, "Reçu de paiement", marge=10 * mm)


def pdf_etat_paiements(lignes, tot, ctx, titre):
    S = _styles()
    page = landscape(A4)
    largeur = page[0] - 24 * mm
    story = [_entete(ctx, largeur, S), Spacer(1, 3 * mm), _p(titre, S["titre"]), Spacer(1, 3 * mm)]
    data = [[_p(h, S["th"]) for h in ("N°", "Matricule", "Nom et prénom", "Classe", "Scolarité (FCFA)", "Payé (FCFA)",
                                      "Reste (FCFA)", "Statut")]]
    for i, r in enumerate(lignes, start=1):
        data.append([str(i), r["matricule"], f"{r['nom']} {r['prenom']}", f"{r['filiere']} - {r['niveau']}",
                     f"{r['du']:,}".replace(",", " ") if r["du"] else "-", f"{r['paye']:,}".replace(",", " "),
                     f"{r['reste']:,}".replace(",", " ") if r["reste"] is not None else "-", r["statut"]])
    data.append(["", "", "TOTAUX", "", f"{tot['attendu']:,}".replace(",", " "), f"{tot['encaisse']:,}".replace(",", " "),
                 f"{tot['reste']:,}".replace(",", " "), f"{tot['taux'] if tot['taux'] is not None else '-'} %"])
    t = Table(data, colWidths=[10 * mm, 26 * mm, 58 * mm, largeur - 10 * mm - 26 * mm - 58 * mm - 150 * mm, 32 * mm,
                               32 * mm, 32 * mm, 54 * mm - 6 * mm], repeatRows=1)
    st = [("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#999999")),
          ("FONTSIZE", (0, 1), (-1, -1), 8.5), ("ALIGN", (4, 1), (6, -1), "RIGHT"), ("ALIGN", (7, 1), (7, -1), "CENTER"),
          ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
          ("BACKGROUND", (0, -1), (-1, -1), OR_CLAIR), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")]
    for i, r in enumerate(lignes, start=1):
        st.append(("TEXTCOLOR", (7, i), (7, i), {"Soldé": VERT, "Non payé": ROUGE}.get(r["statut"], colors.HexColor("#8A6D00"))))
        if i % 2 == 0:
            st.append(("BACKGROUND", (0, i), (-1, i), ZEBRE))
    t.setStyle(TableStyle(st))
    story += [t, Spacer(1, 3 * mm),
              _p(f"Soldés : {tot['Soldé']}  -  En cours : {tot['En cours']}  -  Non payés : {tot['Non payé']}  -  "
                 f"Non définis : {tot['Non défini']}", S["g"])]
    return _construire(story, page, ctx, titre)


# ================================================================ cartes d'étudiant (85,6 x 54 mm)
CW, CH = 85.6 * mm, 54 * mm


def _fit(c, texte, police, taille, largeur, mini=5):
    while taille > mini and c.stringWidth(texte, police, taille) > largeur:
        taille -= 0.25
    return taille


def _image(c, chemin, x, y, w, h):
    try:
        c.drawImage(ImageReader(chemin), x, y, w, h, preserveAspectRatio=True, anchor="c", mask="auto")
        return True
    except Exception:
        return False


def _bandeau(c, ctx, hauteur):
    c.setFillColor(BLEU)
    c.rect(0, CH - hauteur, CW, hauteur, stroke=0, fill=1)
    c.setFillColor(OR)
    c.rect(0, CH - hauteur - 1 * mm, CW, 1 * mm, stroke=0, fill=1)


def _cadre(c):
    c.setFillColor(colors.white)
    c.setStrokeColor(BLEU)
    c.setLineWidth(0.8)
    c.roundRect(0, 0, CW, CH, 3 * mm, stroke=1, fill=1)
    p = c.beginPath()
    p.roundRect(0, 0, CW, CH, 3 * mm)
    c.clipPath(p, stroke=0, fill=0)


def _carte_recto(c, x, y, d, ctx):
    c.saveState()
    c.translate(x, y)
    _cadre(c)
    _bandeau(c, ctx, 12 * mm)
    c.setFillColor(colors.white)
    c.circle(8 * mm, CH - 6 * mm, 4.9 * mm, stroke=0, fill=1)
    if not (ctx.get("logo") and _image(c, ctx["logo"], 3.4 * mm, CH - 10.6 * mm, 9.2 * mm, 9.2 * mm)):
        c.setFillColor(OR)
        c.circle(8 * mm, CH - 6 * mm, 4.3 * mm, stroke=0, fill=1)
        c.setFillColor(BLEU)
        c.setFont("Helvetica-Bold", 7)
        c.drawCentredString(8 * mm, CH - 7.2 * mm, "SM")
    tx = 14.5 * mm
    nom = ctx["etablissement"]
    c.setFillColor(colors.white)
    taille = _fit(c, nom, "Helvetica-Bold", 7.2, CW - tx - 3 * mm)
    c.setFont("Helvetica-Bold", taille)
    c.drawString(tx, CH - 6 * mm, nom)
    c.setFillColor(OR)
    c.setFont("Helvetica-Bold", 6.3)
    c.drawString(tx, CH - 10 * mm, "CARTE D'ÉTUDIANT")
    px, py, pw, ph = 3 * mm, 8 * mm, 24 * mm, 30 * mm
    c.setStrokeColor(OR)
    c.setLineWidth(0.9)
    c.setFillColor(ZEBRE)
    c.rect(px, py, pw, ph, fill=1, stroke=1)
    if not (d.get("photo_path") and _image(c, d["photo_path"], px + 0.4 * mm, py + 0.4 * mm, pw - 0.8 * mm, ph - 0.8 * mm)):
        c.setFillColor(colors.HexColor("#8A93A8"))
        c.setFont("Helvetica", 6)
        c.drawCentredString(px + pw / 2, py + ph / 2, "PHOTO")
    ix = 30 * mm
    iw = CW - ix - 3 * mm
    yy = CH - 18.4 * mm
    c.setFillColor(BLEU)
    t = d["nom"].upper()
    c.setFont("Helvetica-Bold", _fit(c, t, "Helvetica-Bold", 8.4, iw))
    c.drawString(ix, yy, t)
    yy -= 4.5 * mm
    c.setFillColor(colors.black)
    t = d["prenom"]
    c.setFont("Helvetica", _fit(c, t, "Helvetica", 7.8, iw))
    c.drawString(ix, yy, t)
    yy -= 4.6 * mm
    dn = d["date_naissance"]
    dn = f"{dn[8:]}/{dn[5:7]}/{dn[:4]}" if dn and len(dn) == 10 and dn[4] == "-" else (dn or "-")
    naissance = f"Né(e) le {dn} à {d['lieu_naissance'] or '-'}"
    c.setFont("Helvetica", 6.5)
    for ligne in simpleSplit(naissance, "Helvetica", 6.5, iw)[:2]:
        c.drawString(ix, yy, ligne)
        yy -= 3.3 * mm
    yy -= 0.8 * mm
    c.setFillColor(BLEU)
    t = f"Matricule : {d['matricule']}"
    c.setFont("Helvetica-Bold", _fit(c, t, "Helvetica-Bold", 7.4, iw))
    c.drawString(ix, yy, t)
    yy -= 4.1 * mm
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 6.2)
    c.drawString(ix, yy, "Filière :")
    yy -= 3.2 * mm
    c.setFont("Helvetica-Bold", 6.9)
    for ligne in simpleSplit(d["filiere"], "Helvetica-Bold", 6.9, iw)[:2]:
        c.drawString(ix, yy, ligne)
        yy -= 3.1 * mm
    c.setFillColor(BLEU)
    c.rect(0, 0, CW, 5.2 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 5.8)
    c.drawString(3 * mm, 1.8 * mm, f"Année académique {d['annee']}")
    c.drawRightString(CW - 3 * mm, 1.8 * mm, d["niveau"])
    c.restoreState()


def _qr(c, valeur, x, y, taille):
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode import qr
    from reportlab.graphics.shapes import Drawing
    w = qr.QrCodeWidget(valeur)
    b = w.getBounds()
    dr = Drawing(taille, taille, transform=[taille / (b[2] - b[0]), 0, 0, taille / (b[3] - b[1]), 0, 0])
    dr.add(w)
    renderPDF.draw(dr, c, x, y)


def _carte_verso(c, x, y, d, ctx):
    c.saveState()
    c.translate(x, y)
    _cadre(c)
    _bandeau(c, ctx, 7 * mm)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 7)
    c.drawCentredString(CW / 2, CH - 4.6 * mm, ctx["sigle"] + " - " + ctx["adresse"])
    c.setFillColor(colors.black)
    texte = ("Cette carte est strictement personnelle. Elle doit être présentée à toute demande de "
             "l'administration. En cas de perte ou de vol, prévenir immédiatement le secrétariat.")
    c.setFont("Helvetica", 6)
    yy = CH - 12.5 * mm
    for ligne in simpleSplit(texte, "Helvetica", 6, CW - 28 * mm):
        c.drawString(3 * mm, yy, ligne)
        yy -= 2.9 * mm
    if ctx.get("telephone"):
        c.setFont("Helvetica-Bold", 6.2)
        c.drawString(3 * mm, yy - 0.8 * mm, f"Tél : {ctx['telephone']}")
    _qr(c, f"SHAKSMAX|{d['matricule']}|{d['annee']}", CW - 21.5 * mm, CH - 29 * mm, 19 * mm)
    c.setFont("Helvetica", 5.2)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawCentredString(CW - 12 * mm, CH - 31.5 * mm, d["matricule"])
    c.setStrokeColor(BLEU)
    c.setLineWidth(0.5)
    c.line(3 * mm, 9 * mm, 34 * mm, 9 * mm)
    c.line(44 * mm, 9 * mm, 78 * mm, 9 * mm)
    c.setFont("Helvetica", 5.6)
    c.setFillColor(BLEU)
    c.drawCentredString(18.5 * mm, 6.2 * mm, "Signature du titulaire")
    c.drawCentredString(61 * mm, 6.2 * mm, ctx["signataire"])
    c.restoreState()


def pdf_cartes(cartes, ctx, a4=True):
    """cartes : liste de dicts (nom, prenom, date_naissance, lieu_naissance, matricule, filiere, niveau, annee,
    photo_path). a4=False : une carte par page à la taille réelle (recto puis verso)."""
    buf = io.BytesIO()
    if not a4:
        c = pdfcanvas.Canvas(buf, pagesize=(CW, CH))
        c.setTitle("Carte d'étudiant")
        for d in cartes:
            _carte_recto(c, 0, 0, d, ctx)
            c.showPage()
            _carte_verso(c, 0, 0, d, ctx)
            c.showPage()
    else:
        pw, ph = A4
        c = pdfcanvas.Canvas(buf, pagesize=A4)
        c.setTitle("Cartes d'étudiants")
        gx, gy = 8 * mm, 8 * mm
        ox = (pw - 2 * CW - gx) / 2
        oy = (ph - 4 * CH - 3 * gy) / 2
        for debut in range(0, len(cartes), 8):
            groupe = cartes[debut:debut + 8]
            for face in ("recto", "verso"):
                for k, d in enumerate(groupe):
                    row, col = divmod(k, 2)
                    cc = col if face == "recto" else 1 - col      # verso en miroir : impression recto-verso alignée
                    x = ox + cc * (CW + gx)
                    y = ph - oy - (row + 1) * CH - row * gy
                    (_carte_recto if face == "recto" else _carte_verso)(c, x, y, d, ctx)
                c.setFont("Helvetica", 6)
                c.setFillColor(colors.HexColor("#999999"))
                c.drawString(ox, 8 * mm, f"{'Face avant' if face == 'recto' else 'Face arrière'} - page {debut // 8 + 1}"
                                         " - imprimer en recto-verso (retournement sur le bord long)")
                c.showPage()
    c.save()
    return buf.getvalue()
