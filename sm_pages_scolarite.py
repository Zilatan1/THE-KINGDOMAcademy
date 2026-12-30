# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - inscriptions, scolarité, reçus et cartes d'étudiant (pages)."""
from datetime import date
from urllib.parse import urlencode

import sm_db
import sm_export
import sm_pdf
import sm_scolarite as sc
from sm_pages import ADMIN, ctx_doc, date_fr, date_iso, listes, annee_choisie, pagination, img, pdf
from sm_ui import h, champ, table, badge, csrf, bouton_post
from sm_web import route, page, redirect, erreur

COULEUR_STATUT = {"Soldé": "ok", "En cours": "warn", "Non payé": "bad", "Non défini": "gray"}


def badge_statut(s):
    return badge(s, COULEUR_STATUT.get(s, "gray"))


def f(n):
    return f"{sc.fmt(n)} {sc.DEVISE}"


def lire_filtres(req):
    return (req.entier(req.query, "filiere"), req.entier(req.query, "niveau"),
            req.q("statut") if req.q("statut") in sc.STATUTS else None, req.q("q").strip() or None)


# ================================================================ liste des inscriptions et de la scolarité
@route("GET", "/inscriptions", ADMIN)
def inscriptions(req):
    fid, nid, statut, q = lire_filtres(req)
    try:
        pg = max(1, int(req.q("page", "1")))
    except ValueError:
        pg = 1
    with sm_db.db() as c:
        a = annee_choisie(c, req)
        L = listes(c)
        rows = sc.liste_situations(c, a["id"], fid, nid, statut, q)
    t = sc.totaux(rows)
    qs = urlencode({k: v for k, v in {"annee": a["id"], "filiere": fid or "", "niveau": nid or "", "statut": statut or "",
                                      "q": q or ""}.items() if v != ""})
    cartes = "".join(f'<div class="stat"><b>{v}</b><span>{l}</span></div>' for l, v in (
        ("Scolarité attendue", f(t["attendu"])), ("Encaissé", f(t["encaisse"])), ("Reste à recouvrer", f(t["reste"])),
        ("Taux de recouvrement", f'{t["taux"]} %' if t["taux"] is not None else "-")))
    compte = (f'{badge("Soldés : %d" % t["Soldé"], "ok")} {badge("En cours : %d" % t["En cours"], "warn")} '
              f'{badge("Non payés : %d" % t["Non payé"], "bad")} {badge("Non définis : %d" % t["Non défini"], "gray")}')
    filtres = (f'<form method="get" class="barre">{champ("annee", "Année", a["id"], options=[(x["id"], x["libelle"]) for x in L["annees"]])}'
               f'{champ("filiere", "Filière", fid, options=[("", "Toutes")] + [(x["id"], x["nom"]) for x in L["filieres"]])}'
               f'{champ("niveau", "Niveau", nid, options=[("", "Tous")] + [(x["id"], x["nom"]) for x in L["niveaux"]])}'
               f'{champ("statut", "Situation", statut or "", options=[("", "Toutes")] + [(s, s) for s in sc.STATUTS])}'
               f'<div class="champ"><label>Recherche</label><input name="q" value="{h(q or "")}" placeholder="Nom, matricule"></div>'
               f'<button class="btn btn-bleu">Filtrer</button></form>')
    page_rows = rows[(pg - 1) * 50: pg * 50]
    lignes = []
    for r in page_rows:
        lignes.append([h(r["matricule"]), f'<a href="/inscriptions/{r["ins_id"]}">{h(r["nom"])} {h(r["prenom"])}</a>',
                       h(f'{r["filiere"]} - {r["niveau"]}'), sc.fmt(r["du"]) if r["du"] else "-", sc.fmt(r["paye"]),
                       sc.fmt(r["reste"]) if r["reste"] is not None else "-", badge_statut(r["statut"]),
                       f'<a class="btn btn-sm" href="/inscriptions/{r["ins_id"]}">Paiements</a>'
                       f'<a class="btn btn-sm btn-bleu" href="/cartes/{r["ins_id"]}.pdf">Carte</a>'])
    actions = (f'<div class="barre"><a class="btn" href="/etudiants/nouveau">+ Nouvelle inscription</a>'
               f'<a class="btn btn-bleu" href="/tarifs?annee={a["id"]}">Tarifs de scolarité</a>'
               f'<a class="btn btn-bleu" href="/inscriptions/etat.pdf?{qs}">État des paiements (PDF)</a>'
               f'<a class="btn btn-bleu" href="/inscriptions/export.xlsx?{qs}">Exporter Excel</a>'
               f'<a class="btn btn-bleu" href="/cartes/classe.pdf?{qs}">Cartes de la sélection (PDF)</a></div>')
    corps = (f'<div class="stats">{cartes}</div>{actions}<div class="card">{filtres}<p>{len(rows)} inscrit(s) - {compte}</p>'
             + table(["Matricule", "Étudiant", "Classe", f"Scolarité ({sc.DEVISE})", "Payé", "Reste", "Situation", ""],
                     lignes, ["", "", "", "c", "c", "c", "c", ""], "Aucune inscription pour ces critères.")
             + pagination(req, len(rows), pg, 50) + '</div>')
    return page(req, "Inscriptions et scolarité", corps, "/inscriptions")


@route("GET", "/inscriptions/export.xlsx", ADMIN)
def inscriptions_export(req):
    fid, nid, statut, q = lire_filtres(req)
    with sm_db.db() as c:
        a = annee_choisie(c, req)
        rows = sc.liste_situations(c, a["id"], fid, nid, statut, q)
    data = [["Matricule", "Nom", "Prénom", "Filière", "Niveau", f"Scolarité ({sc.DEVISE})", "Payé", "Reste", "Situation"]]
    for r in rows:
        data.append([r["matricule"], r["nom"], r["prenom"], r["filiere"], r["niveau"], r["du"] or "", r["paye"],
                     r["reste"] if r["reste"] is not None else "", r["statut"]])
    from sm_web import fichier
    return fichier(sm_export.ecrire_xlsx("Scolarité", data, [14, 20, 20, 30, 16, 16, 14, 14, 12]),
                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"scolarite_{a['libelle']}.xlsx")


@route("GET", "/inscriptions/etat.pdf", ADMIN)
def inscriptions_etat(req):
    fid, nid, statut, q = lire_filtres(req)
    with sm_db.db() as c:
        a = annee_choisie(c, req)
        rows = sc.liste_situations(c, a["id"], fid, nid, statut, q)
        ctx = ctx_doc(c, a["libelle"])
        sm_db.historiser(c, req.user, "Édition de l'état des paiements", "scolarite", f"{len(rows)} ligne(s)")
    titre = f"ÉTAT DES PAIEMENTS DE LA SCOLARITÉ - ANNÉE {a['libelle']}" + (f" - {statut.upper()}" if statut else "")
    return pdf(req, "etat_paiements.pdf", lambda: sm_pdf.pdf_etat_paiements(rows, sc.totaux(rows), ctx, titre))


# ================================================================ fiche d'inscription : paiements d'un étudiant
@route("GET", r"/inscriptions/(\d+)", ADMIN)
def inscription_fiche(req, ins_id):
    ins_id = int(ins_id)
    with sm_db.db() as c:
        s = sc.situation(c, ins_id)
        if not s:
            return erreur(req, 404, "Inscription introuvable.")
        paiements = sc.paiements_de(c, ins_id)
        tarif = c.execute("""SELECT t.montant FROM tarifs t JOIN inscriptions i ON i.annee_id=t.annee_id AND
                             i.filiere_id=t.filiere_id AND i.niveau_id=t.niveau_id WHERE i.id=?""", (ins_id,)).fetchone()
    cartes = "".join(f'<div class="stat"><b>{v}</b><span>{l}</span></div>' for l, v in (
        ("Scolarité", f(s["du"]) if s["du"] else "Non définie"), ("Déjà payé", f(s["paye"])),
        ("Reste à payer", f(s["reste"]) if s["reste"] is not None else "-")))
    entete = (f'<div class="card"><div class="cols2"><div><h2>{h(s["nom"])} {h(s["prenom"])}</h2><dl class="kv">'
              f'<dt>Matricule</dt><dd>{h(s["matricule"])}</dd><dt>Classe</dt><dd>{h(s["filiere"])} - {h(s["niveau"])}</dd>'
              f'<dt>Année</dt><dd>{h(s["annee"])}</dd><dt>Situation</dt><dd>{badge_statut(s["statut"])}</dd></dl>'
              f'<a class="btn btn-sm btn-bleu" href="/cartes/{ins_id}.pdf">Carte d\'étudiant (PDF)</a>'
              f'<a class="btn btn-sm btn-gris" href="/etudiants/{s["etu_id"]}">Fiche étudiant</a></div>'
              f'<div>{img(s["photo"], "photo-gd")}</div></div></div><div class="stats">{cartes}</div>')
    if s["statut"] == "Soldé":
        formulaire = '<div class="card"><h2>Enregistrer un paiement</h2><p>' + badge("Scolarité soldée", "ok") + ' Aucun paiement supplémentaire à enregistrer.</p></div>'
    elif not s["du"]:
        formulaire = ('<div class="alerte">Le montant de la scolarité n\'est pas encore défini pour cet étudiant. '
                      'Définissez-le ci-dessous, ou enregistrez le tarif de la classe dans <a href="/tarifs">Tarifs de scolarité</a>.</div>')
    else:
        formulaire = (f'<div class="card"><h2>Enregistrer un paiement</h2><form method="post" action="/inscriptions/{ins_id}/paiement">{csrf(req)}'
                      f'<div class="form-grid">{champ("montant", f"Montant versé ({sc.DEVISE})", requis=True, aide=f"Reste à payer : {f(s["reste"])}", extra="inputmode=numeric autocomplete=off")}'
                      f'{champ("date", "Date du paiement", date.today().isoformat(), type="date", requis=True)}'
                      f'{champ("mode", "Mode de paiement", options=[(m, m) for m in sc.MODES], requis=True)}'
                      f'{champ("reference", "Référence (n° de transaction, de bordereau...)")}'
                      f'{champ("motif", "Tranche / observation", aide="Exemple : Tranche 1, Inscription")}</div><br>'
                      f'<button class="btn btn-vert">Enregistrer le paiement et éditer le reçu</button></form></div>')
    lignes = []
    for p in paiements:
        if p["annule"]:
            act = badge("Annulé", "bad") + f' <small>{h(p["motif_annulation"] or "")}</small>'
        else:
            act = (f'<form method="post" action="/paiements/{p["id"]}/annuler" class="barre" data-confirm="Annuler ce paiement ?" style="margin:0">{csrf(req)}'
                   f'<input name="motif" placeholder="Motif" required style="padding:5px;border:1px solid #b9c2d8;border-radius:6px">'
                   f'<button class="btn btn-sm btn-rouge">Annuler</button></form>')
        lignes.append([h(date_fr(p["date"])), h(p["numero"] or ""), sc.fmt(p["montant"]), h(p["mode"]), h(p["reference"] or ""),
                       h(p["motif"] or ""), h(p["saisi_par_nom"] or ""),
                       f'<a class="btn btn-sm" href="/paiements/{p["id"]}/recu.pdf">Reçu PDF</a>', act])
    histo = table(["Date", "Reçu n°", f"Montant ({sc.DEVISE})", "Mode", "Référence", "Observation", "Enregistré par", "Reçu", "Annulation"],
                  lignes, ["", "", "c", "", "", "", "", "", ""], "Aucun paiement enregistré.")
    montant_du = (f'<div class="card"><h2>Montant de la scolarité de cet étudiant</h2>'
                  + (f'<p>Tarif de la classe : <b>{f(tarif["montant"])}</b></p>' if tarif else '<p>Aucun tarif défini pour cette classe.</p>')
                  + f'<form method="post" action="/inscriptions/{ins_id}/montant" class="barre">{csrf(req)}'
                  f'{champ("montant", f"Nouveau montant dû ({sc.DEVISE})", s["du"] or "", requis=True, extra="inputmode=numeric")}'
                  f'{champ("motif", "Motif du changement", requis=True, aide="Bourse, remise, correction...")}'
                  f'<button class="btn btn-bleu">Modifier le montant dû</button></form></div>')
    corps = entete + formulaire + f'<div class="card"><h2>Historique des paiements</h2>{histo}</div>' + montant_du
    return page(req, "Scolarité de l'étudiant", corps, "/inscriptions")


@route("POST", r"/inscriptions/(\d+)/paiement", ADMIN)
def paiement_creer(req, ins_id):
    ins_id = int(ins_id)
    try:
        with sm_db.db() as c:
            montant = sc.lire_montant(req.f("montant"), "Le montant versé")
            pid = sc.enregistrer_paiement(c, req.user, ins_id, montant, date_iso(req.f("date")), req.f("mode"),
                                          req.f("reference"), req.f("motif"))
        return redirect(f"/inscriptions/{ins_id}", flash=("ok", "Paiement enregistré. Le reçu est disponible dans l'historique ci-dessous."))
    except ValueError as e:
        return redirect(f"/inscriptions/{ins_id}", flash=("err", str(e)))


@route("POST", r"/inscriptions/(\d+)/montant", ADMIN)
def montant_modifier(req, ins_id):
    ins_id = int(ins_id)
    try:
        with sm_db.db() as c:
            sc.definir_montant_du(c, req.user, ins_id, sc.lire_montant(req.f("montant"), "Le montant dû"), req.f("motif"))
        return redirect(f"/inscriptions/{ins_id}", flash=("ok", "Montant de la scolarité mis à jour."))
    except ValueError as e:
        return redirect(f"/inscriptions/{ins_id}", flash=("err", str(e)))


@route("POST", r"/paiements/(\d+)/annuler", ADMIN)
def paiement_annuler(req, pid):
    try:
        with sm_db.db() as c:
            ins_id = sc.annuler_paiement(c, req.user, int(pid), req.f("motif"))
        return redirect(f"/inscriptions/{ins_id}", flash=("ok", "Paiement annulé (conservé dans l'historique)."))
    except ValueError as e:
        with sm_db.db() as c:
            p = c.execute("SELECT inscription_id FROM paiements WHERE id=?", (int(pid),)).fetchone()
        return redirect(f"/inscriptions/{p['inscription_id']}" if p else "/inscriptions", flash=("err", str(e)))


@route("GET", r"/paiements/(\d+)/recu.pdf", ADMIN)
def recu_pdf(req, pid):
    with sm_db.db() as c:
        r = sc.donnees_recu(c, int(pid))
        if not r:
            return erreur(req, 404, "Reçu introuvable.")
        ctx = ctx_doc(c, r["annee"])
        sm_db.historiser(c, req.user, "Édition d'un reçu de paiement", f"paiement:{pid}", r["numero"] or "")
    return pdf(req, f"recu_{r['numero']}.pdf", lambda: sm_pdf.pdf_recu(r, ctx))


# ================================================================ tarifs
@route("GET", "/tarifs", ADMIN)
def tarifs(req):
    with sm_db.db() as c:
        a = annee_choisie(c, req)
        L = listes(c)
        t = {(r["filiere_id"], r["niveau_id"]): r["montant"] for r in c.execute("SELECT * FROM tarifs WHERE annee_id=?", (a["id"],))}
        nb = {(r["filiere_id"], r["niveau_id"]): r["n"] for r in c.execute(
            "SELECT filiere_id, niveau_id, COUNT(*) AS n FROM inscriptions WHERE annee_id=? GROUP BY filiere_id, niveau_id", (a["id"],))}
    lignes = []
    for fl in L["filieres"]:
        if not fl["actif"]:
            continue
        for nv in L["niveaux"]:
            k = (fl["id"], nv["id"])
            lignes.append([h(fl["nom"]), h(nv["nom"]), nb.get(k, 0),
                           f'<input name="t_{fl["id"]}_{nv["id"]}" value="{t.get(k, "")}" inputmode="numeric" autocomplete="off" '
                           f'style="width:140px;padding:6px;border:1px solid #b9c2d8;border-radius:6px;font-size:16px;text-align:right">'])
    sel = (f'<form method="get" class="barre">{champ("annee", "Année académique", a["id"], options=[(x["id"], x["libelle"]) for x in L["annees"]])}'
           f'<button class="btn btn-bleu">Afficher</button></form>')
    corps = (f'<div class="card"><h2>Tarifs de scolarité par classe</h2>{sel}<p>Montant total de la scolarité pour l\'année, en {sc.DEVISE}. '
             f'Un tarif enregistré s\'applique automatiquement aux inscriptions de la classe qui n\'ont pas encore de montant. '
             f'Les montants déjà fixés pour un étudiant (bourse, remise) ne changent pas.</p>'
             f'<form method="post" action="/tarifs?annee={a["id"]}">{csrf(req)}'
             + table(["Filière", "Niveau", "Inscrits", f"Scolarité ({sc.DEVISE})"], lignes, ["", "", "c", "c"])
             + '<br><button class="btn">Enregistrer les tarifs</button></form></div>')
    return page(req, "Tarifs de scolarité", corps, "/tarifs")


@route("POST", "/tarifs", ADMIN)
def tarifs_enregistrer(req):
    valeurs = {}
    for k, v in req.form.items():
        if k.startswith("t_"):
            try:
                _, fid, nid = k.split("_")
                valeurs[(int(fid), int(nid))] = v
            except ValueError:
                continue
    try:
        with sm_db.db() as c:
            a = annee_choisie(c, req)
            nb_t, nb_i = sc.sauver_tarifs(c, req.user, a["id"], valeurs)
        return redirect(f"/tarifs?annee={a['id']}", flash=("ok", f"{nb_t} tarif(s) enregistré(s). {nb_i} inscription(s) mise(s) à jour."))
    except ValueError as e:
        return redirect(f"/tarifs?annee={req.q('annee')}", flash=("err", str(e)))


# ================================================================ cartes d'étudiant
def donnees_carte(r):
    return {"nom": r["nom"], "prenom": r["prenom"], "date_naissance": r["date_naissance"], "lieu_naissance": r["lieu_naissance"],
            "matricule": r["matricule"], "filiere": r["filiere"], "niveau": r["niveau"], "annee": r["annee"],
            "photo_path": sm_db.chemin_photo(r["photo"])}


@route("GET", r"/cartes/(\d+)\.pdf", ADMIN)
def carte_individuelle(req, ins_id):
    with sm_db.db() as c:
        s = sc.situation(c, int(ins_id))
        if not s:
            return erreur(req, 404, "Inscription introuvable.")
        ctx = ctx_doc(c, s["annee"])
        sm_db.historiser(c, req.user, "Génération d'une carte d'étudiant", f"etudiant:{s['etu_id']}", f"{s['matricule']} {s['nom']}")
    return pdf(req, f"carte_{s['matricule']}.pdf", lambda: sm_pdf.pdf_cartes([donnees_carte(s)], ctx, a4=False))


@route("GET", "/cartes/classe.pdf", ADMIN)
def cartes_classe(req):
    fid, nid, statut, q = lire_filtres(req)
    with sm_db.db() as c:
        a = annee_choisie(c, req)
        rows = sc.liste_situations(c, a["id"], fid, nid, statut, q)
        ctx = ctx_doc(c, a["libelle"])
        if not rows:
            return erreur(req, 404, "Aucun étudiant dans cette sélection.")
        sm_db.historiser(c, req.user, "Génération de cartes d'étudiants", "cartes", f"{len(rows)} carte(s), année {a['libelle']}")
    return pdf(req, "cartes_etudiants.pdf", lambda: sm_pdf.pdf_cartes([donnees_carte(r) for r in rows[:400]], ctx, a4=True))
