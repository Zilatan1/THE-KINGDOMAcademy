# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - calculs académiques et circuit de validation des notes."""
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sm_db import param, historiser, maintenant, annee_active

COMPOSANTES = (("tpe", "TPE"), ("cc", "CC"), ("examen", "Examen final"))
STATUTS_LOT = {"brouillon": "Brouillon", "soumis": "Soumis à la direction",
               "valide": "Validé", "correction": "Correction demandée"}


# ---------------------------------------------------------------- outils de calcul
def arrondir(x, n=2):
    if x is None:
        return None
    return float(Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP))


def f2(x, n=2):
    return "-" if x is None else f"{x:.{n}f}"


def mention(m):
    if m is None:
        return ""
    if m >= 16:
        return "Très bien"
    if m >= 14:
        return "Bien"
    if m >= 12:
        return "Assez bien"
    if m >= 10:
        return "Passable"
    return "Insuffisant"


def lire_params(c):
    g = lambda k: param(c, k)
    return {"tpe": float(g("poids_tpe")), "cc": float(g("poids_cc")), "examen": float(g("poids_examen")),
            "arrondi": int(g("arrondi")), "regle_absence": g("regle_absence"),
            "regle_manquante": g("regle_manquante"), "seuil": float(g("seuil_admission")),
            "exiger_validation": g("exiger_validation_bulletin") == "1",
            "confirmes": g("parametres_confirmes") == "1"}


def parse_note(texte):
    """'' -> (None, False) ; 'abs' -> (None, True) ; '12,5' -> (12.5, False)."""
    t = (texte or "").strip().lower().replace(",", ".")
    if t == "":
        return None, False
    if t in ("abs", "a", "absent"):
        return None, True
    try:
        v = float(t)
    except ValueError:
        raise ValueError(f"« {texte} » n'est pas une note valide (nombre de 0 à 20 ou ABS).")
    if not 0 <= v <= 20:
        raise ValueError(f"La note {texte} doit être comprise entre 0 et 20.")
    return v, False


def moyenne_matiere(n, p):
    """n : ligne de notes (tpe, cc, examen, abs_*) ; p : paramètres. Retourne la moyenne arrondie ou None."""
    if n is None:
        return None
    if all(n[k] is None and not n["abs_" + k] for k, _ in COMPOSANTES):
        return None
    total = poids = 0.0
    for k, _ in COMPOSANTES:
        w = p[k]
        if w <= 0:
            continue
        if n["abs_" + k]:
            if p["regle_absence"] == "zero":
                poids += w
            continue
        if n[k] is None:
            if p["regle_manquante"] == "zero":
                poids += w
            continue
        total += n[k] * w
        poids += w
    return arrondir(total / poids, p["arrondi"]) if poids else None


# ---------------------------------------------------------------- résultats d'une classe
def calculer_classe(c, annee_id, filiere_id, niveau_id, semestre, p=None):
    p = p or lire_params(c)
    matieres = [dict(r) for r in c.execute(
        "SELECT id, code, nom, coef FROM matieres WHERE filiere_id=? AND niveau_id=? AND actif=1 "
        "ORDER BY code, nom", (filiere_id, niveau_id))]
    inscrits = c.execute("""
        SELECT i.id AS ins_id, e.id AS etu_id, e.matricule, e.nom, e.prenom, e.sexe, e.photo, i.groupe
        FROM inscriptions i JOIN etudiants e ON e.id=i.etudiant_id
        WHERE i.annee_id=? AND i.filiere_id=? AND i.niveau_id=? AND e.statut <> 'inactif'
        ORDER BY e.nom, e.prenom""", (annee_id, filiere_id, niveau_id)).fetchall()
    notes = {}
    for n in c.execute("""SELECT n.* FROM notes n JOIN inscriptions i ON i.id=n.inscription_id
                          WHERE i.annee_id=? AND i.filiere_id=? AND i.niveau_id=? AND n.semestre=?""",
                       (annee_id, filiere_id, niveau_id, semestre)):
        notes[(n["inscription_id"], n["matiere_id"])] = n
    lots = {r["matiere_id"]: r["statut"] for r in c.execute(
        "SELECT matiere_id, statut FROM saisies WHERE annee_id=? AND semestre=?", (annee_id, semestre))}
    etudiants = []
    for ins in inscrits:
        details, pts, coefs, complet = [], 0.0, 0.0, bool(matieres)
        for m in matieres:
            n = notes.get((ins["ins_id"], m["id"]))
            moy = moyenne_matiere(n, p)
            if moy is not None:
                pts += moy * m["coef"]
                coefs += m["coef"]
            else:
                complet = False
            details.append({
                "matiere_id": m["id"],
                "tpe": n["tpe"] if n else None, "cc": n["cc"] if n else None,
                "examen": n["examen"] if n else None,
                "abs_tpe": bool(n and n["abs_tpe"]), "abs_cc": bool(n and n["abs_cc"]),
                "abs_examen": bool(n and n["abs_examen"]),
                "moyenne": moy, "points": moy * m["coef"] if moy is not None else None})
        moyenne = arrondir(pts / coefs, p["arrondi"]) if coefs else None
        etudiants.append({**{k: ins[k] for k in ins.keys()}, "details": details, "total_points": pts,
                          "total_coef": coefs, "moyenne": moyenne, "complet": complet, "rang": None,
                          "mention": mention(moyenne), "decision": "-"})
    classes = sorted([e for e in etudiants if e["moyenne"] is not None], key=lambda e: -e["moyenne"])
    rang, prec = 0, None
    for i, e in enumerate(classes, start=1):
        if e["moyenne"] != prec:
            rang, prec = i, e["moyenne"]
        e["rang"] = rang
    for e in etudiants:
        if e["moyenne"] is None:
            e["decision"] = "-"
        elif not e["complet"]:
            e["decision"] = "En attente"
        else:
            e["decision"] = "Admis" if e["moyenne"] >= p["seuil"] else "Ajourné"
    etudiants = classes + [e for e in etudiants if e["moyenne"] is None]
    moy_classe = arrondir(sum(e["moyenne"] for e in classes) / len(classes), p["arrondi"]) if classes else None
    moy_matieres = []
    for k in range(len(matieres)):
        v = [e["details"][k]["moyenne"] for e in etudiants if e["details"][k]["moyenne"] is not None]
        moy_matieres.append(arrondir(sum(v) / len(v), p["arrondi"]) if v else None)
    tout_valide = bool(matieres) and all(lots.get(m["id"]) == "valide" for m in matieres)
    return {"matieres": matieres, "etudiants": etudiants, "moyenne_classe": moy_classe,
            "moy_matieres": moy_matieres, "lots": lots, "tout_valide": tout_valide,
            "nb_classes": len(classes), "p": p, "annee_id": annee_id, "filiere_id": filiere_id,
            "niveau_id": niveau_id, "semestre": semestre}


def resume_classe(res):
    ets = res["etudiants"]
    return {"effectif": len(ets), "admis": sum(1 for e in ets if e["decision"] == "Admis"),
            "ajournes": sum(1 for e in ets if e["decision"] == "Ajourné"),
            "attente": sum(1 for e in ets if e["decision"] == "En attente")}


def classes_annee(c, annee_id, filiere_id=None, niveau_id=None):
    sql = """SELECT DISTINCT i.filiere_id, i.niveau_id, f.nom AS filiere, n.nom AS niveau, n.ordre
             FROM inscriptions i JOIN filieres f ON f.id=i.filiere_id JOIN niveaux n ON n.id=i.niveau_id
             WHERE i.annee_id=?"""
    args = [annee_id]
    if filiere_id:
        sql += " AND i.filiere_id=?"
        args.append(filiere_id)
    if niveau_id:
        sql += " AND i.niveau_id=?"
        args.append(niveau_id)
    return c.execute(sql + " ORDER BY f.nom, n.ordre", args).fetchall()


# ---------------------------------------------------------------- semestres et verrous
def semestre_ouvert(c, annee_id, semestre):
    """Retourne (ok, message) : la saisie par les enseignants est-elle possible maintenant ?"""
    s = c.execute("SELECT * FROM semestres WHERE annee_id=? AND numero=?", (annee_id, semestre)).fetchone()
    if not s:
        return False, "Semestre introuvable."
    if s["statut"] == "cloture":
        return False, f"Le semestre {semestre} est clôturé."
    if s["statut"] != "ouvert":
        return False, f"Le semestre {semestre} n'est pas encore ouvert à la saisie."
    aujourdhui = date.today().isoformat()
    if s["saisie_debut"] and aujourdhui < s["saisie_debut"]:
        return False, f"La saisie ouvrira le {s['saisie_debut'][8:]}/{s['saisie_debut'][5:7]}/{s['saisie_debut'][:4]}."
    if s["saisie_fin"] and aujourdhui > s["saisie_fin"]:
        return False, f"La période de saisie s'est terminée le {s['saisie_fin'][8:]}/{s['saisie_fin'][5:7]}/{s['saisie_fin'][:4]}."
    return True, ""


def lot(c, annee_id, semestre, matiere_id):
    return c.execute("SELECT * FROM saisies WHERE annee_id=? AND semestre=? AND matiere_id=?",
                     (annee_id, semestre, matiere_id)).fetchone()


def enseignant_affecte(c, user_id, matiere_id):
    return c.execute("SELECT 1 FROM affectations a JOIN matieres m ON m.id=a.matiere_id "
                     "WHERE a.enseignant_id=? AND a.matiere_id=? AND m.actif=1",
                     (user_id, matiere_id)).fetchone() is not None


def etudiants_lot(c, matiere_id, annee_id, semestre):
    """Étudiants de la classe de la matière avec leurs notes brutes pour le semestre."""
    return c.execute("""
        SELECT i.id AS ins_id, e.matricule, e.nom, e.prenom, e.photo,
               n.tpe, n.cc, n.examen, COALESCE(n.abs_tpe,0) AS abs_tpe, COALESCE(n.abs_cc,0) AS abs_cc,
               COALESCE(n.abs_examen,0) AS abs_examen
        FROM matieres m
        JOIN inscriptions i ON i.filiere_id=m.filiere_id AND i.niveau_id=m.niveau_id AND i.annee_id=?
        JOIN etudiants e ON e.id=i.etudiant_id AND e.statut <> 'inactif'
        LEFT JOIN notes n ON n.inscription_id=i.id AND n.matiere_id=m.id AND n.semestre=?
        WHERE m.id=? ORDER BY e.nom, e.prenom""", (annee_id, semestre, matiere_id)).fetchall()


def mode_saisie(c, user, matiere_id, annee_id, semestre):
    """Retourne (mode, message) avec mode = 'saisie' | 'lecture'. Lève PermissionError si interdit."""
    if user["role"] == "admin":
        return "lecture", ""
    if not user["actif"] or not enseignant_affecte(c, user["id"], matiere_id):
        raise PermissionError("Cette matière ne vous est pas attribuée.")
    ok, msg = semestre_ouvert(c, annee_id, semestre)
    if not ok:
        return "lecture", msg
    lt = lot(c, annee_id, semestre, matiere_id)
    if lt and lt["statut"] == "soumis":
        return "lecture", "Notes soumises à la direction : en attente de validation."
    if lt and lt["statut"] == "valide":
        return "lecture", "Notes validées et verrouillées. Seul un administrateur peut les modifier."
    return "saisie", ""


# ---------------------------------------------------------------- saisie par l'enseignant
def _ligne_notes(c, ins_id, matiere_id, semestre):
    return c.execute("SELECT * FROM notes WHERE inscription_id=? AND matiere_id=? AND semestre=?",
                     (ins_id, matiere_id, semestre)).fetchone()


def _txt_note(v, a):
    return "ABS" if a else ("-" if v is None else f"{v:g}")


def enregistrer_saisie(c, user, matiere_id, annee_id, semestre, valeurs, soumettre=False):
    """valeurs : {ins_id: {'tpe': 'texte', 'cc': 'texte', 'examen': 'texte'}} saisi par l'enseignant."""
    mode, msg = mode_saisie(c, user, matiere_id, annee_id, semestre)
    if mode != "saisie":
        raise PermissionError(msg or "Saisie impossible.")
    mat = c.execute("SELECT * FROM matieres WHERE id=?", (matiere_id,)).fetchone()
    autorises = {e["ins_id"]: e for e in etudiants_lot(c, matiere_id, annee_id, semestre)}
    parsed = {}
    for ins_id, champs in valeurs.items():
        if ins_id not in autorises:
            raise PermissionError("Étudiant hors de la classe de cette matière.")
        parsed[ins_id] = {k: parse_note(champs.get(k, "")) for k, _ in COMPOSANTES}
    if soumettre:
        manquants = [autorises[i]["nom"] for i in autorises
                     if any(parsed.get(i, {}).get(k, (None, False)) == (None, False) for k, _ in COMPOSANTES)]
        if manquants:
            raise ValueError(f"Impossible de soumettre : {len(manquants)} étudiant(s) ont des notes manquantes "
                             f"(saisissez toutes les notes ou ABS). Exemple : {manquants[0]}.")
    ent = f"lot:{annee_id}:{semestre}:{matiere_id}"
    changements = 0
    for ins_id, comps in parsed.items():
        ancien = _ligne_notes(c, ins_id, matiere_id, semestre)
        nouveau = {}
        for k, _ in COMPOSANTES:
            nouveau[k], nouveau["abs_" + k] = comps[k][0], 1 if comps[k][1] else 0
        c.execute("""INSERT INTO notes(inscription_id, matiere_id, semestre, tpe, cc, examen,
                                       abs_tpe, abs_cc, abs_examen) VALUES(?,?,?,?,?,?,?,?,?)
                     ON CONFLICT(inscription_id, matiere_id, semestre) DO UPDATE SET
                     tpe=excluded.tpe, cc=excluded.cc, examen=excluded.examen, abs_tpe=excluded.abs_tpe,
                     abs_cc=excluded.abs_cc, abs_examen=excluded.abs_examen""",
                  (ins_id, matiere_id, semestre, nouveau["tpe"], nouveau["cc"], nouveau["examen"],
                   nouveau["abs_tpe"], nouveau["abs_cc"], nouveau["abs_examen"]))
        diffs = []
        for k, lib in COMPOSANTES:
            av = _txt_note(ancien[k], ancien["abs_" + k]) if ancien else "-"
            nv = _txt_note(nouveau[k], nouveau["abs_" + k])
            if av != nv:
                diffs.append(f"{lib} {av} -> {nv}")
        if diffs:
            changements += 1
            historiser(c, user, "Saisie d'une note" if not ancien else "Modification d'une note", ent,
                       f"{mat['nom']} S{semestre} | {autorises[ins_id]['matricule']} {autorises[ins_id]['nom']} : "
                       + "; ".join(diffs))
    lt = lot(c, annee_id, semestre, matiere_id)
    if not lt:
        c.execute("INSERT INTO saisies(annee_id, semestre, matiere_id, statut) VALUES(?,?,?, 'brouillon')",
                  (annee_id, semestre, matiere_id))
    if soumettre:
        c.execute("""UPDATE saisies SET statut='soumis', soumis_par=?, soumis_le=?
                     WHERE annee_id=? AND semestre=? AND matiere_id=?""",
                  (user["id"], maintenant(), annee_id, semestre, matiere_id))
        historiser(c, user, "Soumission des notes à la direction", ent, f"{mat['nom']} S{semestre}")
    elif lt and lt["statut"] == "correction":
        c.execute("UPDATE saisies SET statut='brouillon' WHERE annee_id=? AND semestre=? AND matiere_id=?",
                  (annee_id, semestre, matiere_id))
    return changements


# ---------------------------------------------------------------- actions de la direction
def _lot_ou_erreur(c, annee_id, semestre, matiere_id):
    lt = lot(c, annee_id, semestre, matiere_id)
    if not lt:
        raise ValueError("Aucune note n'a encore été saisie pour cette matière.")
    return lt


def valider_lot(c, admin, annee_id, semestre, matiere_id):
    lt = _lot_ou_erreur(c, annee_id, semestre, matiere_id)
    if lt["statut"] != "soumis":
        raise ValueError("Seules les notes soumises par l'enseignant peuvent être validées.")
    mat = c.execute("SELECT nom FROM matieres WHERE id=?", (matiere_id,)).fetchone()
    c.execute("UPDATE saisies SET statut='valide', valide_par=?, valide_le=?, commentaire=NULL WHERE id=?",
              (admin["id"], maintenant(), lt["id"]))
    historiser(c, admin, "Validation des notes", f"lot:{annee_id}:{semestre}:{matiere_id}",
               f"{mat['nom']} S{semestre}")


def demander_correction(c, admin, annee_id, semestre, matiere_id, commentaire):
    lt = _lot_ou_erreur(c, annee_id, semestre, matiere_id)
    if lt["statut"] not in ("soumis", "valide"):
        raise ValueError("Les notes ne sont ni soumises ni validées.")
    if not commentaire.strip():
        raise ValueError("Indiquez le motif de la demande de correction.")
    mat = c.execute("SELECT nom FROM matieres WHERE id=?", (matiere_id,)).fetchone()
    c.execute("UPDATE saisies SET statut='correction', commentaire=?, valide_par=NULL, valide_le=NULL WHERE id=?",
              (commentaire.strip(), lt["id"]))
    historiser(c, admin, "Correction demandée à l'enseignant", f"lot:{annee_id}:{semestre}:{matiere_id}",
               f"{mat['nom']} S{semestre} : {commentaire.strip()}")


def corriger_notes_admin(c, admin, annee_id, semestre, matiere_id, valeurs, motif):
    """Correction par l'administration : seules les notes DÉJÀ saisies peuvent être modifiées
    (l'administration ne saisit jamais une note vide). Tout est tracé avec ancienne et nouvelle valeur."""
    if admin["role"] != "admin":
        raise PermissionError("Réservé à l'administration.")
    if not motif.strip():
        raise ValueError("Le motif de la correction est obligatoire.")
    mat = c.execute("SELECT * FROM matieres WHERE id=?", (matiere_id,)).fetchone()
    autorises = {e["ins_id"]: e for e in etudiants_lot(c, matiere_id, annee_id, semestre)}
    n_chg = 0
    for ins_id, champs in valeurs.items():
        if ins_id not in autorises:
            raise PermissionError("Étudiant hors de la classe de cette matière.")
        ancien = _ligne_notes(c, ins_id, matiere_id, semestre)
        sets, diffs = {}, []
        for k, lib in COMPOSANTES:
            texte = champs.get(k)
            if texte is None:
                continue
            v, a = parse_note(texte)
            rempli_avant = bool(ancien and (ancien[k] is not None or ancien["abs_" + k]))
            if not rempli_avant:
                if v is not None or a:
                    raise PermissionError("L'administration ne peut pas saisir une note vide : "
                                          "c'est le rôle de l'enseignant.")
                continue
            if v is None and not a:
                raise ValueError("Une note déjà saisie ne peut pas être effacée, seulement corrigée.")
            av, nv = _txt_note(ancien[k], ancien["abs_" + k]), _txt_note(v, a)
            if av != nv:
                sets[k], sets["abs_" + k] = v, 1 if a else 0
                diffs.append(f"{lib} {av} -> {nv}")
        if sets:
            c.execute("UPDATE notes SET " + ", ".join(f"{k}=?" for k in sets) +
                      " WHERE inscription_id=? AND matiere_id=? AND semestre=?",
                      (*sets.values(), ins_id, matiere_id, semestre))
            n_chg += 1
            historiser(c, admin, "Modification d'une note par l'administration",
                       f"lot:{annee_id}:{semestre}:{matiere_id}",
                       f"{mat['nom']} S{semestre} | {autorises[ins_id]['matricule']} {autorises[ins_id]['nom']} : "
                       + "; ".join(diffs) + f" | Motif : {motif.strip()}")
    return n_chg


# ---------------------------------------------------------------- tableaux de bord
def semestre_courant(c, annee_id):
    r = c.execute("SELECT numero FROM semestres WHERE annee_id=? AND statut='ouvert' ORDER BY numero LIMIT 1",
                  (annee_id,)).fetchone()
    return r["numero"] if r else 1


def lots_annee(c, annee_id, semestre):
    """Une ligne par matière active ayant des étudiants : état de la saisie."""
    return c.execute("""
        SELECT m.id AS matiere_id, m.code, m.nom AS matiere, m.coef, f.nom AS filiere, n.nom AS niveau,
               m.filiere_id, m.niveau_id, s.statut AS lot_statut, s.commentaire,
               (SELECT COUNT(*) FROM inscriptions i JOIN etudiants e ON e.id=i.etudiant_id AND e.statut <> 'inactif'
                 WHERE i.annee_id=? AND i.filiere_id=m.filiere_id AND i.niveau_id=m.niveau_id) AS effectif,
               (SELECT COUNT(*) FROM notes nt JOIN inscriptions i ON i.id=nt.inscription_id
                 WHERE nt.matiere_id=m.id AND nt.semestre=? AND i.annee_id=?
                   AND (nt.tpe IS NOT NULL OR nt.cc IS NOT NULL OR nt.examen IS NOT NULL
                        OR nt.abs_tpe OR nt.abs_cc OR nt.abs_examen)) AS saisies,
               (SELECT GROUP_CONCAT(u.nom || ' ' || u.prenom, ', ') FROM affectations a
                 JOIN utilisateurs u ON u.id=a.enseignant_id WHERE a.matiere_id=m.id) AS enseignants
        FROM matieres m JOIN filieres f ON f.id=m.filiere_id JOIN niveaux n ON n.id=m.niveau_id
        LEFT JOIN saisies s ON s.matiere_id=m.id AND s.annee_id=? AND s.semestre=?
        WHERE m.actif=1 ORDER BY f.nom, n.ordre, m.code""",
                     (annee_id, semestre, annee_id, annee_id, semestre)).fetchall()


def statistiques(c, annee_id, semestre):
    nb = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    st = {
        "etudiants": nb("SELECT COUNT(DISTINCT e.id) FROM etudiants e JOIN inscriptions i ON i.etudiant_id=e.id "
                        "WHERE i.annee_id=? AND e.statut <> 'inactif'", annee_id),
        "enseignants": nb("SELECT COUNT(*) FROM utilisateurs WHERE role='enseignant' AND actif=1"),
        "filieres": nb("SELECT COUNT(*) FROM filieres WHERE actif=1"),
        "niveaux": nb("SELECT COUNT(*) FROM niveaux"),
        "matieres": nb("SELECT COUNT(*) FROM matieres WHERE actif=1"),
        "comptes_actifs": nb("SELECT COUNT(*) FROM utilisateurs WHERE actif=1"),
    }
    st["par_filiere"] = [(r["nom"], r["nb"]) for r in c.execute(
        """SELECT f.nom, COUNT(e.id) AS nb FROM filieres f
           LEFT JOIN inscriptions i ON i.filiere_id=f.id AND i.annee_id=?
           LEFT JOIN etudiants e ON e.id=i.etudiant_id AND e.statut <> 'inactif'
           WHERE f.actif=1 GROUP BY f.id ORDER BY f.nom""", (annee_id,))]
    st["par_niveau"] = [(r["nom"], r["nb"]) for r in c.execute(
        """SELECT n.nom, COUNT(e.id) AS nb FROM niveaux n
           LEFT JOIN inscriptions i ON i.niveau_id=n.id AND i.annee_id=?
           LEFT JOIN etudiants e ON e.id=i.etudiant_id AND e.statut <> 'inactif'
           GROUP BY n.id ORDER BY n.ordre""", (annee_id,))]
    st["par_sexe"] = [(("Garçons" if r["sexe"] == "M" else "Filles"), r["nb"]) for r in c.execute(
        """SELECT e.sexe, COUNT(*) AS nb FROM etudiants e JOIN inscriptions i ON i.etudiant_id=e.id
           WHERE i.annee_id=? AND e.statut <> 'inactif' AND e.sexe IS NOT NULL GROUP BY e.sexe""", (annee_id,))]
    lots = lots_annee(c, annee_id, semestre)
    etats = {"non commencé": 0, "brouillon": 0, "soumis": 0, "correction": 0, "valide": 0}
    for r in lots:
        if r["effectif"] == 0:
            continue
        etats[r["lot_statut"] if r["lot_statut"] else "non commencé"] += 1
    st["etat_saisies"] = etats
    st["en_attente_validation"] = etats["soumis"]
    admis = ajournes = 0
    moyennes, meilleurs = [], []
    p = lire_params(c)
    for cl in classes_annee(c, annee_id):
        res = calculer_classe(c, annee_id, cl["filiere_id"], cl["niveau_id"], semestre, p)
        for e in res["etudiants"]:
            if e["decision"] == "Admis":
                admis += 1
            elif e["decision"] == "Ajourné":
                ajournes += 1
            if e["moyenne"] is not None:
                moyennes.append(e["moyenne"])
                meilleurs.append((e["moyenne"], f"{e['nom']} {e['prenom']}", f"{cl['filiere']} / {cl['niveau']}"))
    st["admis"], st["ajournes"] = admis, ajournes
    st["taux_reussite"] = round(100 * admis / (admis + ajournes), 1) if admis + ajournes else None
    st["moyenne_etablissement"] = arrondir(sum(moyennes) / len(moyennes), 2) if moyennes else None
    st["meilleurs"] = sorted(meilleurs, reverse=True)[:5]
    return st


def lots_enseignant(c, user_id, annee_id):
    return c.execute("""
        SELECT m.id AS matiere_id, m.code, m.nom AS matiere, m.coef, f.nom AS filiere, n.nom AS niveau,
               a.responsable,
               (SELECT COUNT(*) FROM inscriptions i JOIN etudiants e ON e.id=i.etudiant_id AND e.statut <> 'inactif'
                 WHERE i.annee_id=? AND i.filiere_id=m.filiere_id AND i.niveau_id=m.niveau_id) AS effectif,
               (SELECT statut FROM saisies WHERE annee_id=? AND semestre=1 AND matiere_id=m.id) AS s1,
               (SELECT statut FROM saisies WHERE annee_id=? AND semestre=2 AND matiere_id=m.id) AS s2
        FROM affectations a JOIN matieres m ON m.id=a.matiere_id AND m.actif=1
        JOIN filieres f ON f.id=m.filiere_id JOIN niveaux n ON n.id=m.niveau_id
        WHERE a.enseignant_id=? ORDER BY f.nom, n.ordre, m.code""",
                     (annee_id, annee_id, annee_id, user_id)).fetchall()


def historique_academique(c, etudiant_id, p=None):
    """Moyenne, rang et décision de l'étudiant pour chaque année et chaque semestre où il a des notes."""
    p = p or lire_params(c)
    lignes = []
    for ins in c.execute("""SELECT i.*, a.libelle AS annee, f.nom AS filiere, n.nom AS niveau
                            FROM inscriptions i JOIN annees a ON a.id=i.annee_id
                            JOIN filieres f ON f.id=i.filiere_id JOIN niveaux n ON n.id=i.niveau_id
                            WHERE i.etudiant_id=? ORDER BY a.libelle""", (etudiant_id,)).fetchall():
        for sem in (1, 2):
            if not c.execute("SELECT 1 FROM notes WHERE inscription_id=? AND semestre=? LIMIT 1",
                             (ins["id"], sem)).fetchone():
                continue
            res = calculer_classe(c, ins["annee_id"], ins["filiere_id"], ins["niveau_id"], sem, p)
            e = next((x for x in res["etudiants"] if x["ins_id"] == ins["id"]), None)
            if e:
                lignes.append({"annee": ins["annee"], "annee_id": ins["annee_id"], "filiere": ins["filiere"],
                               "niveau": ins["niveau"], "semestre": sem, "moyenne": e["moyenne"],
                               "rang": e["rang"], "sur": res["nb_classes"], "decision": e["decision"],
                               "mention": e["mention"], "valide": res["tout_valide"]})
    return lignes


MATRICULE_RE = re.compile(r"^[A-Za-z0-9._/-]{3,30}$")


def prochain_matricule(c, annee_libelle):
    prefixe = "SM" + annee_libelle[2:4]
    n = c.execute("SELECT COUNT(*) FROM etudiants").fetchone()[0] + 1
    while c.execute("SELECT 1 FROM etudiants WHERE matricule=?", (f"{prefixe}-{n:04d}",)).fetchone():
        n += 1
    return f"{prefixe}-{n:04d}"
