# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - toutes les pages et actions de l'application."""
import json
import re
import secrets
import sqlite3
from datetime import date, datetime

import sm_calc
import sm_db
import sm_export
import sm_pdf
import sm_scolarite
import sm_ui
from sm_ui import h, champ, table, badge, badge_lot, badge_decision, csrf, bouton_post, barres_svg, barres_h_svg
from sm_web import (route, page, redirect, fichier, Rep, erreur, creer_session, fermer_session, cookie_session,
                    tentatives_recentes, noter_echec, effacer_echecs)

ADMIN, ENS = ("admin",), ("enseignant",)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
IDENT_RE = re.compile(r"^[A-Za-z0-9._@-]{3,40}$")
STATUTS_ETU = [("actif", "Actif"), ("suspendu", "Suspendu"), ("diplome", "Diplômé"), ("abandon", "Abandon"),
               ("inactif", "Désactivé")]


# ================================================================ outils communs
def date_fr(d):
    return f"{d[8:]}/{d[5:7]}/{d[:4]}" if d and len(d) == 10 and d[4] == "-" else (d or "")


def date_iso(s):
    s = (s or "").strip()
    if not s:
        return ""
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return s
    except ValueError:
        pass
    try:
        return datetime.strptime(s, "%d/%m/%Y").strftime("%Y-%m-%d")
    except ValueError:
        raise ValueError(f"Date invalide : « {s} » (format JJ/MM/AAAA).")


def opts(rows, val="id", lib="nom", vide=None):
    r = [("", vide)] if vide is not None else []
    return r + [(x[val], x[lib]) for x in rows]


def listes(c):
    return {"annees": c.execute("SELECT * FROM annees ORDER BY libelle DESC").fetchall(),
            "filieres": c.execute("SELECT * FROM filieres ORDER BY nom").fetchall(),
            "niveaux": c.execute("SELECT * FROM niveaux ORDER BY ordre").fetchall()}


def annee_choisie(c, req):
    try:
        a = c.execute("SELECT * FROM annees WHERE id=?", (int(req.q("annee")),)).fetchone()
    except ValueError:
        a = None
    return a or sm_db.annee_active(c)


def ctx_doc(c, annee="", filiere="", niveau="", semestre=1):
    g = lambda k: sm_db.param(c, k)
    return {"etablissement": g("nom_etablissement"), "sigle": g("sigle"), "adresse": g("adresse"),
            "telephone": g("telephone"), "signataire": g("signataire"), "logo": sm_db.chemin_logo(),
            "annee": annee, "filiere": filiere, "niveau": niveau, "semestre": semestre,
            "exiger": g("exiger_validation_bulletin") == "1"}


def pdf(req, nom, fabrique):
    if not sm_pdf.DISPONIBLE:
        return erreur(req, 500, "Le module PDF (reportlab) n'est pas installé. Lancez INSTALLER.bat "
                                "(ou : pip install reportlab pillow) puis redémarrez l'application.")
    return fichier(fabrique(), "application/pdf", nom, inline=True)


def provisoire(res):
    return res["p"]["exiger_validation"] and not res["tout_valide"]


def pagination(req, total, pg, par=40):
    pages = max(1, (total + par - 1) // par)
    if pages == 1:
        return ""
    base = {k: v for k, v in req.query.items() if k != "page"}
    from urllib.parse import urlencode
    liens = "".join(f'<a class="btn btn-sm {"btn-bleu" if i == pg else "btn-gris"}" href="?{urlencode({**base, "page": i})}">{i}</a>'
                    for i in range(1, pages + 1))
    return f'<div class="barre">{liens}</div>'


def cle_a_changer(c, uid):
    c.execute("UPDATE utilisateurs SET mdp_a_changer=1 WHERE id=?", (uid,))


# ================================================================ connexion / installation
@route("GET", "/connexion", None)
def connexion_get(req):
    if req.user:
        return redirect("/")
    espace = req.q("espace")
    if espace not in ("admin", "enseignant"):
        info = '<div class="flash ok">Installation terminée. Connectez-vous.</div>' if req.q("ok") else ""
        corps = (f'{info}<h2>Bienvenue</h2><p style="color:#555">Choisissez votre espace de connexion</p>'
                 '<a class="espace" href="/connexion?espace=admin"><b>Compte administrateur</b>'
                 '<span>Promotrice et direction : gestion complète, validation, bulletins</span></a>'
                 '<a class="espace" href="/connexion?espace=enseignant"><b>Compte enseignant</b>'
                 '<span>Saisie des notes de vos matières</span></a>')
        return Rep(sm_ui.page_publique("Connexion", corps))
    jeton = secrets.token_urlsafe(16)
    titre = "Compte administrateur" if espace == "admin" else "Compte enseignant"
    msg = f'<div class="flash err">{h(req.q("erreur"))}</div>' if req.q("erreur") else ""
    corps = (f'<a href="/connexion">&larr; Changer d\'espace</a><h2 style="margin-top:14px">{titre}</h2>{msg}'
             f'<form method="post" action="/connexion"><input type="hidden" name="lcsrf" value="{jeton}">'
             f'<input type="hidden" name="espace" value="{espace}">'
             f'{champ("identifiant", "Identifiant", requis=True, extra="autocomplete=username autofocus")}<br>'
             f'{champ("mdp", "Mot de passe", type="password", requis=True, extra="autocomplete=current-password")}'
             f'<br><button class="btn" style="width:100%;padding:12px">Se connecter</button></form>')
    rep = Rep(sm_ui.page_publique("Connexion", corps))
    rep.cookies.append(f"lcsrf={jeton}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1800")
    return rep


@route("POST", "/connexion", None)
def connexion_post(req):
    espace = req.f("espace")
    ident = req.f("identifiant")
    if not secrets.compare_digest(req.form.get("lcsrf", "x"), req.cookies.get("lcsrf", "y")) or espace not in (
            "admin", "enseignant"):
        return redirect("/connexion")
    cle = f"{ident.lower()}|{req.ip}"
    if tentatives_recentes(cle) >= 5:
        return redirect(f"/connexion?espace={espace}&erreur=Trop de tentatives. Réessayez dans 10 minutes.")
    with sm_db.db() as c:
        u = c.execute("SELECT * FROM utilisateurs WHERE identifiant=?", (ident,)).fetchone()
        ok = bool(u and u["actif"] and u["role"] == espace and sm_db.verifier(req.form.get("mdp", ""), u["mdp"]))
        if not ok:
            noter_echec(cle)
            sm_db.historiser(c, None, "Échec de connexion", "connexion", f"Identifiant : {ident} ({req.ip})")
            return redirect(f"/connexion?espace={espace}&erreur=Identifiant ou mot de passe incorrect pour cet espace.")
        sm_db.historiser(c, dict(u), "Connexion", "connexion", req.ip)
        if u["role"] == "admin":
            try:
                sm_db.sauvegarde_auto()
            except Exception:
                pass
    effacer_echecs(cle)
    rep = redirect("/")
    rep.cookies.append(cookie_session(creer_session(u["id"], req.ip)))
    rep.cookies.append("lcsrf=; Path=/; Max-Age=0")
    return rep


@route("POST", "/deconnexion")
def deconnexion(req):
    with sm_db.db() as c:
        sm_db.historiser(c, req.user, "Déconnexion", "connexion")
    fermer_session(req)
    rep = redirect("/connexion")
    rep.cookies.append(cookie_session("", supprimer=True))
    return rep


@route("GET", "/")
def accueil(req):
    return redirect("/admin" if req.user["role"] == "admin" else "/enseignant")


@route("GET", "/installation", None)
def installation_get(req):
    with sm_db.db() as c:
        if c.execute("SELECT 1 FROM utilisateurs WHERE role='admin'").fetchone():
            return redirect("/connexion")
    jeton = secrets.token_urlsafe(16)
    msg = f'<div class="flash err">{h(req.q("erreur"))}</div>' if req.q("erreur") else ""
    bloc = lambda p, t: (f'<h3 style="color:#0B1F4B">{t}</h3>{champ(p + "_nom", "Nom", requis=True)}<br>'
                         f'{champ(p + "_prenom", "Prénom")}<br>{champ(p + "_id", "Identifiant", requis=True)}<br>'
                         f'{champ(p + "_mdp", "Mot de passe", type="password", requis=True, aide="8 caractères minimum, avec lettres et chiffres")}<br>')
    corps = (f'<h2>Première installation</h2><p>Créez les deux comptes administrateurs. Ils auront exactement '
             f'les mêmes droits.</p>{msg}<form method="post" action="/installation">'
             f'<input type="hidden" name="lcsrf" value="{jeton}">{bloc("p", "Compte de la promotrice")}'
             f'{bloc("d", "Compte du directeur")}<button class="btn" style="width:100%;padding:12px">'
             f'Créer les comptes</button></form>')
    rep = Rep(sm_ui.page_publique("Installation", corps))
    rep.cookies.append(f"lcsrf={jeton}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1800")
    return rep


@route("POST", "/installation", None)
def installation_post(req):
    if not secrets.compare_digest(req.form.get("lcsrf", "x"), req.cookies.get("lcsrf", "y")):
        return redirect("/installation")
    try:
        comptes = []
        for p, titre in (("p", "Promotrice"), ("d", "Directeur")):
            nom, ident, mdp = req.f(p + "_nom"), req.f(p + "_id"), req.form.get(p + "_mdp", "")
            if not nom or not IDENT_RE.match(ident):
                raise ValueError("Nom et identifiant (3 à 40 caractères, sans espace) obligatoires.")
            e = sm_db.erreur_mdp(mdp)
            if e:
                raise ValueError(e)
            comptes.append((ident, mdp, nom, req.f(p + "_prenom"), titre))
        if comptes[0][0].lower() == comptes[1][0].lower():
            raise ValueError("Les deux identifiants doivent être différents.")
        with sm_db.db() as c:
            if c.execute("SELECT 1 FROM utilisateurs WHERE role='admin'").fetchone():
                return redirect("/connexion")
            for ident, mdp, nom, prenom, titre in comptes:
                sm_db.creer_utilisateur(c, ident, mdp, "admin", nom, prenom, titre)
            sm_db.historiser(c, None, "Installation", "installation", "Création des comptes administrateurs")
    except ValueError as e:
        return redirect(f"/installation?erreur={e}")
    return redirect("/connexion?ok=1")


@route("GET", "/logo", None)
def logo(req):
    p = sm_db.chemin_logo()
    if not p:
        return erreur(req, 404, "Pas de logo.")
    with open(p, "rb") as f:
        return fichier(f.read(), "image/png" if p.endswith(".png") else "image/jpeg")


@route("GET", r"/photos/([A-Za-z0-9_.-]+)")
def photo(req, nom):
    p = sm_db.chemin_photo(nom)
    if not p:
        return erreur(req, 404, "Photo introuvable.")
    with open(p, "rb") as f:
        return fichier(f.read(), "image/png" if p.endswith(".png") else "image/jpeg")


def img(nom, classe="photo"):
    return f'<img class="{classe}" src="/photos/{h(nom)}" alt="">' if nom else f'<span class="{classe}" style="display:inline-block"></span>'


# ================================================================ mon compte
@route("GET", "/mon-compte")
def mon_compte(req):
    u = req.user
    force = '<div class="alerte">Vous devez choisir un nouveau mot de passe avant de continuer.</div>' if u["mdp_a_changer"] else ""
    corps = (f'{force}<div class="card"><h2>Mon profil</h2><dl class="kv"><dt>Nom</dt><dd>{h(sm_db.nom_complet(u))}</dd>'
             f'<dt>Identifiant</dt><dd>{h(u["identifiant"])}</dd><dt>Profil</dt><dd>{h(u["titre"] or u["role"])}</dd></dl></div>'
             f'<div class="card"><h2>Changer mon mot de passe</h2><form method="post" action="/mon-compte">{csrf(req)}'
             f'<div class="form-grid">{champ("actuel", "Mot de passe actuel", type="password", requis=True)}'
             f'{champ("nouveau", "Nouveau mot de passe", type="password", requis=True, aide="8 caractères minimum, lettres et chiffres")}'
             f'{champ("confirmation", "Confirmation", type="password", requis=True)}</div><br>'
             f'<button class="btn">Enregistrer</button></form></div>')
    return page(req, "Mon compte", corps)


@route("POST", "/mon-compte")
def mon_compte_post(req):
    u = req.user
    nouveau = req.form.get("nouveau", "")
    with sm_db.db() as c:
        row = c.execute("SELECT mdp FROM utilisateurs WHERE id=?", (u["id"],)).fetchone()
        err = None
        if not sm_db.verifier(req.form.get("actuel", ""), row["mdp"]):
            err = "Mot de passe actuel incorrect."
        elif nouveau != req.form.get("confirmation", ""):
            err = "La confirmation ne correspond pas."
        else:
            err = sm_db.erreur_mdp(nouveau)
        if err:
            return redirect("/mon-compte", flash=("err", err))
        c.execute("UPDATE utilisateurs SET mdp=?, mdp_a_changer=0 WHERE id=?", (sm_db.hacher(nouveau), u["id"]))
        c.execute("DELETE FROM sessions WHERE utilisateur_id=? AND jeton<>?", (u["id"], req.sid))
        sm_db.historiser(c, u, "Changement de mot de passe", "compte")
    return redirect("/", flash=("ok", "Mot de passe modifié."))


# ================================================================ tableaux de bord
@route("GET", "/admin", ADMIN)
def tableau_bord(req):
    with sm_db.db() as c:
        a = sm_db.annee_active(c)
        try:
            sem = int(req.q("semestre")) if req.q("semestre") in ("1", "2") else sm_calc.semestre_courant(c, a["id"])
        except ValueError:
            sem = 1
        st = sm_calc.statistiques(c, a["id"], sem)
        p = sm_calc.lire_params(c)
        recents = c.execute("SELECT * FROM historique ORDER BY id DESC LIMIT 6").fetchall()
        fin = sm_scolarite.totaux(sm_scolarite.liste_situations(c, a["id"]))
    alerte = ""
    if not p["confirmes"]:
        alerte = ('<div class="alerte"><b>Paramètres académiques à confirmer.</b> Les pondérations et règles de calcul '
                  'doivent être confirmées par la direction avant la mise en service. '
                  '<a href="/parametres">Ouvrir les paramètres</a></div>')
    if st["en_attente_validation"]:
        alerte += (f'<div class="alerte"><b>{st["en_attente_validation"]} saisie(s) de notes en attente de '
                   f'validation.</b> <a href="/notes?statut=soumis&semestre={sem}">Les consulter</a></div>')
    cartes = "".join(f'<div class="stat"><b>{v}</b><span>{l}</span></div>' for l, v in (
        ("Étudiants", st["etudiants"]), ("Enseignants", st["enseignants"]), ("Filières", st["filieres"]),
        ("Niveaux", st["niveaux"]), ("Matières", st["matieres"]), ("Comptes actifs", st["comptes_actifs"])))
    e = st["etat_saisies"]
    etat = table(["État de la saisie", "Matières"], [
        [badge_lot(None), e["non commencé"]], [badge_lot("brouillon"), e["brouillon"]],
        [badge_lot("soumis"), e["soumis"]], [badge_lot("correction"), e["correction"]],
        [badge_lot("valide"), e["valide"]]], ["", "c"])
    taux = f'{st["taux_reussite"]} %' if st["taux_reussite"] is not None else "-"
    meil = table(["Étudiant", "Classe", "Moyenne"], [[h(n), h(cl), sm_calc.f2(m)] for m, n, cl in st["meilleurs"]],
                 ["", "", "c"], "Pas encore de résultats.")
    hist = table(["Date", "Utilisateur", "Action"], [[h(r["date"][5:16]), h(r["utilisateur"]), h(r["action"])]
                                                     for r in recents], vide="Aucune activité.")
    sel = "".join(f'<a class="btn btn-sm {"btn-bleu" if s == sem else "btn-gris"}" href="/admin?semestre={s}">Semestre {s}</a>'
                  for s in (1, 2))
    scol = (f'<div class="card"><h2>Scolarité {h(a["libelle"])} <a class="btn btn-sm" style="float:right" href="/inscriptions">Détail</a></h2>'
            f'<div class="stats" style="margin:0"><div class="stat"><b>{sm_scolarite.fmt(fin["attendu"])}</b><span>Attendu (FCFA)</span></div>'
            f'<div class="stat"><b>{sm_scolarite.fmt(fin["encaisse"])}</b><span>Encaissé (FCFA)</span></div>'
            f'<div class="stat"><b>{sm_scolarite.fmt(fin["reste"])}</b><span>Reste à recouvrer</span></div>'
            f'<div class="stat"><b>{fin["Soldé"]}</b><span>Soldés sur {fin["effectif"]}</span></div></div></div>')
    corps = (f'{alerte}<div class="stats">{cartes}</div>{scol}<div class="barre">{sel}'
             f'<span style="margin-left:8px">Année académique {h(a["libelle"])}</span></div>'
             f'<div class="cols2"><div class="card"><h2>Étudiants par filière</h2>{barres_h_svg(st["par_filiere"])}</div>'
             f'<div class="card"><h2>Étudiants par niveau</h2>{barres_svg(st["par_niveau"])}'
             f'{barres_svg(st["par_sexe"], 280, 150) if st["par_sexe"] else ""}</div></div>'
             f'<div class="cols2"><div class="card"><h2>État des saisies de notes (S{sem})</h2>{etat}</div>'
             f'<div class="card"><h2>Résultats académiques (S{sem})</h2><div class="stats" style="grid-template-columns:repeat(3,1fr)">'
             f'<div class="stat"><b>{taux}</b><span>Taux de réussite</span></div>'
             f'<div class="stat"><b>{sm_calc.f2(st["moyenne_etablissement"])}</b><span>Moyenne générale</span></div>'
             f'<div class="stat"><b>{st["admis"]}</b><span>Admis</span></div></div>{meil}</div></div>'
             f'<div class="card"><h2>Dernières activités</h2>{hist}<a href="/historique">Voir tout l\'historique</a></div>')
    return page(req, "Tableau de bord", corps, "/admin")


@route("GET", "/enseignant", ENS)
def tableau_enseignant(req):
    with sm_db.db() as c:
        a = sm_db.annee_active(c)
        lots = sm_calc.lots_enseignant(c, req.user["id"], a["id"])
        sems = {s["numero"]: s for s in c.execute("SELECT * FROM semestres WHERE annee_id=?", (a["id"],))}
        corr = c.execute("""SELECT s.semestre, s.commentaire, m.nom FROM saisies s JOIN matieres m ON m.id=s.matiere_id
                            JOIN affectations af ON af.matiere_id=m.id AND af.enseignant_id=?
                            WHERE s.annee_id=? AND s.statut='correction'""", (req.user["id"], a["id"])).fetchall()
    info = []
    for n in (1, 2):
        ok, msg = (False, "Non défini")
        if n in sems:
            with sm_db.db() as c:
                ok, msg = sm_calc.semestre_ouvert(c, a["id"], n)
        info.append(f'Semestre {n} : ' + (badge("Saisie ouverte", "ok") if ok else badge(msg or "Fermé", "gray")))
    alertes = "".join(f'<div class="alerte"><b>Correction demandée</b> - {h(r["nom"])} (S{r["semestre"]}) : '
                      f'{h(r["commentaire"] or "")}</div>' for r in corr)
    lignes = []
    for r in lots:
        liens = "".join(f'<a class="btn btn-sm" href="/notes/{r["matiere_id"]}/{s}?annee={a["id"]}">S{s} : '
                        f'{"Saisir" if (r[f"s{s}"] in (None, "brouillon", "correction")) else "Consulter"}</a>' for s in (1, 2))
        lignes.append([f'{h(r["code"])} - {h(r["matiere"])}' + (" (responsable)" if r["responsable"] else ""),
                       h(r["filiere"]), h(r["niveau"]), r["effectif"], badge_lot(r["s1"]), badge_lot(r["s2"]), liens])
    corps = (f'{alertes}<div class="card"><h2>Année académique {h(a["libelle"])}</h2><p>{" &nbsp; ".join(info)}</p></div>'
             f'<div class="card"><h2>Mes matières</h2>'
             + table(["Matière", "Filière", "Niveau", "Étudiants", "S1", "S2", "Saisie des notes"], lignes,
                     ["", "", "", "c", "c", "c", ""], "Aucune matière ne vous est attribuée pour le moment.")
             + '</div>')
    return page(req, "Mon espace enseignant", corps, "/enseignant")


# ================================================================ étudiants
def requete_etudiants(c, req, user, limite=None, offset=0):
    a = annee_choisie(c, req)
    where, args = ["i.annee_id=?"], [a["id"]]
    q = req.q("q").strip()
    if q:
        where.append("(e.matricule LIKE ? OR e.nom LIKE ? OR e.prenom LIKE ?)")
        args += [f"%{q}%"] * 3
    fid, nid = req.entier(req.query, "filiere"), req.entier(req.query, "niveau")
    if fid:
        where.append("i.filiere_id=?")
        args.append(fid)
    if nid:
        where.append("i.niveau_id=?")
        args.append(nid)
    st = req.q("statut", "")
    if st in dict(STATUTS_ETU):
        where.append("e.statut=?")
        args.append(st)
    else:
        where.append("e.statut <> 'inactif'")
    if user["role"] == "enseignant":
        where.append("EXISTS (SELECT 1 FROM affectations a2 JOIN matieres m ON m.id=a2.matiere_id WHERE "
                     "a2.enseignant_id=? AND m.actif=1 AND m.filiere_id=i.filiere_id AND m.niveau_id=i.niveau_id)")
        args.append(user["id"])
    base = (" FROM inscriptions i JOIN etudiants e ON e.id=i.etudiant_id JOIN filieres f ON f.id=i.filiere_id "
            "JOIN niveaux n ON n.id=i.niveau_id JOIN annees a ON a.id=i.annee_id WHERE " + " AND ".join(where))
    total = c.execute("SELECT COUNT(*)" + base, args).fetchone()[0]
    sql = ("SELECT e.*, f.nom AS filiere, n.nom AS niveau, i.groupe, a.libelle AS annee" + base +
           " ORDER BY e.nom, e.prenom" + (f" LIMIT {int(limite)} OFFSET {int(offset)}" if limite else ""))
    return c.execute(sql, args).fetchall(), total, a


@route("GET", "/etudiants")
def etudiants_liste(req):
    adm = req.user["role"] == "admin"
    try:
        pg = max(1, int(req.q("page", "1")))
    except ValueError:
        pg = 1
    with sm_db.db() as c:
        lignes, total, a = requete_etudiants(c, req, req.user, 40, (pg - 1) * 40)
        L = listes(c)
    filtres = (f'<form method="get" class="barre"><div class="champ"><label>Recherche</label>'
               f'<input name="q" value="{h(req.q("q"))}" placeholder="Nom, prénom, matricule"></div>'
               f'{champ("annee", "Année", a["id"], options=opts(L["annees"], "id", "libelle"))}'
               f'{champ("filiere", "Filière", req.q("filiere"), options=opts(L["filieres"], vide="Toutes"))}'
               f'{champ("niveau", "Niveau", req.q("niveau"), options=opts(L["niveaux"], vide="Tous"))}'
               + (champ("statut", "Statut", req.q("statut"), options=[("", "Tous (sauf désactivés)")] + STATUTS_ETU) if adm else "")
               + '<button class="btn btn-bleu">Filtrer</button></form>')
    from urllib.parse import urlencode
    qs = urlencode({k: v for k, v in req.query.items() if k != "page"})
    actions = ""
    if adm:
        actions = (f'<div class="barre"><a class="btn" href="/etudiants/nouveau">+ Ajouter un étudiant</a>'
                   f'<a class="btn btn-bleu" href="/etudiants/import">Importer (Excel/CSV)</a>'
                   f'<a class="btn btn-bleu" href="/etudiants/export.xlsx?{qs}">Exporter Excel</a>'
                   f'<a class="btn btn-bleu" href="/etudiants/liste.pdf?{qs}">Liste PDF</a></div>')
    rows = []
    for e in lignes:
        nom = f'<a href="/etudiants/{e["id"]}">{h(e["nom"])}</a>' if adm else h(e["nom"])
        r = [img(e["photo"]), h(e["matricule"]), nom, h(e["prenom"]), h(e["sexe"] or ""), h(e["filiere"]),
             h(e["niveau"]), h(e["groupe"] or "")]
        if adm:
            r += [badge(dict(STATUTS_ETU)[e["statut"]], "ok" if e["statut"] == "actif" else "warn"),
                  f'<a class="btn btn-sm" href="/etudiants/{e["id"]}/modifier">Modifier</a>']
        rows.append(r)
    ent = ["", "Matricule", "Nom", "Prénom", "Sexe", "Filière", "Niveau", "Groupe"] + (["Statut", ""] if adm else [])
    note = "" if adm else '<p class="alerte">Liste en lecture seule : étudiants des classes où vous enseignez.</p>'
    corps = (f'{note}{actions}<div class="card">{filtres}<p>{total} étudiant(s)</p>{table(ent, rows)}'
             f'{pagination(req, total, pg)}</div>')
    return page(req, "Étudiants", corps, "/etudiants")


@route("GET", "/etudiants/export.xlsx", ADMIN)
def etudiants_export(req):
    with sm_db.db() as c:
        lignes, _, a = requete_etudiants(c, req, req.user)
    data = [["Matricule", "Nom", "Prénom", "Sexe", "Date de naissance", "Lieu de naissance", "Téléphone", "Email",
             "Tuteur", "Filière", "Niveau", "Groupe", "Statut", "Année"]]
    for e in lignes:
        data.append([e["matricule"], e["nom"], e["prenom"], e["sexe"], date_fr(e["date_naissance"]),
                     e["lieu_naissance"], e["telephone"], e["email"], e["tuteur"], e["filiere"], e["niveau"],
                     e["groupe"], e["statut"], e["annee"]])
    return fichier(sm_export.ecrire_xlsx("Étudiants", data, [14, 20, 20, 6, 14, 18, 14, 24, 20, 28, 16, 10, 10, 11]),
                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "etudiants.xlsx")


@route("GET", "/etudiants/liste.pdf", ADMIN)
def etudiants_pdf(req):
    with sm_db.db() as c:
        lignes, _, a = requete_etudiants(c, req, req.user)
        ctx = ctx_doc(c, a["libelle"])
    return pdf(req, "liste_etudiants.pdf", lambda: sm_pdf.pdf_liste_etudiants(
        lignes, ctx, f"LISTE DES ÉTUDIANTS - ANNÉE ACADÉMIQUE {a['libelle']}"))


@route("GET", "/etudiants/modele.xlsx", ADMIN)
def etudiants_modele(req):
    data = [["Matricule", "Nom", "Prénom", "Sexe", "Date de naissance", "Lieu de naissance", "Téléphone", "Email",
             "Tuteur", "Filière", "Niveau", "Groupe"],
            ["", "MBALLA", "Jean", "M", "15/03/2004", "Ebolowa", "699000000", "jean@example.com", "M. Mballa",
             "Réseau et Sécurité", "Première année", "A"]]
    return fichier(sm_export.ecrire_xlsx("Modèle", data, [14, 20, 20, 6, 16, 18, 14, 24, 20, 28, 16, 10]),
                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "modele_import_etudiants.xlsx")


def champs_etudiant(L, v, annee_ids=None, avec_statut=False, avec_annee=False):
    f = (champ("matricule", "Matricule (unique)", v.get("matricule"), requis=True)
         + champ("nom", "Nom", v.get("nom"), requis=True) + champ("prenom", "Prénom", v.get("prenom"), requis=True)
         + champ("sexe", "Sexe", v.get("sexe"), options=[("M", "Masculin"), ("F", "Féminin")], requis=True)
         + champ("date_naissance", "Date de naissance", v.get("date_naissance"), type="date")
         + champ("lieu_naissance", "Lieu de naissance", v.get("lieu_naissance"))
         + champ("telephone", "Téléphone", v.get("telephone"), type="tel")
         + champ("email", "Adresse e-mail", v.get("email"), type="email")
         + champ("tuteur", "Parent ou tuteur", v.get("tuteur"))
         + champ("filiere", "Filière", v.get("filiere"), options=opts(L["filieres"]), requis=True)
         + champ("niveau", "Niveau", v.get("niveau"), options=opts(L["niveaux"]), requis=True)
         + champ("groupe", "Classe / groupe", v.get("groupe"))
         + (champ("annee", "Année académique", v.get("annee"), options=opts(L["annees"], "id", "libelle")) if avec_annee else "")
         + champ("date_inscription", "Date d'inscription", v.get("date_inscription"), type="date")
         + (champ("statut", "Statut", v.get("statut"), options=STATUTS_ETU) if avec_statut else "")
         + '<div class="champ"><label for="photo">Photo (JPEG ou PNG, 2 Mo max)</label>'
           '<input id="photo" name="photo" type="file" accept="image/png,image/jpeg"></div>')
    if avec_annee:
        f += ('<div class="champ" style="grid-column:1/-1"><h3 style="color:#0B1F4B;margin:8px 0 0">Scolarité (facultatif)</h3></div>'
              + champ("montant_du", "Scolarité à payer (FCFA)", aide="Laisser vide : le tarif de la classe est appliqué automatiquement.", extra="inputmode=numeric")
              + champ("versement", "Premier versement (FCFA)", aide="Un reçu est édité si un montant est saisi.", extra="inputmode=numeric")
              + champ("mode_paiement", "Mode de paiement", options=[(m, m) for m in sm_scolarite.MODES])
              + champ("reference_paiement", "Référence du paiement"))
    return f'<div class="form-grid">{f}</div>'


def lire_etudiant(req, c, existant_id=None):
    d = {k: req.f(k) for k in ("matricule", "nom", "prenom", "sexe", "lieu_naissance", "telephone", "email",
                               "tuteur", "groupe")}
    if not d["matricule"] or not sm_calc.MATRICULE_RE.match(d["matricule"]):
        raise ValueError("Matricule obligatoire (3 à 30 caractères : lettres, chiffres, . _ / -).")
    if not d["nom"] or not d["prenom"]:
        raise ValueError("Le nom et le prénom sont obligatoires.")
    if d["sexe"] not in ("M", "F"):
        raise ValueError("Choisissez le sexe.")
    if d["email"] and not EMAIL_RE.match(d["email"]):
        raise ValueError("Adresse e-mail invalide.")
    d["date_naissance"] = date_iso(req.f("date_naissance"))
    d["date_inscription"] = date_iso(req.f("date_inscription")) or date.today().isoformat()
    d["nom"] = d["nom"].upper()
    d["filiere_id"], d["niveau_id"] = req.entier(req.form, "filiere"), req.entier(req.form, "niveau")
    if not d["filiere_id"] or not d["niveau_id"]:
        raise ValueError("Choisissez la filière et le niveau.")
    dup = c.execute("SELECT id FROM etudiants WHERE matricule=? AND id<>?", (d["matricule"], existant_id or 0)).fetchone()
    if dup:
        raise ValueError("Ce matricule existe déjà : il doit être unique.")
    return d


@route("GET", "/etudiants/nouveau", ADMIN)
def etudiant_nouveau(req):
    with sm_db.db() as c:
        L, a = listes(c), sm_db.annee_active(c)
        mat = sm_calc.prochain_matricule(c, a["libelle"])
    v = {"matricule": mat, "sexe": "M", "annee": a["id"], "date_inscription": date.today().isoformat()}
    corps = (f'<div class="card"><h2>Nouvel étudiant</h2><form method="post" action="/etudiants/nouveau" '
             f'enctype="multipart/form-data">{csrf(req)}{champs_etudiant(L, v, avec_annee=True)}<br>'
             f'<button class="btn">Enregistrer</button> <a class="btn btn-gris" href="/etudiants">Annuler</a></form></div>')
    return page(req, "Nouvel étudiant", corps, "/etudiants")


@route("POST", "/etudiants/nouveau", ADMIN)
def etudiant_creer(req):
    photo_nom = None
    try:
        with sm_db.db() as c:
            d = lire_etudiant(req, c)
            annee = req.entier(req.form, "annee") or sm_db.annee_active(c)["id"]
            if "photo" in req.fichiers:
                photo_nom = sm_db.enregistrer_photo(req.fichiers["photo"][1], "etu")
            cur = c.execute("""INSERT INTO etudiants(matricule, nom, prenom, sexe, date_naissance, lieu_naissance,
                               telephone, email, tuteur, photo, statut, date_inscription)
                               VALUES(?,?,?,?,?,?,?,?,?,?, 'actif', ?)""",
                            (d["matricule"], d["nom"], d["prenom"], d["sexe"], d["date_naissance"], d["lieu_naissance"],
                             d["telephone"], d["email"], d["tuteur"], photo_nom, d["date_inscription"]))
            ins_id = c.execute("INSERT INTO inscriptions(etudiant_id, annee_id, filiere_id, niveau_id, groupe, date_inscription) "
                               "VALUES(?,?,?,?,?,?)", (cur.lastrowid, annee, d["filiere_id"], d["niveau_id"], d["groupe"],
                                                       d["date_inscription"])).lastrowid
            sm_db.historiser(c, req.user, "Ajout d'un étudiant", f"etudiant:{cur.lastrowid}",
                             f"{d['matricule']} {d['nom']} {d['prenom']}")
            if req.f("montant_du"):
                c.execute("UPDATE inscriptions SET montant_du=? WHERE id=?",
                          (sm_scolarite.lire_montant(req.f("montant_du"), "La scolarité à payer"), ins_id))
            else:
                sm_scolarite.appliquer_tarif(c, ins_id)
            msg = "Étudiant inscrit."
            if req.f("versement"):
                sm_scolarite.enregistrer_paiement(c, req.user, ins_id, sm_scolarite.lire_montant(req.f("versement"), "Le versement"),
                                                  d["date_inscription"] if d["date_inscription"] <= date.today().isoformat() else "",
                                                  req.f("mode_paiement") or "Espèces", req.f("reference_paiement"), "Inscription")
                msg = "Étudiant inscrit et premier versement enregistré."
            elif not c.execute("SELECT montant_du FROM inscriptions WHERE id=?", (ins_id,)).fetchone()[0]:
                msg += " Aucun tarif n'est défini pour cette classe : définissez la scolarité pour suivre les paiements."
        return redirect(f"/inscriptions/{ins_id}", flash=("ok", msg))
    except (ValueError, sqlite3.IntegrityError) as e:
        if photo_nom:
            sm_db.supprimer_photo(photo_nom)
        return redirect("/etudiants/nouveau", flash=("err", str(e)))


def fiche_etudiant_data(c, eid):
    e = c.execute("SELECT * FROM etudiants WHERE id=?", (eid,)).fetchone()
    if not e:
        return None, [], []
    insc = c.execute("""SELECT i.*, a.libelle AS annee, f.nom AS filiere, n.nom AS niveau FROM inscriptions i
                        JOIN annees a ON a.id=i.annee_id JOIN filieres f ON f.id=i.filiere_id
                        JOIN niveaux n ON n.id=i.niveau_id WHERE i.etudiant_id=? ORDER BY a.libelle DESC""",
                     (eid,)).fetchall()
    return e, insc, sm_calc.historique_academique(c, eid)


@route("GET", r"/etudiants/(\d+)", ADMIN)
def etudiant_fiche(req, eid):
    eid = int(eid)
    with sm_db.db() as c:
        e, insc, hist = fiche_etudiant_data(c, eid)
        L = listes(c)
        nb_notes = c.execute("SELECT COUNT(*) FROM notes n JOIN inscriptions i ON i.id=n.inscription_id "
                             "WHERE i.etudiant_id=?", (eid,)).fetchone()[0]
    if not e:
        return erreur(req, 404, "Étudiant introuvable.")
    kv = "".join(f"<dt>{h(k)}</dt><dd>{h(v or '-')}</dd>" for k, v in (
        ("Matricule", e["matricule"]), ("Nom", e["nom"]), ("Prénom", e["prenom"]),
        ("Sexe", {"M": "Masculin", "F": "Féminin"}.get(e["sexe"], "")), ("Naissance", f'{date_fr(e["date_naissance"])} à {e["lieu_naissance"] or "-"}'),
        ("Téléphone", e["telephone"]), ("E-mail", e["email"]), ("Parent / tuteur", e["tuteur"]),
        ("Inscrit le", date_fr(e["date_inscription"])), ("Statut", dict(STATUTS_ETU)[e["statut"]])))
    insc_t = table(["Année", "Filière", "Niveau", "Groupe", "Relevé", "Scolarité", "Carte"],
                   [[h(i["annee"]), h(i["filiere"]), h(i["niveau"]), h(i["groupe"] or "-"),
                     f'<a class="btn btn-sm" href="/etudiants/{eid}/releve.pdf?annee={i["annee_id"]}">PDF</a>',
                     f'<a class="btn btn-sm btn-bleu" href="/inscriptions/{i["id"]}">Paiements</a>',
                     f'<a class="btn btn-sm btn-bleu" href="/cartes/{i["id"]}.pdf">Carte PDF</a>'] for i in insc])
    hist_t = table(["Année", "Semestre", "Classe", "Moyenne", "Rang", "Décision"],
                   [[h(x["annee"]), f'S{x["semestre"]}', h(f'{x["filiere"]} / {x["niveau"]}'), sm_calc.f2(x["moyenne"]),
                     f'{x["rang"]} / {x["sur"]}' if x["rang"] else "-", badge_decision(x["decision"])] for x in hist],
                  ["", "c", "", "c", "c", "c"], "Aucun résultat enregistré.")
    nouveau_statut = "actif" if e["statut"] != "actif" else "inactif"
    supp = (bouton_post(req, f"/etudiants/{eid}/supprimer", "Supprimer définitivement", "btn btn-sm btn-rouge",
                        "Supprimer définitivement cet étudiant ?") if nb_notes == 0 else
            '<small>Suppression impossible : l\'étudiant a des notes (désactivez la fiche).</small>')
    reinsc = (f'<form method="post" action="/etudiants/{eid}/reinscrire" class="barre">{csrf(req)}'
              f'{champ("annee", "Année", options=opts(L["annees"], "id", "libelle"))}'
              f'{champ("filiere", "Filière", options=opts(L["filieres"]))}{champ("niveau", "Niveau", options=opts(L["niveaux"]))}'
              f'{champ("groupe", "Groupe")}<button class="btn btn-bleu">Réinscrire</button></form>')
    corps = (f'<div class="barre"><a class="btn" href="/etudiants/{eid}/modifier">Modifier</a>'
             f'<a class="btn btn-bleu" href="/etudiants/{eid}/fiche.pdf">Fiche PDF</a>'
             + bouton_post(req, f"/etudiants/{eid}/statut", "Réactiver" if e["statut"] == "inactif" else "Désactiver la fiche",
                           "btn btn-gris", None, {"statut": nouveau_statut}) + supp + '</div>'
             f'<div class="card"><div class="cols2"><dl class="kv">{kv}</dl><div>{img(e["photo"], "photo-gd")}</div></div></div>'
             f'<div class="card"><h2>Inscriptions</h2>{insc_t}<h2 style="margin-top:14px">Réinscrire (nouvelle année)</h2>{reinsc}</div>'
             f'<div class="card"><h2>Historique académique</h2>{hist_t}</div>')
    return page(req, f'{e["nom"]} {e["prenom"]}', corps, "/etudiants")


@route("GET", r"/etudiants/(\d+)/modifier", ADMIN)
def etudiant_modifier(req, eid):
    eid = int(eid)
    with sm_db.db() as c:
        e = c.execute("SELECT * FROM etudiants WHERE id=?", (eid,)).fetchone()
        i = c.execute("SELECT * FROM inscriptions WHERE etudiant_id=? ORDER BY annee_id DESC LIMIT 1", (eid,)).fetchone()
        L = listes(c)
    if not e:
        return erreur(req, 404, "Étudiant introuvable.")
    v = dict(e, filiere=i["filiere_id"], niveau=i["niveau_id"], groupe=i["groupe"])
    corps = (f'<div class="card"><h2>Modifier {h(e["nom"])} {h(e["prenom"])}</h2>{img(e["photo"], "photo-gd")}'
             f'<form method="post" action="/etudiants/{eid}/modifier" enctype="multipart/form-data">{csrf(req)}'
             f'{champs_etudiant(L, v, avec_statut=True)}<br><button class="btn">Enregistrer</button> '
             f'<a class="btn btn-gris" href="/etudiants/{eid}">Annuler</a></form></div>')
    return page(req, "Modifier un étudiant", corps, "/etudiants")


@route("POST", r"/etudiants/(\d+)/modifier", ADMIN)
def etudiant_maj(req, eid):
    eid = int(eid)
    nouvelle = None
    try:
        with sm_db.db() as c:
            e = c.execute("SELECT * FROM etudiants WHERE id=?", (eid,)).fetchone()
            if not e:
                return erreur(req, 404, "Étudiant introuvable.")
            d = lire_etudiant(req, c, eid)
            statut = req.f("statut") if req.f("statut") in dict(STATUTS_ETU) else e["statut"]
            photo_nom = e["photo"]
            if "photo" in req.fichiers:
                nouvelle = sm_db.enregistrer_photo(req.fichiers["photo"][1], "etu")
                photo_nom = nouvelle
            c.execute("""UPDATE etudiants SET matricule=?, nom=?, prenom=?, sexe=?, date_naissance=?, lieu_naissance=?,
                         telephone=?, email=?, tuteur=?, photo=?, statut=?, date_inscription=? WHERE id=?""",
                      (d["matricule"], d["nom"], d["prenom"], d["sexe"], d["date_naissance"], d["lieu_naissance"],
                       d["telephone"], d["email"], d["tuteur"], photo_nom, statut, d["date_inscription"], eid))
            ins = c.execute("SELECT id FROM inscriptions WHERE etudiant_id=? ORDER BY annee_id DESC LIMIT 1", (eid,)).fetchone()
            ancienne = c.execute("SELECT filiere_id, niveau_id FROM inscriptions WHERE id=?", (ins["id"],)).fetchone()
            c.execute("UPDATE inscriptions SET filiere_id=?, niveau_id=?, groupe=? WHERE id=?",
                      (d["filiere_id"], d["niveau_id"], d["groupe"], ins["id"]))
            if (ancienne["filiere_id"], ancienne["niveau_id"]) != (d["filiere_id"], d["niveau_id"]) and not c.execute(
                    "SELECT 1 FROM paiements WHERE inscription_id=? AND annule=0", (ins["id"],)).fetchone():
                c.execute("UPDATE inscriptions SET montant_du=NULL WHERE id=?", (ins["id"],))
                sm_scolarite.appliquer_tarif(c, ins["id"])
            diffs = [f"{k}: {e[k] or '-'} -> {d[k] or '-'}" for k in ("matricule", "nom", "prenom", "sexe", "telephone", "email")
                     if (e[k] or "") != (d[k] or "")]
            sm_db.historiser(c, req.user, "Modification d'une fiche étudiant", f"etudiant:{eid}",
                             f"{d['matricule']} {d['nom']}" + (" | " + "; ".join(diffs) if diffs else ""))
        if nouvelle and e["photo"]:
            sm_db.supprimer_photo(e["photo"])
        return redirect(f"/etudiants/{eid}", flash=("ok", "Fiche mise à jour."))
    except (ValueError, sqlite3.IntegrityError) as ex:
        if nouvelle:
            sm_db.supprimer_photo(nouvelle)
        return redirect(f"/etudiants/{eid}/modifier", flash=("err", str(ex)))


@route("POST", r"/etudiants/(\d+)/reinscrire", ADMIN)
def etudiant_reinscrire(req, eid):
    eid = int(eid)
    try:
        with sm_db.db() as c:
            a, f, n = req.entier(req.form, "annee"), req.entier(req.form, "filiere"), req.entier(req.form, "niveau")
            if not (a and f and n):
                raise ValueError("Année, filière et niveau sont obligatoires.")
            nouvelle_ins = c.execute("INSERT INTO inscriptions(etudiant_id, annee_id, filiere_id, niveau_id, groupe, date_inscription) "
                                     "VALUES(?,?,?,?,?,?)", (eid, a, f, n, req.f("groupe"), date.today().isoformat())).lastrowid
            sm_scolarite.appliquer_tarif(c, nouvelle_ins)
            sm_db.historiser(c, req.user, "Réinscription d'un étudiant", f"etudiant:{eid}", f"année {a}, filière {f}, niveau {n}")
        return redirect(f"/etudiants/{eid}", flash=("ok", "Étudiant réinscrit. Les anciennes notes sont conservées."))
    except sqlite3.IntegrityError:
        return redirect(f"/etudiants/{eid}", flash=("err", "L'étudiant est déjà inscrit pour cette année."))
    except ValueError as e:
        return redirect(f"/etudiants/{eid}", flash=("err", str(e)))


@route("POST", r"/etudiants/(\d+)/statut", ADMIN)
def etudiant_statut(req, eid):
    eid = int(eid)
    st = req.f("statut")
    if st not in dict(STATUTS_ETU):
        raise PermissionError("Statut invalide.")
    with sm_db.db() as c:
        c.execute("UPDATE etudiants SET statut=? WHERE id=?", (st, eid))
        sm_db.historiser(c, req.user, "Changement de statut d'un étudiant", f"etudiant:{eid}", st)
    return redirect(f"/etudiants/{eid}", flash=("ok", "Statut modifié."))


@route("POST", r"/etudiants/(\d+)/supprimer", ADMIN)
def etudiant_supprimer(req, eid):
    eid = int(eid)
    with sm_db.db() as c:
        e = c.execute("SELECT * FROM etudiants WHERE id=?", (eid,)).fetchone()
        if not e:
            return erreur(req, 404, "Étudiant introuvable.")
        if c.execute("SELECT 1 FROM notes n JOIN inscriptions i ON i.id=n.inscription_id WHERE i.etudiant_id=? LIMIT 1",
                     (eid,)).fetchone():
            return redirect(f"/etudiants/{eid}", flash=("err", "Suppression impossible : l'étudiant a des notes. Désactivez-le."))
        c.execute("DELETE FROM etudiants WHERE id=?", (eid,))
        sm_db.historiser(c, req.user, "Suppression d'un étudiant", f"etudiant:{eid}", f"{e['matricule']} {e['nom']} {e['prenom']}")
    sm_db.supprimer_photo(e["photo"])
    return redirect("/etudiants", flash=("ok", "Étudiant supprimé."))


@route("GET", r"/etudiants/(\d+)/fiche.pdf", ADMIN)
def etudiant_fiche_pdf(req, eid):
    with sm_db.db() as c:
        e, insc, hist = fiche_etudiant_data(c, int(eid))
        ctx = ctx_doc(c)
    if not e:
        return erreur(req, 404, "Étudiant introuvable.")
    return pdf(req, f"fiche_{e['matricule']}.pdf", lambda: sm_pdf.pdf_fiche_etudiant(
        e, insc, hist, ctx, sm_db.chemin_photo(e["photo"])))


@route("GET", r"/etudiants/(\d+)/releve.pdf", ADMIN)
def etudiant_releve(req, eid):
    eid = int(eid)
    with sm_db.db() as c:
        e = c.execute("SELECT * FROM etudiants WHERE id=?", (eid,)).fetchone()
        a = annee_choisie(c, req)
        ins = c.execute("""SELECT i.*, f.nom AS filiere, n.nom AS niveau FROM inscriptions i
                           JOIN filieres f ON f.id=i.filiere_id JOIN niveaux n ON n.id=i.niveau_id
                           WHERE i.etudiant_id=? AND i.annee_id=?""", (eid, a["id"])).fetchone()
        if not e or not ins:
            return erreur(req, 404, "Aucune inscription pour cette année.")
        sems = []
        for s in (1, 2):
            if c.execute("SELECT 1 FROM notes WHERE inscription_id=? AND semestre=? LIMIT 1", (ins["id"], s)).fetchone():
                res = sm_calc.calculer_classe(c, a["id"], ins["filiere_id"], ins["niveau_id"], s)
                et = next(x for x in res["etudiants"] if x["ins_id"] == ins["id"])
                sems.append((s, res, et, ins["filiere"], ins["niveau"]))
        ctx = ctx_doc(c, a["libelle"])
    return pdf(req, f"releve_{e['matricule']}.pdf", lambda: sm_pdf.pdf_releve(e, a["libelle"], sems, ctx))


COLONNES_IMPORT = {"matricule": "matricule", "nom": "nom", "prenom": "prenom", "prénom": "prenom", "sexe": "sexe",
                   "date de naissance": "date_naissance", "lieu de naissance": "lieu_naissance",
                   "téléphone": "telephone", "telephone": "telephone", "email": "email", "e-mail": "email",
                   "tuteur": "tuteur", "filière": "filiere", "filiere": "filiere", "niveau": "niveau", "groupe": "groupe"}


@route("GET", "/etudiants/import", ADMIN)
def import_get(req):
    corps = ('<div class="card"><h2>Importer des étudiants</h2><p>Utilisez le modèle Excel : une ligne par étudiant. '
             'Colonnes : Matricule (facultatif), Nom, Prénom, Sexe (M/F), Date de naissance (JJ/MM/AAAA), Lieu, '
             'Téléphone, Email, Tuteur, Filière, Niveau, Groupe. Les étudiants sont inscrits pour l\'année active. '
             'Si une ligne contient une erreur, rien n\'est importé et la liste des erreurs s\'affiche.</p>'
             '<a class="btn btn-bleu" href="/etudiants/modele.xlsx">Télécharger le modèle</a>'
             f'<form method="post" action="/etudiants/import" enctype="multipart/form-data" style="margin-top:14px">{csrf(req)}'
             '<div class="champ"><label>Fichier .xlsx ou .csv</label><input type="file" name="fichier" accept=".xlsx,.csv" required></div><br>'
             '<button class="btn">Importer</button></form></div>')
    return page(req, "Importer des étudiants", corps, "/etudiants")


@route("POST", "/etudiants/import", ADMIN)
def import_post(req):
    if "fichier" not in req.fichiers:
        return redirect("/etudiants/import", flash=("err", "Choisissez un fichier."))
    nom_f, octets = req.fichiers["fichier"]
    try:
        lignes = sm_export.lire_tableur(nom_f, octets)
    except ValueError as e:
        return redirect("/etudiants/import", flash=("err", str(e)))
    if len(lignes) < 2:
        return redirect("/etudiants/import", flash=("err", "Le fichier ne contient aucune ligne de données."))
    cols = {}
    for j, t in enumerate(lignes[0]):
        k = COLONNES_IMPORT.get(t.strip().lower())
        if k:
            cols[k] = j
    for k in ("nom", "prenom", "sexe", "filiere", "niveau"):
        if k not in cols:
            return redirect("/etudiants/import", flash=("err", f"Colonne manquante : {k}."))
    erreurs, a_creer = [], []
    with sm_db.db() as c:
        a = sm_db.annee_active(c)
        fil = {r["nom"].lower(): r["id"] for r in c.execute("SELECT id, nom FROM filieres")}
        niv = {r["nom"].lower(): r["id"] for r in c.execute("SELECT id, nom FROM niveaux")}
        vus = set()
        for n, lg in enumerate(lignes[1:], start=2):
            g = lambda k: (lg[cols[k]].strip() if k in cols and cols[k] < len(lg) else "")
            try:
                if not g("nom") or not g("prenom"):
                    raise ValueError("nom ou prénom vide")
                sexe = g("sexe").upper()[:1]
                sexe = {"F": "F", "M": "M", "H": "M", "G": "M"}.get(sexe)
                if not sexe:
                    raise ValueError("sexe invalide (M ou F)")
                if g("filiere").lower() not in fil or g("niveau").lower() not in niv:
                    raise ValueError("filière ou niveau inconnu")
                if g("email") and not EMAIL_RE.match(g("email")):
                    raise ValueError("e-mail invalide")
                mat = g("matricule") or sm_calc.prochain_matricule(c, a["libelle"]) + f"-{len(a_creer)}"
                if g("matricule") and not sm_calc.MATRICULE_RE.match(mat):
                    raise ValueError("matricule invalide")
                if mat.lower() in vus or c.execute("SELECT 1 FROM etudiants WHERE matricule=?", (mat,)).fetchone():
                    raise ValueError(f"matricule déjà utilisé ({mat})")
                vus.add(mat.lower())
                a_creer.append((mat, g("nom").upper(), g("prenom"), sexe, date_iso(g("date_naissance")),
                                g("lieu_naissance"), g("telephone"), g("email"), g("tuteur"),
                                fil[g("filiere").lower()], niv[g("niveau").lower()], g("groupe")))
            except ValueError as e:
                erreurs.append(f"Ligne {n} : {e}")
        if erreurs:
            liste = "".join(f"<li>{h(x)}</li>" for x in erreurs[:60])
            return page(req, "Import refusé", f'<div class="card"><h2>Import refusé : {len(erreurs)} erreur(s)</h2>'
                        f'<p>Aucun étudiant n\'a été importé. Corrigez le fichier puis recommencez.</p><ul>{liste}</ul>'
                        f'<a class="btn" href="/etudiants/import">Retour</a></div>', "/etudiants")
        for mat, nom, pre, sexe, dn, ln, tel, em, tut, f, nv, grp in a_creer:
            cur = c.execute("""INSERT INTO etudiants(matricule, nom, prenom, sexe, date_naissance, lieu_naissance, telephone,
                               email, tuteur, statut, date_inscription) VALUES(?,?,?,?,?,?,?,?,?, 'actif', ?)""",
                            (mat, nom, pre, sexe, dn, ln, tel, em, tut, date.today().isoformat()))
            ins_imp = c.execute("INSERT INTO inscriptions(etudiant_id, annee_id, filiere_id, niveau_id, groupe, date_inscription) "
                                "VALUES(?,?,?,?,?,?)", (cur.lastrowid, a["id"], f, nv, grp, date.today().isoformat())).lastrowid
            sm_scolarite.appliquer_tarif(c, ins_imp)
        sm_db.historiser(c, req.user, "Import d'étudiants", "import", f"{len(a_creer)} étudiant(s) depuis {nom_f}")
    return redirect("/etudiants", flash=("ok", f"{len(a_creer)} étudiant(s) importé(s)."))


# ================================================================ enseignants et comptes
def champs_utilisateur(v, nouveau):
    return ('<div class="form-grid">' + champ("nom", "Nom", v.get("nom"), requis=True)
            + champ("prenom", "Prénom", v.get("prenom"))
            + champ("identifiant", "Identifiant de connexion", v.get("identifiant"), requis=True)
            + champ("matricule", "Matricule / identifiant professionnel", v.get("matricule"))
            + champ("telephone", "Téléphone", v.get("telephone"), type="tel")
            + champ("email", "Adresse e-mail", v.get("email"), type="email")
            + champ("fonction", "Fonction", v.get("fonction")) + champ("specialite", "Spécialité", v.get("specialite"))
            + champ("mdp", "Mot de passe initial" + ("" if nouveau else " (laisser vide = inchangé)"), type="text",
                    aide="Laissez vide pour générer un mot de passe temporaire." if nouveau else "")
            + '<div class="champ"><label for="photo">Photo</label><input id="photo" name="photo" type="file" '
              'accept="image/png,image/jpeg"></div></div>')


@route("GET", "/enseignants", ADMIN)
def enseignants_liste(req):
    with sm_db.db() as c:
        rows = c.execute("""SELECT u.*, (SELECT COUNT(*) FROM affectations a WHERE a.enseignant_id=u.id) AS nb
                            FROM utilisateurs u WHERE role='enseignant' ORDER BY nom, prenom""").fetchall()
    lignes = [[img(u["photo"]), f'<a href="/enseignants/{u["id"]}">{h(u["nom"])} {h(u["prenom"])}</a>',
               h(u["identifiant"]), h(u["fonction"] or ""), h(u["specialite"] or ""), h(u["telephone"] or ""),
               u["nb"], badge("Actif", "ok") if u["actif"] else badge("Désactivé", "bad")] for u in rows]
    corps = ('<div class="barre"><a class="btn" href="/enseignants/nouveau">+ Ajouter un enseignant</a></div><div class="card">'
             + table(["", "Nom", "Identifiant", "Fonction", "Spécialité", "Téléphone", "Matières", "Compte"], lignes,
                     ["", "", "", "", "", "", "c", "c"], "Aucun enseignant. Créez le premier compte.") + '</div>')
    return page(req, "Enseignants", corps, "/enseignants")


@route("GET", "/enseignants/nouveau", ADMIN)
def enseignant_nouveau(req):
    corps = (f'<div class="card"><h2>Nouvel enseignant</h2><form method="post" action="/enseignants/nouveau" '
             f'enctype="multipart/form-data">{csrf(req)}{champs_utilisateur({}, True)}<br><button class="btn">Créer le compte</button> '
             f'<a class="btn btn-gris" href="/enseignants">Annuler</a></form></div>')
    return page(req, "Nouvel enseignant", corps, "/enseignants")


def lire_utilisateur(req, c, uid=None):
    d = {k: req.f(k) for k in ("nom", "prenom", "identifiant", "matricule", "telephone", "email", "fonction", "specialite")}
    if not d["nom"] or not IDENT_RE.match(d["identifiant"]):
        raise ValueError("Nom et identifiant obligatoires (identifiant : 3 à 40 caractères, sans espace).")
    if d["email"] and not EMAIL_RE.match(d["email"]):
        raise ValueError("Adresse e-mail invalide.")
    if c.execute("SELECT 1 FROM utilisateurs WHERE identifiant=? AND id<>?", (d["identifiant"], uid or 0)).fetchone():
        raise ValueError("Cet identifiant est déjà utilisé.")
    if d["matricule"] and c.execute("SELECT 1 FROM utilisateurs WHERE matricule=? AND id<>?", (d["matricule"], uid or 0)).fetchone():
        raise ValueError("Ce matricule professionnel est déjà utilisé.")
    return d


@route("POST", "/enseignants/nouveau", ADMIN)
def enseignant_creer(req):
    photo_nom = None
    try:
        with sm_db.db() as c:
            d = lire_utilisateur(req, c)
            mdp = req.form.get("mdp", "").strip()
            genere = not mdp
            if genere:
                mdp = sm_db.mdp_temporaire()
            else:
                e = sm_db.erreur_mdp(mdp)
                if e:
                    raise ValueError(e)
            if "photo" in req.fichiers:
                photo_nom = sm_db.enregistrer_photo(req.fichiers["photo"][1], "ens")
            uid = sm_db.creer_utilisateur(c, d["identifiant"], mdp, "enseignant", d["nom"], d["prenom"], a_changer=1,
                                          matricule=d["matricule"] or None, telephone=d["telephone"], email=d["email"],
                                          fonction=d["fonction"], specialite=d["specialite"], photo=photo_nom)
            sm_db.historiser(c, req.user, "Création d'un compte enseignant", f"utilisateur:{uid}", d["identifiant"])
    except (ValueError, sqlite3.IntegrityError) as e:
        if photo_nom:
            sm_db.supprimer_photo(photo_nom)
        return redirect("/enseignants/nouveau", flash=("err", str(e)))
    return page(req, "Compte créé", f'<div class="card"><h2>Compte enseignant créé</h2><p>Identifiant : <b>{h(d["identifiant"])}</b></p>'
                f'<p>Mot de passe temporaire : <b style="font-size:20px">{h(mdp)}</b></p><p>Communiquez-le à l\'enseignant : '
                f'il devra le changer à sa première connexion. Ce mot de passe ne sera plus affiché.</p>'
                f'<a class="btn" href="/enseignants/{uid}">Ouvrir la fiche</a></div>', "/enseignants")


@route("GET", r"/enseignants/(\d+)", ADMIN)
def enseignant_fiche(req, uid):
    uid = int(uid)
    with sm_db.db() as c:
        u = c.execute("SELECT * FROM utilisateurs WHERE id=? AND role='enseignant'", (uid,)).fetchone()
        if not u:
            return erreur(req, 404, "Enseignant introuvable.")
        aff = c.execute("""SELECT m.id, m.code, m.nom, f.nom AS filiere, n.nom AS niveau, a.responsable
                           FROM affectations a JOIN matieres m ON m.id=a.matiere_id JOIN filieres f ON f.id=m.filiere_id
                           JOIN niveaux n ON n.id=m.niveau_id WHERE a.enseignant_id=? ORDER BY f.nom, n.ordre, m.code""",
                        (uid,)).fetchall()
    kv = "".join(f"<dt>{h(k)}</dt><dd>{h(v or '-')}</dd>" for k, v in (
        ("Identifiant", u["identifiant"]), ("Matricule", u["matricule"]), ("Téléphone", u["telephone"]),
        ("E-mail", u["email"]), ("Fonction", u["fonction"]), ("Spécialité", u["specialite"]),
        ("Compte", "Actif" if u["actif"] else "Désactivé")))
    t = table(["Matière", "Filière", "Niveau", "Rôle"], [[f'<a href="/matieres/{m["id"]}/modifier">{h(m["code"])} - {h(m["nom"])}</a>',
                                                         h(m["filiere"]), h(m["niveau"]), "Responsable" if m["responsable"] else "Intervenant"] for m in aff],
              vide="Aucune matière affectée. Affectez-la depuis la page Matières.")
    corps = (f'<div class="barre"><a class="btn" href="/enseignants/{uid}/modifier">Modifier</a>'
             + bouton_post(req, f"/utilisateurs/{uid}/mdp", "Réinitialiser le mot de passe", "btn btn-gris", "Générer un nouveau mot de passe temporaire ?")
             + bouton_post(req, f"/utilisateurs/{uid}/statut", "Désactiver le compte" if u["actif"] else "Réactiver le compte",
                           "btn btn-gris", None, {"retour": f"/enseignants/{uid}"})
             + f'</div><div class="card"><div class="cols2"><dl class="kv">{kv}</dl><div>{img(u["photo"], "photo-gd")}</div></div></div>'
               f'<div class="card"><h2>Affectations</h2>{t}</div>')
    return page(req, f'{u["nom"]} {u["prenom"]}', corps, "/enseignants")


@route("GET", r"/enseignants/(\d+)/modifier", ADMIN)
def enseignant_modifier(req, uid):
    with sm_db.db() as c:
        u = c.execute("SELECT * FROM utilisateurs WHERE id=? AND role='enseignant'", (int(uid),)).fetchone()
    if not u:
        return erreur(req, 404, "Enseignant introuvable.")
    corps = (f'<div class="card"><h2>Modifier {h(u["nom"])}</h2><form method="post" action="/enseignants/{uid}/modifier" '
             f'enctype="multipart/form-data">{csrf(req)}{champs_utilisateur(dict(u), False)}<br><button class="btn">Enregistrer</button> '
             f'<a class="btn btn-gris" href="/enseignants/{uid}">Annuler</a></form></div>')
    return page(req, "Modifier un enseignant", corps, "/enseignants")


@route("POST", r"/enseignants/(\d+)/modifier", ADMIN)
def enseignant_maj(req, uid):
    uid = int(uid)
    nouvelle = None
    try:
        with sm_db.db() as c:
            u = c.execute("SELECT * FROM utilisateurs WHERE id=? AND role='enseignant'", (uid,)).fetchone()
            if not u:
                return erreur(req, 404, "Enseignant introuvable.")
            d = lire_utilisateur(req, c, uid)
            photo_nom = u["photo"]
            if "photo" in req.fichiers:
                nouvelle = photo_nom = sm_db.enregistrer_photo(req.fichiers["photo"][1], "ens")
            c.execute("""UPDATE utilisateurs SET nom=?, prenom=?, identifiant=?, matricule=?, telephone=?, email=?, fonction=?,
                         specialite=?, photo=? WHERE id=?""", (d["nom"], d["prenom"], d["identifiant"], d["matricule"] or None,
                                                              d["telephone"], d["email"], d["fonction"], d["specialite"], photo_nom, uid))
            mdp = req.form.get("mdp", "").strip()
            if mdp:
                e = sm_db.erreur_mdp(mdp)
                if e:
                    raise ValueError(e)
                c.execute("UPDATE utilisateurs SET mdp=?, mdp_a_changer=1 WHERE id=?", (sm_db.hacher(mdp), uid))
                c.execute("DELETE FROM sessions WHERE utilisateur_id=?", (uid,))
            sm_db.historiser(c, req.user, "Modification d'un compte enseignant", f"utilisateur:{uid}", d["identifiant"])
        if nouvelle and u["photo"]:
            sm_db.supprimer_photo(u["photo"])
        return redirect(f"/enseignants/{uid}", flash=("ok", "Fiche mise à jour."))
    except (ValueError, sqlite3.IntegrityError) as e:
        if nouvelle:
            sm_db.supprimer_photo(nouvelle)
        return redirect(f"/enseignants/{uid}/modifier", flash=("err", str(e)))


@route("POST", r"/utilisateurs/(\d+)/mdp", ADMIN)
def utilisateur_mdp(req, uid):
    uid = int(uid)
    with sm_db.db() as c:
        u = c.execute("SELECT * FROM utilisateurs WHERE id=?", (uid,)).fetchone()
        if not u:
            return erreur(req, 404, "Compte introuvable.")
        if uid == req.user["id"]:
            return redirect("/comptes", flash=("err", "Utilisez « Mon compte » pour changer votre propre mot de passe."))
        mdp = sm_db.mdp_temporaire()
        c.execute("UPDATE utilisateurs SET mdp=?, mdp_a_changer=1 WHERE id=?", (sm_db.hacher(mdp), uid))
        c.execute("DELETE FROM sessions WHERE utilisateur_id=?", (uid,))
        sm_db.historiser(c, req.user, "Réinitialisation d'un mot de passe", f"utilisateur:{uid}", u["identifiant"])
    return page(req, "Mot de passe réinitialisé", f'<div class="card"><h2>Mot de passe réinitialisé</h2><p>Compte : <b>{h(u["identifiant"])}</b></p>'
                f'<p>Mot de passe temporaire : <b style="font-size:20px">{h(mdp)}</b></p><p>Il devra être changé à la prochaine connexion. '
                f'Ce mot de passe ne sera plus affiché.</p><a class="btn" href="/comptes">Retour aux comptes</a></div>', "/comptes")


@route("POST", r"/utilisateurs/(\d+)/statut", ADMIN)
def utilisateur_statut(req, uid):
    uid = int(uid)
    retour = req.f("retour") if req.f("retour").startswith("/") else "/comptes"
    with sm_db.db() as c:
        u = c.execute("SELECT * FROM utilisateurs WHERE id=?", (uid,)).fetchone()
        if not u:
            return erreur(req, 404, "Compte introuvable.")
        if uid == req.user["id"]:
            return redirect(retour, flash=("err", "Vous ne pouvez pas désactiver votre propre compte."))
        nouveau = 0 if u["actif"] else 1
        if u["role"] == "admin" and not nouveau and c.execute(
                "SELECT COUNT(*) FROM utilisateurs WHERE role='admin' AND actif=1").fetchone()[0] <= 1:
            return redirect(retour, flash=("err", "Il doit rester au moins un administrateur actif."))
        c.execute("UPDATE utilisateurs SET actif=? WHERE id=?", (nouveau, uid))
        if not nouveau:
            c.execute("DELETE FROM sessions WHERE utilisateur_id=?", (uid,))
        sm_db.historiser(c, req.user, "Compte activé" if nouveau else "Compte désactivé", f"utilisateur:{uid}", u["identifiant"])
    return redirect(retour, flash=("ok", "Compte mis à jour."))


@route("GET", "/comptes", ADMIN)
def comptes(req):
    with sm_db.db() as c:
        rows = c.execute("SELECT * FROM utilisateurs ORDER BY role, nom").fetchall()
    lignes = []
    for u in rows:
        act = ""
        if u["id"] != req.user["id"]:
            act = (bouton_post(req, f"/utilisateurs/{u['id']}/mdp", "Réinitialiser mdp", "btn btn-sm btn-gris", "Générer un mot de passe temporaire ?")
                   + bouton_post(req, f"/utilisateurs/{u['id']}/statut", "Désactiver" if u["actif"] else "Réactiver", "btn btn-sm btn-gris"))
        lignes.append([h(sm_db.nom_complet(u)), h(u["identifiant"]), badge(u["titre"] or "Enseignant", "info"),
                       badge("Actif", "ok") if u["actif"] else badge("Désactivé", "bad"), act])
    return page(req, "Comptes utilisateurs", '<div class="card">' + table(["Nom", "Identifiant", "Profil", "Compte", "Actions"], lignes) + '</div>', "/comptes")


# ================================================================ filières et niveaux
@route("GET", "/filieres", ADMIN)
def filieres_liste(req):
    with sm_db.db() as c:
        a = sm_db.annee_active(c)
        rows = c.execute("""SELECT f.*, (SELECT COUNT(*) FROM inscriptions i WHERE i.filiere_id=f.id AND i.annee_id=?) AS nb_etu,
                            (SELECT COUNT(*) FROM matieres m WHERE m.filiere_id=f.id AND m.actif=1) AS nb_mat
                            FROM filieres f ORDER BY nom""", (a["id"],)).fetchall()
    lignes = []
    for f in rows:
        lignes.append([h(f["code"] or ""), h(f["nom"]), f'<a href="/etudiants?filiere={f["id"]}">{f["nb_etu"]}</a>', f["nb_mat"],
                       badge("Active", "ok") if f["actif"] else badge("Désactivée", "bad"),
                       f'<a class="btn btn-sm" href="/filieres/{f["id"]}/modifier">Modifier</a>'
                       + bouton_post(req, f"/filieres/{f['id']}/statut", "Désactiver" if f["actif"] else "Activer", "btn btn-sm btn-gris")
                       + bouton_post(req, f"/filieres/{f['id']}/supprimer", "Supprimer", "btn btn-sm btn-rouge", "Supprimer cette filière ?")])
    ajout = (f'<div class="card"><h2>Ajouter une filière</h2><form method="post" action="/filieres/ajouter" class="barre">{csrf(req)}'
             f'{champ("code", "Code")}{champ("nom", "Nom de la filière", requis=True)}<button class="btn">Ajouter</button></form></div>')
    return page(req, "Filières", ajout + '<div class="card">' + table(["Code", "Filière", f"Étudiants ({a['libelle']})", "Matières", "État", "Actions"], lignes,
                                                                 ["", "", "c", "c", "c", ""]) + '</div>', "/filieres")


@route("POST", "/filieres/ajouter", ADMIN)
def filiere_ajouter(req):
    if not req.f("nom"):
        return redirect("/filieres", flash=("err", "Le nom est obligatoire."))
    try:
        with sm_db.db() as c:
            c.execute("INSERT INTO filieres(code, nom) VALUES(?,?)", (req.f("code"), req.f("nom")))
            sm_db.historiser(c, req.user, "Création d'une filière", "filiere", req.f("nom"))
        return redirect("/filieres", flash=("ok", "Filière ajoutée."))
    except sqlite3.IntegrityError:
        return redirect("/filieres", flash=("err", "Cette filière existe déjà."))


@route("GET", r"/filieres/(\d+)/modifier", ADMIN)
def filiere_modifier(req, fid):
    with sm_db.db() as c:
        f = c.execute("SELECT * FROM filieres WHERE id=?", (int(fid),)).fetchone()
    if not f:
        return erreur(req, 404, "Filière introuvable.")
    corps = (f'<div class="card"><h2>Modifier la filière</h2><form method="post" action="/filieres/{fid}/modifier" class="barre">{csrf(req)}'
             f'{champ("code", "Code", f["code"])}{champ("nom", "Nom", f["nom"], requis=True)}<button class="btn">Enregistrer</button></form></div>')
    return page(req, "Modifier une filière", corps, "/filieres")


@route("POST", r"/filieres/(\d+)/modifier", ADMIN)
def filiere_maj(req, fid):
    try:
        with sm_db.db() as c:
            c.execute("UPDATE filieres SET code=?, nom=? WHERE id=?", (req.f("code"), req.f("nom"), int(fid)))
            sm_db.historiser(c, req.user, "Modification d'une filière", f"filiere:{fid}", req.f("nom"))
        return redirect("/filieres", flash=("ok", "Filière modifiée."))
    except sqlite3.IntegrityError:
        return redirect(f"/filieres/{fid}/modifier", flash=("err", "Ce nom existe déjà."))


@route("POST", r"/filieres/(\d+)/statut", ADMIN)
def filiere_statut(req, fid):
    with sm_db.db() as c:
        c.execute("UPDATE filieres SET actif=1-actif WHERE id=?", (int(fid),))
        sm_db.historiser(c, req.user, "Changement d'état d'une filière", f"filiere:{fid}")
    return redirect("/filieres", flash=("ok", "État modifié."))


@route("POST", r"/filieres/(\d+)/supprimer", ADMIN)
def filiere_supprimer(req, fid):
    try:
        with sm_db.db() as c:
            c.execute("DELETE FROM filieres WHERE id=?", (int(fid),))
            sm_db.historiser(c, req.user, "Suppression d'une filière", f"filiere:{fid}")
        return redirect("/filieres", flash=("ok", "Filière supprimée."))
    except sqlite3.IntegrityError:
        return redirect("/filieres", flash=("err", "Suppression impossible : la filière est utilisée (désactivez-la)."))


@route("GET", "/niveaux", ADMIN)
def niveaux_liste(req):
    with sm_db.db() as c:
        a = sm_db.annee_active(c)
        rows = c.execute("""SELECT n.*, (SELECT COUNT(*) FROM inscriptions i WHERE i.niveau_id=n.id AND i.annee_id=?) AS nb
                            FROM niveaux n ORDER BY ordre""", (a["id"],)).fetchall()
    lignes = [[h(n["nom"]), n["ordre"], n["nb"], f'<a class="btn btn-sm" href="/niveaux/{n["id"]}/modifier">Modifier</a>'
               + bouton_post(req, f"/niveaux/{n['id']}/supprimer", "Supprimer", "btn btn-sm btn-rouge", "Supprimer ce niveau ?")] for n in rows]
    ajout = (f'<div class="card"><h2>Ajouter un niveau</h2><form method="post" action="/niveaux/ajouter" class="barre">{csrf(req)}'
             f'{champ("nom", "Nom du niveau", requis=True)}{champ("ordre", "Ordre", len(rows) + 1, type="number")}'
             f'<button class="btn">Ajouter</button></form></div>')
    return page(req, "Niveaux", ajout + '<div class="card">' + table(["Niveau", "Ordre", f"Étudiants ({a['libelle']})", "Actions"], lignes, ["", "c", "c", ""]) + '</div>', "/niveaux")


@route("POST", "/niveaux/ajouter", ADMIN)
def niveau_ajouter(req):
    try:
        with sm_db.db() as c:
            c.execute("INSERT INTO niveaux(nom, ordre) VALUES(?,?)", (req.f("nom"), req.entier(req.form, "ordre") or 99))
            sm_db.historiser(c, req.user, "Création d'un niveau", "niveau", req.f("nom"))
        return redirect("/niveaux", flash=("ok", "Niveau ajouté."))
    except sqlite3.IntegrityError:
        return redirect("/niveaux", flash=("err", "Ce niveau existe déjà."))


@route("GET", r"/niveaux/(\d+)/modifier", ADMIN)
def niveau_modifier(req, nid):
    with sm_db.db() as c:
        n = c.execute("SELECT * FROM niveaux WHERE id=?", (int(nid),)).fetchone()
    if not n:
        return erreur(req, 404, "Niveau introuvable.")
    corps = (f'<div class="card"><h2>Modifier le niveau</h2><form method="post" action="/niveaux/{nid}/modifier" class="barre">{csrf(req)}'
             f'{champ("nom", "Nom", n["nom"], requis=True)}{champ("ordre", "Ordre", n["ordre"], type="number")}<button class="btn">Enregistrer</button></form></div>')
    return page(req, "Modifier un niveau", corps, "/niveaux")


@route("POST", r"/niveaux/(\d+)/modifier", ADMIN)
def niveau_maj(req, nid):
    try:
        with sm_db.db() as c:
            c.execute("UPDATE niveaux SET nom=?, ordre=? WHERE id=?", (req.f("nom"), req.entier(req.form, "ordre") or 99, int(nid)))
            sm_db.historiser(c, req.user, "Modification d'un niveau", f"niveau:{nid}", req.f("nom"))
        return redirect("/niveaux", flash=("ok", "Niveau modifié."))
    except sqlite3.IntegrityError:
        return redirect(f"/niveaux/{nid}/modifier", flash=("err", "Ce nom existe déjà."))


@route("POST", r"/niveaux/(\d+)/supprimer", ADMIN)
def niveau_supprimer(req, nid):
    try:
        with sm_db.db() as c:
            c.execute("DELETE FROM niveaux WHERE id=?", (int(nid),))
            sm_db.historiser(c, req.user, "Suppression d'un niveau", f"niveau:{nid}")
        return redirect("/niveaux", flash=("ok", "Niveau supprimé."))
    except sqlite3.IntegrityError:
        return redirect("/niveaux", flash=("err", "Suppression impossible : le niveau est utilisé."))


# ================================================================ matières
@route("GET", "/matieres", ADMIN)
def matieres_liste(req):
    fid, nid = req.entier(req.query, "filiere"), req.entier(req.query, "niveau")
    with sm_db.db() as c:
        L = listes(c)
        where, args = ["1=1"], []
        if fid:
            where.append("m.filiere_id=?"); args.append(fid)
        if nid:
            where.append("m.niveau_id=?"); args.append(nid)
        rows = c.execute(f"""SELECT m.*, f.nom AS filiere, n.nom AS niveau,
              (SELECT GROUP_CONCAT(u.nom || ' ' || u.prenom || CASE WHEN a.responsable THEN ' (resp.)' ELSE '' END, ', ')
               FROM affectations a JOIN utilisateurs u ON u.id=a.enseignant_id WHERE a.matiere_id=m.id) AS ens
              FROM matieres m JOIN filieres f ON f.id=m.filiere_id JOIN niveaux n ON n.id=m.niveau_id
              WHERE {' AND '.join(where)} ORDER BY f.nom, n.ordre, m.code""", args).fetchall()
    lignes = [[h(m["code"]), h(m["nom"]), f'{m["coef"]:g}', h(m["filiere"]), h(m["niveau"]), h(m["ens"] or "-"),
               badge("Active", "ok") if m["actif"] else badge("Désactivée", "bad"),
               f'<a class="btn btn-sm" href="/matieres/{m["id"]}/modifier">Modifier</a>'] for m in rows]
    filtres = (f'<form method="get" class="barre">{champ("filiere", "Filière", req.q("filiere"), options=opts(L["filieres"], vide="Toutes"))}'
               f'{champ("niveau", "Niveau", req.q("niveau"), options=opts(L["niveaux"], vide="Tous"))}<button class="btn btn-bleu">Filtrer</button></form>')
    corps = ('<div class="barre"><a class="btn" href="/matieres/nouveau">+ Ajouter une matière</a></div><div class="card">' + filtres
             + table(["Code", "Matière", "Coef.", "Filière", "Niveau", "Enseignant(s)", "État", ""], lignes, ["", "", "c", "", "", "", "c", ""]) + '</div>')
    return page(req, "Matières", corps, "/matieres")


def form_matiere(req, mid=None):
    with sm_db.db() as c:
        L = listes(c)
        ens = c.execute("SELECT id, nom, prenom, identifiant FROM utilisateurs WHERE role='enseignant' AND actif=1 ORDER BY nom").fetchall()
        v, coches, resp = {"actif": 1}, set(), ""
        if mid:
            m = c.execute("SELECT * FROM matieres WHERE id=?", (mid,)).fetchone()
            if not m:
                return None
            v = dict(m)
            for a in c.execute("SELECT * FROM affectations WHERE matiere_id=?", (mid,)):
                coches.add(a["enseignant_id"])
                if a["responsable"]:
                    resp = a["enseignant_id"]
    cases = "".join(f'<label style="display:block"><input type="checkbox" name="ens" value="{u["id"]}"{" checked" if u["id"] in coches else ""}> '
                    f'{h(u["nom"])} {h(u["prenom"])} <small>({h(u["identifiant"])})</small></label>' for u in ens) or "<p>Aucun enseignant actif.</p>"
    corps = (f'<div class="card"><h2>{"Modifier la matière" if mid else "Nouvelle matière"}</h2>'
             f'<form method="post" action="{"/matieres/%d/modifier" % mid if mid else "/matieres/nouveau"}">{csrf(req)}<div class="form-grid">'
             f'{champ("code", "Code de la matière", v.get("code"), requis=True)}{champ("nom", "Nom de la matière", v.get("nom"), requis=True)}'
             f'{champ("filiere", "Filière", v.get("filiere_id"), options=opts(L["filieres"]), requis=True)}'
             f'{champ("niveau", "Niveau", v.get("niveau_id"), options=opts(L["niveaux"]), requis=True)}'
             f'{champ("coef", "Coefficient", v.get("coef"), type="number", requis=True, extra="step=0.5 min=0.5")}'
             f'{champ("actif", "État", v.get("actif"), options=[(1, "Active"), (0, "Désactivée")])}</div>'
             f'<h3 style="color:#0B1F4B">Enseignants affectés</h3>{cases}'
             f'<div class="champ" style="max-width:340px;margin-top:10px"><label>Enseignant responsable</label><select name="resp">'
             f'<option value="">(aucun)</option>'
             + "".join(f'<option value="{u["id"]}"{" selected" if u["id"] == resp else ""}>{h(u["nom"])} {h(u["prenom"])}</option>' for u in ens)
             + f'</select></div><br><button class="btn">Enregistrer</button> <a class="btn btn-gris" href="/matieres">Annuler</a></form></div>')
    if mid:
        corps += ('<div class="card">' + bouton_post(req, f"/matieres/{mid}/supprimer", "Supprimer la matière", "btn btn-rouge",
                                                       "Supprimer cette matière ? (impossible si des notes existent)") + '</div>')
    return corps


@route("GET", "/matieres/nouveau", ADMIN)
def matiere_nouvelle(req):
    return page(req, "Nouvelle matière", form_matiere(req), "/matieres")


@route("GET", r"/matieres/(\d+)/modifier", ADMIN)
def matiere_modifier(req, mid):
    corps = form_matiere(req, int(mid))
    return page(req, "Modifier une matière", corps, "/matieres") if corps else erreur(req, 404, "Matière introuvable.")


def enregistrer_matiere(req, mid=None):
    try:
        code, nom = req.f("code"), req.f("nom")
        f, n = req.entier(req.form, "filiere"), req.entier(req.form, "niveau")
        try:
            coef = float(req.f("coef").replace(",", "."))
        except ValueError:
            raise ValueError("Le coefficient doit être un nombre.")
        if not code or not nom or not f or not n:
            raise ValueError("Code, nom, filière et niveau sont obligatoires.")
        if coef <= 0:
            raise ValueError("Le coefficient doit être supérieur à 0.")
        ens = [int(x) for x in req.multi.get("ens", []) if x.isdigit()]
        resp = req.entier(req.form, "resp")
        if resp and resp not in ens:
            ens.append(resp)
        with sm_db.db() as c:
            actif = 1 if req.f("actif", "1") == "1" else 0
            if mid:
                c.execute("UPDATE matieres SET code=?, nom=?, filiere_id=?, niveau_id=?, coef=?, actif=? WHERE id=?",
                          (code, nom, f, n, coef, actif, mid))
            else:
                mid = c.execute("INSERT INTO matieres(code, nom, filiere_id, niveau_id, coef, actif) VALUES(?,?,?,?,?,?)",
                                (code, nom, f, n, coef, actif)).lastrowid
            c.execute("DELETE FROM affectations WHERE matiere_id=?", (mid,))
            for e in ens:
                c.execute("INSERT INTO affectations(matiere_id, enseignant_id, responsable) VALUES(?,?,?)", (mid, e, 1 if e == resp else 0))
            sm_db.historiser(c, req.user, "Enregistrement d'une matière", f"matiere:{mid}", f"{code} {nom} (coef {coef:g}), {len(ens)} enseignant(s)")
        return redirect("/matieres", flash=("ok", "Matière enregistrée."))
    except (ValueError, sqlite3.IntegrityError) as e:
        msg = "Code ou nom déjà utilisé pour cette filière et ce niveau." if isinstance(e, sqlite3.IntegrityError) else str(e)
        return redirect(f"/matieres/{mid}/modifier" if mid else "/matieres/nouveau", flash=("err", msg))


@route("POST", "/matieres/nouveau", ADMIN)
def matiere_creer(req):
    return enregistrer_matiere(req)


@route("POST", r"/matieres/(\d+)/modifier", ADMIN)
def matiere_maj(req, mid):
    return enregistrer_matiere(req, int(mid))


@route("POST", r"/matieres/(\d+)/supprimer", ADMIN)
def matiere_supprimer(req, mid):
    mid = int(mid)
    with sm_db.db() as c:
        if c.execute("SELECT 1 FROM notes WHERE matiere_id=? LIMIT 1", (mid,)).fetchone():
            return redirect(f"/matieres/{mid}/modifier", flash=("err", "Suppression impossible : des notes existent. Désactivez la matière."))
        c.execute("DELETE FROM matieres WHERE id=?", (mid,))
        sm_db.historiser(c, req.user, "Suppression d'une matière", f"matiere:{mid}")
    return redirect("/matieres", flash=("ok", "Matière supprimée."))


# ================================================================ années et semestres
@route("GET", "/annees", ADMIN)
def annees_page(req):
    with sm_db.db() as c:
        annees = c.execute("SELECT * FROM annees ORDER BY libelle DESC").fetchall()
        blocs = ""
        nxt = f"{int(annees[0]['libelle'][:4]) + 1}-{int(annees[0]['libelle'][5:]) + 1}" if annees else "2026-2027"
        for a in annees:
            sem = c.execute("SELECT * FROM semestres WHERE annee_id=? ORDER BY numero", (a["id"],)).fetchall()
            lignes = []
            for s in sem:
                lignes.append([f'Semestre {s["numero"]}', f'<form method="post" action="/semestres/{s["id"]}/modifier" class="barre">{csrf(req)}'
                               f'{champ("statut", "État", s["statut"], options=[("ferme", "Fermé"), ("ouvert", "Ouvert à la saisie"), ("cloture", "Clôturé")])}'
                               f'{champ("saisie_debut", "Saisie du", s["saisie_debut"], type="date")}{champ("saisie_fin", "au", s["saisie_fin"], type="date")}'
                               f'<button class="btn btn-sm btn-bleu">Enregistrer</button></form>'])
            act = badge("Année active", "ok") if a["active"] else bouton_post(req, f"/annees/{a['id']}/activer", "Définir comme active", "btn btn-sm")
            blocs += f'<div class="card"><h2>Année académique {h(a["libelle"])} &nbsp; {act}</h2>{table(["Semestre", "Ouverture et période de saisie"], lignes)}</div>'
    ajout = (f'<div class="card"><h2>Nouvelle année académique</h2><form method="post" action="/annees/ajouter" class="barre">{csrf(req)}'
             f'{champ("libelle", "Libellé (ex. 2027-2028)", nxt, requis=True, extra="pattern=[0-9]{4}-[0-9]{4}")}<button class="btn">Créer</button></form>'
             f'<small>Deux semestres sont créés. Les résultats des années précédentes restent consultables.</small></div>')
    return page(req, "Années et semestres", ajout + blocs, "/annees")


@route("POST", "/annees/ajouter", ADMIN)
def annee_ajouter(req):
    lib = req.f("libelle")
    if not re.fullmatch(r"\d{4}-\d{4}", lib):
        return redirect("/annees", flash=("err", "Format attendu : 2027-2028."))
    try:
        with sm_db.db() as c:
            sm_db.creer_annee(c, lib)
            sm_db.historiser(c, req.user, "Création d'une année académique", "annee", lib)
        return redirect("/annees", flash=("ok", "Année créée."))
    except sqlite3.IntegrityError:
        return redirect("/annees", flash=("err", "Cette année existe déjà."))


@route("POST", r"/annees/(\d+)/activer", ADMIN)
def annee_activer(req, aid):
    with sm_db.db() as c:
        c.execute("UPDATE annees SET active=0")
        c.execute("UPDATE annees SET active=1 WHERE id=?", (int(aid),))
        sm_db.historiser(c, req.user, "Changement d'année active", f"annee:{aid}")
    return redirect("/annees", flash=("ok", "Année active modifiée."))


@route("POST", r"/semestres/(\d+)/modifier", ADMIN)
def semestre_maj(req, sid):
    st = req.f("statut")
    if st not in ("ferme", "ouvert", "cloture"):
        raise PermissionError("État invalide.")
    try:
        d, f = date_iso(req.f("saisie_debut")), date_iso(req.f("saisie_fin"))
    except ValueError as e:
        return redirect("/annees", flash=("err", str(e)))
    if d and f and d > f:
        return redirect("/annees", flash=("err", "La date de début doit précéder la date de fin."))
    with sm_db.db() as c:
        s = c.execute("SELECT s.*, a.libelle FROM semestres s JOIN annees a ON a.id=s.annee_id WHERE s.id=?", (int(sid),)).fetchone()
        if not s:
            return erreur(req, 404, "Semestre introuvable.")
        c.execute("UPDATE semestres SET statut=?, saisie_debut=?, saisie_fin=? WHERE id=?", (st, d or None, f or None, int(sid)))
        action = "Clôture d'un semestre" if st == "cloture" and s["statut"] != "cloture" else "Modification d'un semestre"
        sm_db.historiser(c, req.user, action, f"semestre:{sid}", f"{s['libelle']} S{s['numero']} : {s['statut']} -> {st}, saisie {d or '-'} / {f or '-'}")
        msg = "Semestre mis à jour."
        if st == "cloture":
            nv = c.execute("""SELECT COUNT(*) FROM matieres m WHERE m.actif=1 AND EXISTS (SELECT 1 FROM inscriptions i WHERE i.annee_id=? AND
                              i.filiere_id=m.filiere_id AND i.niveau_id=m.niveau_id) AND NOT EXISTS (SELECT 1 FROM saisies z WHERE
                              z.annee_id=? AND z.semestre=? AND z.matiere_id=m.id AND z.statut='valide')""", (s["annee_id"], s["annee_id"], s["numero"])).fetchone()[0]
            if nv:
                msg = f"Semestre clôturé. Attention : {nv} matière(s) ne sont pas encore validées."
    return redirect("/annees", flash=("ok", msg))


# ================================================================ notes : suivi, saisie, validation
@route("GET", "/notes", ADMIN)
def notes_suivi(req):
    with sm_db.db() as c:
        a = annee_choisie(c, req)
        sem = int(req.q("semestre")) if req.q("semestre") in ("1", "2") else sm_calc.semestre_courant(c, a["id"])
        L = listes(c)
        lots = sm_calc.lots_annee(c, a["id"], sem)
    st, fid, nid = req.q("statut"), req.entier(req.query, "filiere"), req.entier(req.query, "niveau")
    lignes = []
    for r in lots:
        if r["effectif"] == 0 or (fid and r["filiere_id"] != fid) or (nid and r["niveau_id"] != nid):
            continue
        s = r["lot_statut"] or "non"
        if st and ((st == "non" and r["lot_statut"]) or (st != "non" and s != st)):
            continue
        lignes.append([h(f'{r["code"]} - {r["matiere"]}'), h(r["filiere"]), h(r["niveau"]), h(r["enseignants"] or "-"),
                       f'{r["saisies"]} / {r["effectif"]}', badge_lot(r["lot_statut"]),
                       f'<a class="btn btn-sm" href="/notes/{r["matiere_id"]}/{sem}?annee={a["id"]}">Consulter</a>'])
    filtres = (f'<form method="get" class="barre">{champ("annee", "Année", a["id"], options=opts(L["annees"], "id", "libelle"))}'
               f'{champ("semestre", "Semestre", sem, options=[(1, "Semestre 1"), (2, "Semestre 2")])}'
               f'{champ("filiere", "Filière", req.q("filiere"), options=opts(L["filieres"], vide="Toutes"))}'
               f'{champ("niveau", "Niveau", req.q("niveau"), options=opts(L["niveaux"], vide="Tous"))}'
               f'{champ("statut", "État", st, options=[("", "Tous"), ("non", "Non commencé"), ("brouillon", "Brouillon"), ("soumis", "Soumis"), ("correction", "Correction demandée"), ("valide", "Validé")])}'
               f'<button class="btn btn-bleu">Filtrer</button></form>')
    return page(req, "Notes et validation", f'<div class="card">{filtres}{table(["Matière", "Filière", "Niveau", "Enseignant(s)", "Notes saisies", "État", ""], lignes, ["", "", "", "", "c", "c", ""], "Aucune matière pour ces critères.")}</div>', "/notes")


def contexte_lot(c, req, mid, sem):
    a = annee_choisie(c, req)
    m = c.execute("""SELECT m.*, f.nom AS filiere, n.nom AS niveau FROM matieres m JOIN filieres f ON f.id=m.filiere_id
                     JOIN niveaux n ON n.id=m.niveau_id WHERE m.id=?""", (mid,)).fetchone()
    return a, m


def grille(req, mode, lignes, p, nom_f=None):
    params = json.dumps({"tpe": p["tpe"], "cc": p["cc"], "examen": p["examen"], "abs": p["regle_absence"],
                         "man": p["regle_manquante"], "arr": p["arrondi"]})
    rows = []
    for i, e in enumerate(lignes, start=1):
        cells = ""
        for k, _ in sm_calc.COMPOSANTES:
            val = "ABS" if e["abs_" + k] else ("" if e[k] is None else f"{e[k]:g}")
            if mode == "saisie" or (mode == "corriger" and val != ""):
                cells += (f'<td class="c"><input class="note-in" data-col="{k}" name="n_{e["ins_id"]}_{k}" value="{h(val)}" '
                          f'inputmode="decimal" autocomplete="off" aria-label="{k}"></td>')
            else:
                cells += f'<td class="c">{h(val or "-")}</td>'
        moy = sm_calc.moyenne_matiere(e, p)
        rows.append(f'<tr><td class="c">{i}</td><td>{h(e["nom"])} {h(e["prenom"])}<br><small>{h(e["matricule"])}</small></td>'
                    f'{cells}<td class="c moy">{sm_calc.f2(moy)}</td></tr>')
    entetes = "".join(f'<th class="c">{l} /20<br><small>pondération {p[k]:g} %</small></th>' for k, l in sm_calc.COMPOSANTES)
    tab = (f'<div class="table-wrap"><table class="t grille-notes"><thead><tr><th class="c">N°</th><th>Étudiant</th>{entetes}'
           f'<th class="c">Moyenne</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')
    return params, tab


@route("GET", r"/notes/(\d+)/([12])")
def notes_page(req, mid, sem):
    mid, sem = int(mid), int(sem)
    with sm_db.db() as c:
        a, m = contexte_lot(c, req, mid, sem)
        if not m:
            return erreur(req, 404, "Matière introuvable.")
        mode, msg = sm_calc.mode_saisie(c, req.user, mid, a["id"], sem)
        lt = sm_calc.lot(c, a["id"], sem, mid)
        lignes = sm_calc.etudiants_lot(c, mid, a["id"], sem)
        p = sm_calc.lire_params(c)
        hist = c.execute("SELECT * FROM historique WHERE entite=? ORDER BY id DESC LIMIT 15", (f"lot:{a['id']}:{sem}:{mid}",)).fetchall()
    adm = req.user["role"] == "admin"
    statut = lt["statut"] if lt else None
    entete = (f'<div class="card"><h2>{h(m["code"])} - {h(m["nom"])}</h2><p>{h(m["filiere"])} / {h(m["niveau"])} - Semestre {sem} - '
              f'Année {h(a["libelle"])} - coefficient {m["coef"]:g} &nbsp; {badge_lot(statut)}</p>')
    if lt and lt["statut"] == "correction" and lt["commentaire"]:
        entete += f'<div class="alerte"><b>Correction demandée par la direction :</b> {h(lt["commentaire"])}</div>'
    if msg:
        entete += f'<div class="alerte">{h(msg)}</div>'
    entete += "</div>"
    base_url = f"/notes/{mid}/{sem}"
    q = f"?annee={a['id']}"
    if not lignes:
        return page(req, "Notes", entete + '<div class="card"><p>Aucun étudiant inscrit dans cette classe pour cette année.</p></div>', "/notes")
    if mode == "saisie":
        params, tab = grille(req, "saisie", lignes, p)
        corps = (entete + f'<div class="card"><form method="post" action="{base_url}/enregistrer{q}" data-grille data-params=\'{h(params)}\'>{csrf(req)}'
                 f'{tab}<p><small>Saisissez une note de 0 à 20, ou ABS en cas d\'absence. Entrée = étudiant suivant. '
                 f'Le calcul affiché est un aperçu.</small></p><button class="btn" name="action" value="brouillon">Enregistrer le brouillon</button> '
                 f'<button class="btn btn-vert" name="action" value="soumettre" data-confirm="Soumettre ces notes à la direction ? '
                 f'Vous ne pourrez plus les modifier sans accord de la direction.">Soumettre à la direction</button></form></div>')
    else:
        _, tab = grille(req, "lecture", lignes, p)
        corps = entete + f'<div class="card">{tab}</div>'
        if adm:
            actions = ""
            if statut == "soumis":
                actions += bouton_post(req, f"{base_url}/valider{q}", "Valider les notes", "btn btn-vert", "Valider et verrouiller ces notes ?")
            if statut in ("soumis", "valide"):
                actions += (f'<form method="post" action="{base_url}/correction{q}" class="barre" style="margin-top:10px">{csrf(req)}'
                            f'{champ("commentaire", "Motif de la demande de correction", requis=True)}<button class="btn btn-rouge">Renvoyer pour correction</button></form>')
            if statut:
                params, tabc = grille(req, "corriger", lignes, p)
                actions += (f'<details style="margin-top:12px"><summary><b>Corriger des notes déjà saisies</b></summary>'
                            f'<p><small>L\'administration peut corriger une note existante (motif obligatoire, ancienne et nouvelle valeur '
                            f'enregistrées) mais ne saisit jamais une note vide.</small></p>'
                            f'<form method="post" action="{base_url}/corriger{q}" data-grille data-params=\'{h(params)}\'>{csrf(req)}{tabc}'
                            f'{champ("motif", "Motif de la correction", requis=True)}<br><button class="btn btn-bleu">Enregistrer la correction</button></form></details>')
            else:
                actions = "<p>Aucune note saisie pour le moment.</p>"
            corps += f'<div class="card"><h2>Actions de la direction</h2>{actions}</div>'
    if hist:
        corps += ('<div class="card"><h2>Historique de cette saisie</h2>' + table(["Date", "Utilisateur", "Action", "Détail"], [
            [h(x["date"]), h(x["utilisateur"]), h(x["action"]), h(x["details"])] for x in hist]) + '</div>')
    return page(req, f'Notes - {m["nom"]}', corps, "/notes" if adm else "/enseignant")


def lire_valeurs(req, prefixe="n_"):
    v = {}
    for k, val in req.form.items():
        m = re.fullmatch(rf"{prefixe}(\d+)_(tpe|cc|examen)", k)
        if m:
            v.setdefault(int(m.group(1)), {})[m.group(2)] = val
    return v


@route("POST", r"/notes/(\d+)/([12])/enregistrer", ENS)
def notes_enregistrer(req, mid, sem):
    mid, sem = int(mid), int(sem)
    with sm_db.db() as c:
        a = annee_choisie(c, req)
    soumettre = req.form.get("action") == "soumettre"
    try:
        with sm_db.db() as c:
            n = sm_calc.enregistrer_saisie(c, req.user, mid, a["id"], sem, lire_valeurs(req), soumettre)
        msg = "Notes soumises à la direction." if soumettre else f"Brouillon enregistré ({n} modification(s))."
        return redirect(f"/notes/{mid}/{sem}?annee={a['id']}", flash=("ok", msg))
    except ValueError as e:
        return redirect(f"/notes/{mid}/{sem}?annee={a['id']}", flash=("err", str(e)))


@route("POST", r"/notes/(\d+)/([12])/valider", ADMIN)
def notes_valider(req, mid, sem):
    with sm_db.db() as c:
        a = annee_choisie(c, req)
    try:
        with sm_db.db() as c:
            sm_calc.valider_lot(c, req.user, a["id"], int(sem), int(mid))
        return redirect(f"/notes/{mid}/{sem}?annee={a['id']}", flash=("ok", "Notes validées et verrouillées."))
    except ValueError as e:
        return redirect(f"/notes/{mid}/{sem}?annee={a['id']}", flash=("err", str(e)))


@route("POST", r"/notes/(\d+)/([12])/correction", ADMIN)
def notes_correction(req, mid, sem):
    with sm_db.db() as c:
        a = annee_choisie(c, req)
    try:
        with sm_db.db() as c:
            sm_calc.demander_correction(c, req.user, a["id"], int(sem), int(mid), req.f("commentaire"))
        return redirect(f"/notes/{mid}/{sem}?annee={a['id']}", flash=("ok", "Correction demandée à l'enseignant."))
    except ValueError as e:
        return redirect(f"/notes/{mid}/{sem}?annee={a['id']}", flash=("err", str(e)))


@route("POST", r"/notes/(\d+)/([12])/corriger", ADMIN)
def notes_corriger(req, mid, sem):
    with sm_db.db() as c:
        a = annee_choisie(c, req)
    try:
        with sm_db.db() as c:
            n = sm_calc.corriger_notes_admin(c, req.user, a["id"], int(sem), int(mid), lire_valeurs(req), req.f("motif"))
        return redirect(f"/notes/{mid}/{sem}?annee={a['id']}", flash=("ok", f"{n} note(s) corrigée(s) et tracée(s) dans l'historique."))
    except (ValueError, PermissionError) as e:
        return redirect(f"/notes/{mid}/{sem}?annee={a['id']}", flash=("err", str(e)))


# ================================================================ résultats, bulletins, relevés
def choix_classe(c, req):
    a = annee_choisie(c, req)
    sem = int(req.q("semestre")) if req.q("semestre") in ("1", "2") else sm_calc.semestre_courant(c, a["id"])
    return a, sem, req.entier(req.query, "filiere"), req.entier(req.query, "niveau")


@route("GET", "/resultats", ADMIN)
def resultats(req):
    with sm_db.db() as c:
        a, sem, fid, nid = choix_classe(c, req)
        L = listes(c)
        res = None
        if fid and nid:
            res = sm_calc.calculer_classe(c, a["id"], fid, nid, sem)
            fnom = c.execute("SELECT nom FROM filieres WHERE id=?", (fid,)).fetchone()["nom"]
            nnom = c.execute("SELECT nom FROM niveaux WHERE id=?", (nid,)).fetchone()["nom"]
    sel = (f'<form method="get" class="barre">{champ("annee", "Année", a["id"], options=opts(L["annees"], "id", "libelle"))}'
           f'{champ("semestre", "Semestre", sem, options=[(1, "Semestre 1"), (2, "Semestre 2")])}'
           f'{champ("filiere", "Filière", fid, options=opts(L["filieres"], vide="Choisir..."))}'
           f'{champ("niveau", "Niveau", nid, options=opts(L["niveaux"], vide="Choisir..."))}<button class="btn btn-bleu">Afficher la classe</button></form>')
    corps = f'<div class="card"><h2>Résultats d\'une classe</h2>{sel}</div>'
    if res:
        from urllib.parse import urlencode
        qs = urlencode({"annee": a["id"], "semestre": sem, "filiere": fid, "niveau": nid})
        r = sm_calc.resume_classe(res)
        warn = ""
        if provisoire(res):
            warn = '<div class="alerte"><b>Résultats provisoires :</b> toutes les notes ne sont pas encore validées. Les PDF porteront la mention PROVISOIRE.</div>'
        if not res["matieres"]:
            warn += '<div class="alerte">Aucune matière active pour cette classe.</div>'
        ent = ["Rang", "Étudiant"] + [f'{m["code"]} (coef {m["coef"]:g})' for m in res["matieres"]] + ["Moyenne", "Mention", "Décision", "Bulletin"]
        lignes, cls_l = [], []
        for e in res["etudiants"]:
            cls_l.append("top3" if e["rang"] and e["rang"] <= 3 else "")
            lignes.append([str(e["rang"]) if e["rang"] else "-", h(f'{e["nom"]} {e["prenom"]}')] + [sm_calc.f2(d["moyenne"]) for d in e["details"]]
                           + [f'<b>{sm_calc.f2(e["moyenne"])}</b>', h(e["mention"]), badge_decision(e["decision"]),
                              f'<a class="btn btn-sm" href="/bulletins/{e["ins_id"]}/{sem}.pdf">PDF</a>'])
        pied = ""
        if res["etudiants"]:
            pied = f'<p><b>Moyenne de la classe : {sm_calc.f2(res["moyenne_classe"])}</b> &nbsp; Effectif {r["effectif"]} - Admis {r["admis"]} - Ajournés {r["ajournes"]} - En attente {r["attente"]}</p>'
        actions = (f'<div class="barre"><a class="btn" href="/resultats/classe.pdf?{qs}">Tableau de la classe (1 page PDF)</a>'
                   f'<a class="btn btn-bleu" href="/bulletins/classe.pdf?{qs}">Tous les bulletins (PDF)</a>'
                   f'<a class="btn btn-bleu" href="/resultats/classe.xlsx?{qs}">Exporter Excel</a></div>')
        corps += (f'<div class="card"><h2>{h(fnom)} - {h(nnom)} - Semestre {sem} - {h(a["libelle"])}</h2>{warn}{actions}{pied}'
                  + table(ent, lignes, ["c", ""] + ["c"] * len(res["matieres"]) + ["c", "", "c", "c"], "Aucun étudiant inscrit dans cette classe.", cls_l) + '</div>')
    corps += (f'<div class="cols2"><div class="card"><h2>Résultats d\'un niveau</h2><form method="get" action="/resultats/niveau.pdf" class="barre">'
              f'<input type="hidden" name="annee" value="{a["id"]}"><input type="hidden" name="semestre" value="{sem}">'
              f'{champ("niveau", "Niveau", options=opts(L["niveaux"]))}<button class="btn">PDF</button></form></div>'
              f'<div class="card"><h2>Résultats d\'une filière</h2><form method="get" action="/resultats/filiere.pdf" class="barre">'
              f'<input type="hidden" name="annee" value="{a["id"]}"><input type="hidden" name="semestre" value="{sem}">'
              f'{champ("filiere", "Filière", options=opts(L["filieres"]))}<button class="btn">PDF</button></form></div></div>')
    return page(req, "Résultats et bulletins", corps, "/resultats")


def classe_ou_404(c, req):
    a, sem, fid, nid = choix_classe(c, req)
    if not (fid and nid):
        return None
    f = c.execute("SELECT nom FROM filieres WHERE id=?", (fid,)).fetchone()
    n = c.execute("SELECT nom FROM niveaux WHERE id=?", (nid,)).fetchone()
    if not f or not n:
        return None
    return a, sem, sm_calc.calculer_classe(c, a["id"], fid, nid, sem), f["nom"], n["nom"]


@route("GET", "/resultats/classe.pdf", ADMIN)
def resultats_classe_pdf(req):
    with sm_db.db() as c:
        r = classe_ou_404(c, req)
        if not r:
            return erreur(req, 404, "Choisissez une classe.")
        a, sem, res, fnom, nnom = r
        ctx = ctx_doc(c, a["libelle"], fnom, nnom, sem)
        sm_db.historiser(c, req.user, "Impression des résultats d'une classe", "resultats", f"{fnom} / {nnom} S{sem}")
    return pdf(req, "resultats_classe.pdf", lambda: sm_pdf.pdf_resultats_classe(dict(res, p=dict(res["p"])), dict(ctx, provisoire=provisoire(res))))


@route("GET", "/resultats/classe.xlsx", ADMIN)
def resultats_classe_xlsx(req):
    with sm_db.db() as c:
        r = classe_ou_404(c, req)
    if not r:
        return erreur(req, 404, "Choisissez une classe.")
    a, sem, res, fnom, nnom = r
    data = [["Rang", "Matricule", "Nom", "Prénom"] + [m["nom"] for m in res["matieres"]] + ["Moyenne", "Mention", "Décision"]]
    for e in res["etudiants"]:
        data.append([e["rang"] or "", e["matricule"], e["nom"], e["prenom"]] + [d["moyenne"] for d in e["details"]]
                    + [e["moyenne"], e["mention"], e["decision"]])
    return fichier(sm_export.ecrire_xlsx(f"Résultats S{sem}", data), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   f"resultats_{fnom[:12]}_{nnom[:8]}_S{sem}.xlsx".replace(" ", "_"))


def blocs_resultats(c, a, sem, fid=None, nid=None):
    blocs = []
    for cl in sm_calc.classes_annee(c, a["id"], fid, nid):
        blocs.append((f'{cl["filiere"]} - {cl["niveau"]}', sm_calc.calculer_classe(c, a["id"], cl["filiere_id"], cl["niveau_id"], sem)))
    return blocs


@route("GET", "/resultats/niveau.pdf", ADMIN)
def resultats_niveau_pdf(req):
    with sm_db.db() as c:
        a, sem, _, nid = choix_classe(c, req)
        n = c.execute("SELECT nom FROM niveaux WHERE id=?", (nid or 0,)).fetchone()
        if not n:
            return erreur(req, 404, "Choisissez un niveau.")
        blocs, ctx = blocs_resultats(c, a, sem, None, nid), ctx_doc(c, a["libelle"], "", n["nom"], sem)
    return pdf(req, "resultats_niveau.pdf", lambda: sm_pdf.pdf_resultats_multi(
        blocs, ctx, f"RÉSULTATS DU NIVEAU : {n['nom'].upper()} - SEMESTRE {sem} - ANNÉE {a['libelle']}"))


@route("GET", "/resultats/filiere.pdf", ADMIN)
def resultats_filiere_pdf(req):
    with sm_db.db() as c:
        a, sem, fid, _ = choix_classe(c, req)
        f = c.execute("SELECT nom FROM filieres WHERE id=?", (fid or 0,)).fetchone()
        if not f:
            return erreur(req, 404, "Choisissez une filière.")
        blocs, ctx = blocs_resultats(c, a, sem, fid, None), ctx_doc(c, a["libelle"], f["nom"], "", sem)
    return pdf(req, "resultats_filiere.pdf", lambda: sm_pdf.pdf_resultats_multi(
        blocs, ctx, f"RÉSULTATS DE LA FILIÈRE : {f['nom'].upper()} - SEMESTRE {sem} - ANNÉE {a['libelle']}"))


@route("GET", "/bulletins/classe.pdf", ADMIN)
def bulletins_classe(req):
    with sm_db.db() as c:
        r = classe_ou_404(c, req)
        if not r:
            return erreur(req, 404, "Choisissez une classe.")
        a, sem, res, fnom, nnom = r
        ctx = dict(ctx_doc(c, a["libelle"], fnom, nnom, sem))
        sm_db.historiser(c, req.user, "Génération des bulletins d'une classe", "bulletins", f"{fnom} / {nnom} S{sem}")
    ctx["provisoire"] = provisoire(res)
    return pdf(req, "bulletins_classe.pdf", lambda: sm_pdf.pdf_bulletins(res, res["etudiants"], ctx))


@route("GET", r"/bulletins/(\d+)/([12])\.pdf", ADMIN)
def bulletin_individuel(req, ins_id, sem):
    sem = int(sem)
    with sm_db.db() as c:
        i = c.execute("""SELECT i.*, a.libelle, f.nom AS filiere, n.nom AS niveau FROM inscriptions i JOIN annees a ON a.id=i.annee_id
                         JOIN filieres f ON f.id=i.filiere_id JOIN niveaux n ON n.id=i.niveau_id WHERE i.id=?""", (int(ins_id),)).fetchone()
        if not i:
            return erreur(req, 404, "Inscription introuvable.")
        res = sm_calc.calculer_classe(c, i["annee_id"], i["filiere_id"], i["niveau_id"], sem)
        e = next((x for x in res["etudiants"] if x["ins_id"] == i["id"]), None)
        if not e:
            return erreur(req, 404, "Étudiant introuvable dans cette classe.")
        ctx = ctx_doc(c, i["libelle"], i["filiere"], i["niveau"], sem)
        sm_db.historiser(c, req.user, "Génération d'un bulletin", f"etudiant:{e['etu_id']}", f"{e['matricule']} S{sem}")
    ctx["provisoire"] = provisoire(res)
    return pdf(req, f"bulletin_{e['matricule']}_S{sem}.pdf", lambda: sm_pdf.pdf_bulletins(res, [e], ctx))


# ================================================================ historique
def requete_historique(c, req):
    where, args = ["1=1"], []
    if req.q("u"):
        where.append("utilisateur LIKE ?"); args.append(f"%{req.q('u')}%")
    if req.q("action"):
        where.append("(action LIKE ? OR details LIKE ?)"); args += [f"%{req.q('action')}%"] * 2
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", req.q("du")):
        where.append("date >= ?"); args.append(req.q("du") + " 00:00:00")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", req.q("au")):
        where.append("date <= ?"); args.append(req.q("au") + " 23:59:59")
    return " AND ".join(where), args


@route("GET", "/historique", ADMIN)
def historique(req):
    try:
        pg = max(1, int(req.q("page", "1")))
    except ValueError:
        pg = 1
    with sm_db.db() as c:
        w, args = requete_historique(c, req)
        total = c.execute(f"SELECT COUNT(*) FROM historique WHERE {w}", args).fetchone()[0]
        rows = c.execute(f"SELECT * FROM historique WHERE {w} ORDER BY id DESC LIMIT 100 OFFSET ?", args + [(pg - 1) * 100]).fetchall()
    from urllib.parse import urlencode
    qs = urlencode({k: v for k, v in req.query.items() if k != "page"})
    filtres = (f'<form method="get" class="barre">{champ("u", "Utilisateur", req.q("u"))}{champ("action", "Action / détail", req.q("action"))}'
               f'{champ("du", "Du", req.q("du"), type="date")}{champ("au", "Au", req.q("au"), type="date")}'
               f'<button class="btn btn-bleu">Filtrer</button><a class="btn btn-gris" href="/historique.csv?{qs}">Export Excel (CSV)</a></form>')
    lignes = [[h(r["date"]), h(r["utilisateur"]), h(r["action"]), h(r["details"])] for r in rows]
    return page(req, "Historique des opérations", f'<div class="card">{filtres}<p>{total} opération(s)</p>'
                f'{table(["Date et heure", "Utilisateur", "Action", "Détails (anciennes -> nouvelles valeurs)"], lignes)}{pagination(req, total, pg, 100)}</div>', "/historique")


@route("GET", "/historique.csv", ADMIN)
def historique_csv(req):
    with sm_db.db() as c:
        w, args = requete_historique(c, req)
        rows = c.execute(f"SELECT * FROM historique WHERE {w} ORDER BY id DESC LIMIT 20000", args).fetchall()
    data = [["Date", "Utilisateur", "Action", "Entité", "Détails"]] + [[r["date"], r["utilisateur"], r["action"], r["entite"], r["details"]] for r in rows]
    return fichier(sm_export.ecrire_csv(data), "text/csv; charset=utf-8", "historique.csv")


# ================================================================ paramètres
@route("GET", "/parametres", ADMIN)
def parametres(req):
    with sm_db.db() as c:
        valeurs = {k: sm_db.param(c, k) for k in sm_db.PARAM_DEFAUT}
    g = valeurs.get
    if True:
        conf = g("parametres_confirmes") == "1"
        info = (f'Confirmés par {h(g("confirme_par"))} le {h(g("confirme_le"))}' if conf else "Non confirmés : à valider par la direction avant la mise en service")
    corps = (f'<div class="card"><h2>Paramètres académiques</h2><p>{badge(info, "ok" if conf else "warn")}</p>'
             f'<form method="post" action="/parametres">{csrf(req)}<div class="form-grid">'
             f'{champ("poids_tpe", "Pondération du TPE", g("poids_tpe"), type="number", extra="step=any min=0")}'
             f'{champ("poids_cc", "Pondération du CC", g("poids_cc"), type="number", extra="step=any min=0")}'
             f'{champ("poids_examen", "Pondération de l\'examen final", g("poids_examen"), type="number", extra="step=any min=0")}'
             f'{champ("arrondi", "Décimales (arrondi)", g("arrondi"), options=[(0, "0"), (1, "1"), (2, "2"), (3, "3")])}'
             f'{champ("regle_absence", "Absence à une évaluation (ABS)", g("regle_absence"), options=[("zero", "Compte pour 0"), ("ignorer", "Ignorée (poids réajustés)")])}'
             f'{champ("regle_manquante", "Note non saisie", g("regle_manquante"), options=[("ignorer", "Ignorée (poids réajustés)"), ("zero", "Compte pour 0")])}'
             f'{champ("seuil_admission", "Moyenne minimale d\'admission", g("seuil_admission"), type="number", extra="step=0.25 min=0 max=20")}'
             f'{champ("exiger_validation_bulletin", "Documents PROVISOIRES tant que les notes ne sont pas validées", g("exiger_validation_bulletin"), options=[("1", "Oui"), ("0", "Non")])}'
             f'{champ("nom_etablissement", "Nom de l\'établissement", g("nom_etablissement"))}{champ("sigle", "Sigle", g("sigle"))}'
             f'{champ("adresse", "Adresse", g("adresse"))}{champ("telephone", "Téléphone", g("telephone"))}'
             f'{champ("signataire", "Signataire des bulletins", g("signataire"))}</div><br><button class="btn">Enregistrer</button></form></div>'
             f'<div class="card"><h2>Confirmation par la direction</h2><p>Une fois les pondérations et règles vérifiées, confirmez-les. '
             f'Toute modification ultérieure demandera une nouvelle confirmation.</p>'
             + bouton_post(req, "/parametres/confirmer", "Confirmer les paramètres", "btn btn-vert", "Confirmer ces paramètres académiques ?") + '</div>'
             f'<div class="card"><h2>Logo de l\'établissement</h2><form method="post" action="/parametres/logo" enctype="multipart/form-data">{csrf(req)}'
             f'<div class="champ"><input type="file" name="logo" accept="image/png,image/jpeg" required></div><br><button class="btn">Enregistrer le logo</button></form></div>')
    return page(req, "Paramètres", corps, "/parametres")


@route("POST", "/parametres", ADMIN)
def parametres_post(req):
    try:
        num = {k: float(req.f(k).replace(",", ".")) for k in ("poids_tpe", "poids_cc", "poids_examen", "seuil_admission")}
        if min(num["poids_tpe"], num["poids_cc"], num["poids_examen"]) < 0 or num["poids_tpe"] + num["poids_cc"] + num["poids_examen"] <= 0:
            raise ValueError("Les pondérations doivent être positives (somme supérieure à 0).")
        if not 0 <= num["seuil_admission"] <= 20:
            raise ValueError("Le seuil d'admission doit être compris entre 0 et 20.")
        if req.f("arrondi") not in ("0", "1", "2", "3") or req.f("regle_absence") not in ("zero", "ignorer") \
                or req.f("regle_manquante") not in ("zero", "ignorer") or req.f("exiger_validation_bulletin") not in ("0", "1"):
            raise ValueError("Valeur de paramètre invalide.")
    except ValueError as e:
        return redirect("/parametres", flash=("err", str(e) if "float" not in str(e) else "Valeurs numériques invalides."))
    with sm_db.db() as c:
        avant = {k: sm_db.param(c, k) for k in sm_db.PARAM_DEFAUT}
        nouveau = dict(num, **{k: req.f(k) for k in ("arrondi", "regle_absence", "regle_manquante", "exiger_validation_bulletin",
                                                       "nom_etablissement", "sigle", "adresse", "telephone", "signataire")})
        diffs = []
        for k, v in nouveau.items():
            v = f"{v:g}" if isinstance(v, float) else str(v)
            if str(avant.get(k)) != v:
                diffs.append(f"{k}: {avant.get(k)} -> {v}")
            sm_db.set_param(c, k, v)
        calcul = any(not d.startswith(("nom_", "sigle", "adresse", "telephone", "signataire")) for d in diffs)
        if calcul:
            sm_db.set_param(c, "parametres_confirmes", "0")
        sm_db.historiser(c, req.user, "Modification des paramètres", "parametres", "; ".join(diffs) or "aucun changement")
    return redirect("/parametres", flash=("ok", "Paramètres enregistrés." + (" Ils doivent être confirmés à nouveau." if calcul else "")))


@route("POST", "/parametres/confirmer", ADMIN)
def parametres_confirmer(req):
    with sm_db.db() as c:
        sm_db.set_param(c, "parametres_confirmes", "1")
        sm_db.set_param(c, "confirme_par", sm_db.nom_complet(req.user))
        sm_db.set_param(c, "confirme_le", datetime.now().strftime("%d/%m/%Y %H:%M"))
        sm_db.historiser(c, req.user, "Confirmation des paramètres académiques", "parametres")
    return redirect("/parametres", flash=("ok", "Paramètres confirmés."))


@route("POST", "/parametres/logo", ADMIN)
def parametres_logo(req):
    try:
        if "logo" not in req.fichiers:
            raise ValueError("Choisissez une image.")
        sm_db.enregistrer_logo(req.fichiers["logo"][1])
        with sm_db.db() as c:
            sm_db.historiser(c, req.user, "Changement du logo", "parametres")
        return redirect("/parametres", flash=("ok", "Logo enregistré."))
    except ValueError as e:
        return redirect("/parametres", flash=("err", str(e)))


# ================================================================ sauvegardes
@route("GET", "/sauvegardes", ADMIN)
def sauvegardes(req):
    liste = sm_db.lister_sauvegardes()
    lignes = [[h(s["nom"]), h(s["date"]), f'{s["taille"] // 1024} Ko', f'<a class="btn btn-sm" href="/sauvegardes/{h(s["nom"])}">Télécharger</a>'
               + bouton_post(req, "/sauvegardes/restaurer", "Restaurer", "btn btn-sm btn-rouge",
                             "Remplacer TOUTES les données actuelles par cette sauvegarde ? Une copie de l'état actuel sera faite avant.", {"nom": s["nom"]})] for s in liste]
    corps = ('<div class="card"><h2>Sauvegarde de la base de données</h2><p>Une sauvegarde automatique est faite chaque jour (30 conservées). '
             'Copiez régulièrement le dossier <b>donnees/sauvegardes</b> sur une clé USB ou un autre ordinateur.</p>'
             + bouton_post(req, "/sauvegardes/creer", "Sauvegarder maintenant", "btn") + '</div>'
             f'<div class="card"><h2>Sauvegardes disponibles</h2>{table(["Fichier", "Date", "Taille", "Actions"], lignes)}</div>'
             f'<div class="card"><h2>Restaurer depuis un fichier</h2><form method="post" action="/sauvegardes/restaurer" enctype="multipart/form-data" '
             f'data-confirm="Remplacer TOUTES les données actuelles par ce fichier ?">{csrf(req)}<div class="champ"><input type="file" name="fichier" accept=".db" required></div><br>'
             f'<button class="btn btn-rouge">Restaurer</button></form></div>')
    return page(req, "Sauvegardes", corps, "/sauvegardes")


@route("POST", "/sauvegardes/creer", ADMIN)
def sauvegarde_creer(req):
    nom = sm_db.sauvegarder()
    with sm_db.db() as c:
        sm_db.historiser(c, req.user, "Sauvegarde manuelle", "sauvegarde", nom)
    return redirect("/sauvegardes", flash=("ok", f"Sauvegarde créée : {nom}"))


@route("GET", r"/sauvegardes/([A-Za-z0-9_.-]+\.db)", ADMIN)
def sauvegarde_telecharger(req, nom):
    p = sm_db.chemin_sauvegarde(nom)
    if not p:
        return erreur(req, 404, "Sauvegarde introuvable.")
    with open(p, "rb") as f:
        return fichier(f.read(), "application/octet-stream", nom)


@route("POST", "/sauvegardes/restaurer", ADMIN)
def sauvegarde_restaurer(req):
    import os
    import tempfile
    try:
        if "fichier" in req.fichiers:
            fd, tmp = tempfile.mkstemp(suffix=".db")
            with os.fdopen(fd, "wb") as f:
                f.write(req.fichiers["fichier"][1])
            try:
                sm_db.restaurer(tmp)
            finally:
                os.remove(tmp)
        else:
            p = sm_db.chemin_sauvegarde(req.f("nom"))
            if not p:
                raise ValueError("Sauvegarde introuvable.")
            sm_db.restaurer(p)
        with sm_db.db() as c:
            sm_db.historiser(c, req.user, "Restauration de la base de données", "sauvegarde")
    except (ValueError, sqlite3.DatabaseError) as e:
        return redirect("/sauvegardes", flash=("err", str(e)))
    rep = redirect("/connexion")
    rep.cookies.append(cookie_session("", supprimer=True))
    return rep
