# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - inscriptions, tarifs et paiements de la scolarité."""
import re
from datetime import date

from sm_db import historiser, maintenant

DEVISE = "FCFA"
MODES = ["Espèces", "MTN Mobile Money", "Orange Money", "Virement bancaire", "Chèque", "Autre"]
STATUTS = ["Soldé", "En cours", "Non payé", "Non défini"]


def lire_montant(texte, nom="Le montant"):
    t = re.sub(r"[\s\u00a0\u202f.,]", "", str(texte or ""))
    if not t.isdigit():
        raise ValueError(f"{nom} doit être un nombre entier de {DEVISE} (exemple : 150000).")
    v = int(t)
    if v <= 0:
        raise ValueError(f"{nom} doit être supérieur à 0.")
    if v > 500_000_000:
        raise ValueError(f"{nom} est trop élevé.")
    return v


def fmt(n):
    return f"{int(n or 0):,}".replace(",", " ")


def statut_paiement(du, paye):
    if not du or du <= 0:
        return "Non défini"
    if paye >= du:
        return "Soldé"
    return "En cours" if paye > 0 else "Non payé"


# ---------------------------------------------------------------- montant en lettres (reçus)
_U = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze",
      "treize", "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]
_D = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _moins_cent(n, final):
    if n < 20:
        return _U[n]
    d, u = divmod(n, 10)
    if d in _D:
        return _D[d] if u == 0 else (_D[d] + " et un" if u == 1 else f"{_D[d]}-{_U[u]}")
    if d == 7:
        return "soixante et onze" if u == 1 else f"soixante-{_U[10 + u]}"
    if d == 8:
        return ("quatre-vingts" if final else "quatre-vingt") if u == 0 else f"quatre-vingt-{_U[u]}"
    return f"quatre-vingt-{_U[10 + u]}"


def _moins_mille(n, final):
    c, r = divmod(n, 100)
    parts = []
    if c:
        parts.append("cent" if c == 1 else _U[c] + (" cents" if (r == 0 and final) else " cent"))
    if r:
        parts.append(_moins_cent(r, final))
    return " ".join(parts)


def montant_en_lettres(n):
    n = int(n)
    if n == 0:
        return "zéro"
    millions, r = divmod(n, 1_000_000)
    milliers, unites = divmod(r, 1000)
    out = []
    if millions:
        out.append(_moins_mille(millions, False) + (" million" if millions == 1 else " millions"))
    if milliers:
        out.append("mille" if milliers == 1 else _moins_mille(milliers, False) + " mille")
    if unites:
        out.append(_moins_mille(unites, True))
    return " ".join(out)


# ---------------------------------------------------------------- situations
BASE_SQL = """
SELECT i.id AS ins_id, i.annee_id, i.montant_du AS du, i.groupe, e.id AS etu_id, e.matricule, e.nom, e.prenom,
       e.photo, e.sexe, e.date_naissance, e.lieu_naissance, f.nom AS filiere, n.nom AS niveau, a.libelle AS annee,
       COALESCE((SELECT SUM(p.montant) FROM paiements p WHERE p.inscription_id=i.id AND p.annule=0), 0) AS paye
FROM inscriptions i JOIN etudiants e ON e.id=i.etudiant_id JOIN filieres f ON f.id=i.filiere_id
JOIN niveaux n ON n.id=i.niveau_id JOIN annees a ON a.id=i.annee_id"""


def _enrichir(r):
    d = dict(r)
    d["reste"] = max(d["du"] - d["paye"], 0) if d["du"] else None
    d["statut"] = statut_paiement(d["du"], d["paye"])
    return d


def situation(c, ins_id):
    r = c.execute(BASE_SQL + " WHERE i.id=?", (ins_id,)).fetchone()
    return _enrichir(r) if r else None


def liste_situations(c, annee_id, filiere_id=None, niveau_id=None, statut=None, q=None):
    where, args = ["i.annee_id=?", "e.statut <> 'inactif'"], [annee_id]
    if filiere_id:
        where.append("i.filiere_id=?")
        args.append(filiere_id)
    if niveau_id:
        where.append("i.niveau_id=?")
        args.append(niveau_id)
    if q:
        where.append("(e.matricule LIKE ? OR e.nom LIKE ? OR e.prenom LIKE ?)")
        args += [f"%{q}%"] * 3
    rows = [_enrichir(r) for r in c.execute(BASE_SQL + " WHERE " + " AND ".join(where) + " ORDER BY e.nom, e.prenom", args)]
    return [r for r in rows if r["statut"] == statut] if statut in STATUTS else rows


def totaux(rows):
    attendu = sum(r["du"] or 0 for r in rows)
    encaisse = sum(r["paye"] for r in rows)
    t = {"attendu": attendu, "encaisse": encaisse, "reste": sum(r["reste"] or 0 for r in rows),
         "taux": round(100 * encaisse / attendu, 1) if attendu else None, "effectif": len(rows)}
    for s in STATUTS:
        t[s] = sum(1 for r in rows if r["statut"] == s)
    return t


def paiements_de(c, ins_id):
    return c.execute("SELECT * FROM paiements WHERE inscription_id=? ORDER BY date, id", (ins_id,)).fetchall()


# ---------------------------------------------------------------- tarifs
def appliquer_tarif(c, ins_id):
    """Donne à l'inscription le tarif de sa classe si aucun montant n'est encore défini."""
    r = c.execute("SELECT annee_id, filiere_id, niveau_id, montant_du FROM inscriptions WHERE id=?", (ins_id,)).fetchone()
    if r and r["montant_du"] is None:
        t = c.execute("SELECT montant FROM tarifs WHERE annee_id=? AND filiere_id=? AND niveau_id=?",
                      (r["annee_id"], r["filiere_id"], r["niveau_id"])).fetchone()
        if t:
            c.execute("UPDATE inscriptions SET montant_du=? WHERE id=?", (t["montant"], ins_id))


def sauver_tarifs(c, user, annee_id, valeurs):
    """valeurs : {(filiere_id, niveau_id): texte}. Retourne (tarifs enregistrés, inscriptions mises à jour)."""
    nb_t = nb_i = 0
    for (f, n), texte in valeurs.items():
        ancien = c.execute("SELECT montant FROM tarifs WHERE annee_id=? AND filiere_id=? AND niveau_id=?",
                           (annee_id, f, n)).fetchone()
        if not texte.strip():
            if ancien:
                c.execute("DELETE FROM tarifs WHERE annee_id=? AND filiere_id=? AND niveau_id=?", (annee_id, f, n))
                historiser(c, user, "Suppression d'un tarif de scolarité", f"tarif:{annee_id}:{f}:{n}", f"{fmt(ancien['montant'])} -> -")
            continue
        m = lire_montant(texte, "Le tarif")
        c.execute("""INSERT INTO tarifs(annee_id, filiere_id, niveau_id, montant) VALUES(?,?,?,?)
                     ON CONFLICT(annee_id, filiere_id, niveau_id) DO UPDATE SET montant=excluded.montant""",
                  (annee_id, f, n, m))
        nb_t += 1
        if not ancien or ancien["montant"] != m:
            historiser(c, user, "Modification d'un tarif de scolarité", f"tarif:{annee_id}:{f}:{n}",
                       f"{fmt(ancien['montant']) if ancien else '-'} -> {fmt(m)} {DEVISE}")
        nb_i += c.execute("UPDATE inscriptions SET montant_du=? WHERE annee_id=? AND filiere_id=? AND niveau_id=? "
                          "AND montant_du IS NULL", (m, annee_id, f, n)).rowcount
    return nb_t, nb_i


# ---------------------------------------------------------------- paiements
def enregistrer_paiement(c, user, ins_id, montant, date_paiement, mode, reference="", motif=""):
    s = situation(c, ins_id)
    if not s:
        raise ValueError("Inscription introuvable.")
    if not s["du"]:
        raise ValueError("Définissez d'abord le montant de la scolarité (page Tarifs, ou « Modifier le montant dû »).")
    if montant > s["reste"]:
        raise ValueError(f"Le montant dépasse le reste à payer ({fmt(s['reste'])} {DEVISE}).")
    if mode not in MODES:
        raise ValueError("Choisissez un mode de paiement.")
    d = date_paiement or date.today().isoformat()
    if d > date.today().isoformat():
        raise ValueError("La date du paiement ne peut pas être dans le futur.")
    cur = c.execute("""INSERT INTO paiements(inscription_id, montant, date, mode, reference, motif, saisi_par,
                       saisi_par_nom, cree_le) VALUES(?,?,?,?,?,?,?,?,?)""",
                    (ins_id, montant, d, mode, reference, motif, user["id"], f"{user['nom']} {user['prenom']}".strip(), maintenant()))
    numero = f"REC-{d[:4]}-{cur.lastrowid:05d}"
    c.execute("UPDATE paiements SET numero=? WHERE id=?", (numero, cur.lastrowid))
    historiser(c, user, "Enregistrement d'un paiement", f"inscription:{ins_id}",
               f"{numero} : {fmt(montant)} {DEVISE} ({mode}) - {s['matricule']} {s['nom']} - reste {fmt(s['reste'] - montant)}")
    return cur.lastrowid


def annuler_paiement(c, user, pid, motif):
    p = c.execute("SELECT * FROM paiements WHERE id=?", (pid,)).fetchone()
    if not p:
        raise ValueError("Paiement introuvable.")
    if p["annule"]:
        raise ValueError("Ce paiement est déjà annulé.")
    if not motif.strip():
        raise ValueError("Le motif de l'annulation est obligatoire.")
    c.execute("UPDATE paiements SET annule=1, motif_annulation=?, annule_par=?, annule_le=? WHERE id=?",
              (motif.strip(), f"{user['nom']} {user['prenom']}".strip(), maintenant(), pid))
    historiser(c, user, "Annulation d'un paiement", f"inscription:{p['inscription_id']}",
               f"{p['numero']} : {fmt(p['montant'])} {DEVISE} | Motif : {motif.strip()}")
    return p["inscription_id"]


def definir_montant_du(c, user, ins_id, montant, motif):
    s = situation(c, ins_id)
    if not s:
        raise ValueError("Inscription introuvable.")
    if not motif.strip():
        raise ValueError("Indiquez le motif du changement (bourse, remise, correction...).")
    if montant < s["paye"]:
        raise ValueError(f"Le montant ne peut pas être inférieur à ce qui est déjà payé ({fmt(s['paye'])} {DEVISE}).")
    c.execute("UPDATE inscriptions SET montant_du=? WHERE id=?", (montant, ins_id))
    historiser(c, user, "Modification du montant de scolarité dû", f"inscription:{ins_id}",
               f"{s['matricule']} {s['nom']} : {fmt(s['du']) if s['du'] else '-'} -> {fmt(montant)} {DEVISE} | Motif : {motif.strip()}")


def donnees_recu(c, pid):
    p = c.execute("SELECT * FROM paiements WHERE id=?", (pid,)).fetchone()
    if not p:
        return None
    s = situation(c, p["inscription_id"])
    cumul = c.execute("SELECT COALESCE(SUM(montant),0) FROM paiements WHERE inscription_id=? AND annule=0 AND id<=?",
                      (p["inscription_id"], pid)).fetchone()[0]
    du = s["du"] or 0
    return {"numero": p["numero"], "date": p["date"], "mode": p["mode"], "reference": p["reference"], "motif": p["motif"],
            "montant": p["montant"], "caissier": p["saisi_par_nom"], "annule": bool(p["annule"]),
            "motif_annulation": p["motif_annulation"], "du": du, "cumul": cumul, "reste": max(du - cumul, 0),
            "statut": statut_paiement(du, cumul), "nom": s["nom"], "prenom": s["prenom"], "matricule": s["matricule"],
            "filiere": s["filiere"], "niveau": s["niveau"], "annee": s["annee"]}
