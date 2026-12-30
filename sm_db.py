# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - base de données, sécurité, historique, photos, sauvegardes."""
import hashlib
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("SHAKS_DATA_DIR") or os.path.join(BASE_DIR, "donnees")
DB_PATH = os.path.join(DATA_DIR, "shaks_max.db")
PHOTOS_DIR = os.path.join(DATA_DIR, "photos")
SAUV_DIR = os.path.join(DATA_DIR, "sauvegardes")

SCHEMA = """
CREATE TABLE IF NOT EXISTS utilisateurs(
    id INTEGER PRIMARY KEY,
    identifiant TEXT UNIQUE NOT NULL COLLATE NOCASE,
    mdp TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin','enseignant')),
    titre TEXT,
    nom TEXT NOT NULL,
    prenom TEXT NOT NULL DEFAULT '',
    matricule TEXT, telephone TEXT, email TEXT, fonction TEXT, specialite TEXT, photo TEXT,
    actif INTEGER NOT NULL DEFAULT 1,
    mdp_a_changer INTEGER NOT NULL DEFAULT 0,
    cree_le TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_util_matricule ON utilisateurs(matricule)
    WHERE matricule IS NOT NULL AND matricule <> '';
CREATE TABLE IF NOT EXISTS filieres(
    id INTEGER PRIMARY KEY, code TEXT, nom TEXT UNIQUE NOT NULL, actif INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS niveaux(
    id INTEGER PRIMARY KEY, nom TEXT UNIQUE NOT NULL, ordre INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS annees(
    id INTEGER PRIMARY KEY, libelle TEXT UNIQUE NOT NULL, active INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS semestres(
    id INTEGER PRIMARY KEY,
    annee_id INTEGER NOT NULL REFERENCES annees(id) ON DELETE CASCADE,
    numero INTEGER NOT NULL CHECK(numero IN (1,2)),
    statut TEXT NOT NULL DEFAULT 'ferme' CHECK(statut IN ('ferme','ouvert','cloture')),
    saisie_debut TEXT, saisie_fin TEXT,
    UNIQUE(annee_id, numero));
CREATE TABLE IF NOT EXISTS etudiants(
    id INTEGER PRIMARY KEY,
    matricule TEXT UNIQUE NOT NULL,
    nom TEXT NOT NULL, prenom TEXT NOT NULL,
    sexe TEXT CHECK(sexe IN ('M','F')),
    date_naissance TEXT, lieu_naissance TEXT, telephone TEXT, email TEXT, tuteur TEXT, photo TEXT,
    statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','suspendu','diplome','abandon','inactif')),
    date_inscription TEXT);
CREATE TABLE IF NOT EXISTS inscriptions(
    id INTEGER PRIMARY KEY,
    etudiant_id INTEGER NOT NULL REFERENCES etudiants(id) ON DELETE CASCADE,
    annee_id INTEGER NOT NULL REFERENCES annees(id),
    filiere_id INTEGER NOT NULL REFERENCES filieres(id),
    niveau_id INTEGER NOT NULL REFERENCES niveaux(id),
    groupe TEXT NOT NULL DEFAULT '',
    date_inscription TEXT,
    montant_du INTEGER,
    UNIQUE(etudiant_id, annee_id));
CREATE TABLE IF NOT EXISTS tarifs(
    id INTEGER PRIMARY KEY,
    annee_id INTEGER NOT NULL REFERENCES annees(id) ON DELETE CASCADE,
    filiere_id INTEGER NOT NULL REFERENCES filieres(id) ON DELETE CASCADE,
    niveau_id INTEGER NOT NULL REFERENCES niveaux(id) ON DELETE CASCADE,
    montant INTEGER NOT NULL CHECK(montant > 0),
    UNIQUE(annee_id, filiere_id, niveau_id));
CREATE TABLE IF NOT EXISTS paiements(
    id INTEGER PRIMARY KEY,
    inscription_id INTEGER NOT NULL REFERENCES inscriptions(id) ON DELETE CASCADE,
    montant INTEGER NOT NULL CHECK(montant > 0),
    date TEXT NOT NULL, mode TEXT NOT NULL, reference TEXT, motif TEXT,
    numero TEXT UNIQUE,
    saisi_par INTEGER, saisi_par_nom TEXT, cree_le TEXT NOT NULL,
    annule INTEGER NOT NULL DEFAULT 0, motif_annulation TEXT, annule_par TEXT, annule_le TEXT);
CREATE INDEX IF NOT EXISTS ix_paiements_ins ON paiements(inscription_id);
CREATE TABLE IF NOT EXISTS matieres(
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL, nom TEXT NOT NULL,
    filiere_id INTEGER NOT NULL REFERENCES filieres(id),
    niveau_id INTEGER NOT NULL REFERENCES niveaux(id),
    coef REAL NOT NULL CHECK(coef > 0),
    actif INTEGER NOT NULL DEFAULT 1,
    UNIQUE(code, filiere_id, niveau_id),
    UNIQUE(nom, filiere_id, niveau_id));
CREATE TABLE IF NOT EXISTS affectations(
    matiere_id INTEGER NOT NULL REFERENCES matieres(id) ON DELETE CASCADE,
    enseignant_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
    responsable INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(matiere_id, enseignant_id));
CREATE TABLE IF NOT EXISTS saisies(
    id INTEGER PRIMARY KEY,
    annee_id INTEGER NOT NULL REFERENCES annees(id) ON DELETE CASCADE,
    semestre INTEGER NOT NULL CHECK(semestre IN (1,2)),
    matiere_id INTEGER NOT NULL REFERENCES matieres(id) ON DELETE CASCADE,
    statut TEXT NOT NULL DEFAULT 'brouillon' CHECK(statut IN ('brouillon','soumis','valide','correction')),
    commentaire TEXT,
    soumis_par INTEGER, soumis_le TEXT, valide_par INTEGER, valide_le TEXT,
    UNIQUE(annee_id, semestre, matiere_id));
CREATE TABLE IF NOT EXISTS notes(
    id INTEGER PRIMARY KEY,
    inscription_id INTEGER NOT NULL REFERENCES inscriptions(id) ON DELETE CASCADE,
    matiere_id INTEGER NOT NULL REFERENCES matieres(id) ON DELETE CASCADE,
    semestre INTEGER NOT NULL CHECK(semestre IN (1,2)),
    tpe REAL CHECK(tpe BETWEEN 0 AND 20),
    cc REAL CHECK(cc BETWEEN 0 AND 20),
    examen REAL CHECK(examen BETWEEN 0 AND 20),
    abs_tpe INTEGER NOT NULL DEFAULT 0, abs_cc INTEGER NOT NULL DEFAULT 0, abs_examen INTEGER NOT NULL DEFAULT 0,
    UNIQUE(inscription_id, matiere_id, semestre));
CREATE TABLE IF NOT EXISTS parametres(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS historique(
    id INTEGER PRIMARY KEY, date TEXT NOT NULL, utilisateur_id INTEGER, utilisateur TEXT NOT NULL,
    action TEXT NOT NULL, entite TEXT NOT NULL DEFAULT '', details TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS sessions(
    jeton TEXT PRIMARY KEY, utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
    csrf TEXT NOT NULL, cree_le TEXT NOT NULL, dernier_acces TEXT NOT NULL, ip TEXT, flash TEXT);
CREATE TABLE IF NOT EXISTS tentatives(cle TEXT NOT NULL, date TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_notes_ins ON notes(inscription_id);
CREATE INDEX IF NOT EXISTS ix_notes_mat ON notes(matiere_id, semestre);
CREATE INDEX IF NOT EXISTS ix_insc_classe ON inscriptions(annee_id, filiere_id, niveau_id);
CREATE INDEX IF NOT EXISTS ix_hist_date ON historique(date);
"""

PARAM_DEFAUT = {
    "poids_tpe": "20", "poids_cc": "30", "poids_examen": "50",
    "arrondi": "2", "regle_absence": "zero", "regle_manquante": "ignorer",
    "seuil_admission": "10", "exiger_validation_bulletin": "1",
    "parametres_confirmes": "0", "confirme_par": "", "confirme_le": "",
    "nom_etablissement": "INSTITUT SUPÉRIEUR SHAK'S MAX", "sigle": "SHAK'S MAX",
    "adresse": "Ebolowa, Cameroun", "telephone": "", "signataire": "Le Directeur",
}


def maintenant():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def db():
    os.makedirs(DATA_DIR, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def param(c, cle):
    r = c.execute("SELECT valeur FROM parametres WHERE cle=?", (cle,)).fetchone()
    return r["valeur"] if r else PARAM_DEFAUT.get(cle, "")


def set_param(c, cle, valeur):
    c.execute("INSERT OR REPLACE INTO parametres(cle, valeur) VALUES(?,?)", (cle, str(valeur)))


def creer_annee(c, libelle, premiere=False):
    cur = c.execute("INSERT INTO annees(libelle, active) VALUES(?,?)", (libelle, 1 if premiere else 0))
    for n in (1, 2):
        c.execute("INSERT INTO semestres(annee_id, numero, statut) VALUES(?,?,?)",
                  (cur.lastrowid, n, "ouvert" if (premiere and n == 1) else "ferme"))
    return cur.lastrowid


def init_db():
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    os.makedirs(SAUV_DIR, exist_ok=True)
    with db() as c:
        c.executescript(SCHEMA)
        # migration : bases créées avant le module scolarité
        if "montant_du" not in {r["name"] for r in c.execute("PRAGMA table_info(inscriptions)")}:
            c.execute("ALTER TABLE inscriptions ADD COLUMN montant_du INTEGER")
        for k, v in PARAM_DEFAUT.items():
            c.execute("INSERT OR IGNORE INTO parametres(cle, valeur) VALUES(?,?)", (k, v))
        if c.execute("SELECT COUNT(*) FROM niveaux").fetchone()[0] == 0:
            for i, n in enumerate(("Première année", "Deuxième année", "Troisième année"), start=1):
                c.execute("INSERT INTO niveaux(nom, ordre) VALUES(?,?)", (n, i))
        if c.execute("SELECT COUNT(*) FROM filieres").fetchone()[0] == 0:
            for code, f in (("RS", "Réseau et Sécurité"), ("COMPTA", "Comptabilité"), ("BF", "Banque et finance"),
                            ("GMH", "Gestion management hôtelier"), ("GC", "Génie culinaire"),
                            ("IIA", "Informatique industrielle et automatique")):
                c.execute("INSERT INTO filieres(code, nom) VALUES(?,?)", (code, f))
        if c.execute("SELECT COUNT(*) FROM annees").fetchone()[0] == 0:
            creer_annee(c, "2026-2027", premiere=True)


def annee_active(c):
    r = c.execute("SELECT * FROM annees WHERE active=1 ORDER BY id DESC LIMIT 1").fetchone()
    return r or c.execute("SELECT * FROM annees ORDER BY id DESC LIMIT 1").fetchone()


# ---------------------------------------------------------------- mots de passe
def hacher(mdp, sel=None):
    sel = sel or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", mdp.encode("utf-8"), bytes.fromhex(sel), 200_000).hex()
    return f"{sel}${h}"


def verifier(mdp, stocke):
    try:
        sel, h = stocke.split("$")
    except ValueError:
        return False
    return secrets.compare_digest(hacher(mdp, sel).split("$")[1], h)


def erreur_mdp(mdp):
    if len(mdp) < 8:
        return "Le mot de passe doit contenir au moins 8 caractères."
    if not re.search(r"[A-Za-z]", mdp) or not re.search(r"\d", mdp):
        return "Le mot de passe doit contenir au moins une lettre et un chiffre."
    return None


def mdp_temporaire():
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(9)) + str(secrets.randbelow(90) + 10)


def creer_utilisateur(c, identifiant, mdp, role, nom, prenom="", titre=None, a_changer=0, **extra):
    champs = {"identifiant": identifiant.strip(), "mdp": hacher(mdp), "role": role, "titre": titre,
              "nom": nom.strip(), "prenom": prenom.strip(), "mdp_a_changer": a_changer, "cree_le": maintenant()}
    champs.update(extra)
    cols = ",".join(champs)
    cur = c.execute(f"INSERT INTO utilisateurs({cols}) VALUES({','.join('?' * len(champs))})",
                    tuple(champs.values()))
    return cur.lastrowid


def nom_complet(u):
    return f"{u['nom']} {u['prenom']}".strip()


# ---------------------------------------------------------------- historique
def historiser(c, user, action, entite="", details=""):
    c.execute("INSERT INTO historique(date, utilisateur_id, utilisateur, action, entite, details) "
              "VALUES(?,?,?,?,?,?)",
              (maintenant(), user["id"] if user else None, nom_complet(user) if user else "Système",
               action, entite, details))


# ---------------------------------------------------------------- photos et logo
def _type_image(data):
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return None


def enregistrer_photo(data, prefixe):
    if not data:
        return None
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("La photo dépasse 2 Mo.")
    ext = _type_image(data)
    if not ext:
        raise ValueError("La photo doit être au format JPEG ou PNG.")
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    nom = f"{prefixe}_{secrets.token_hex(6)}.{ext}"
    with open(os.path.join(PHOTOS_DIR, nom), "wb") as f:
        f.write(data)
    return nom


def chemin_photo(nom):
    if not nom or not re.fullmatch(r"[A-Za-z0-9_.-]+", nom):
        return None
    p = os.path.join(PHOTOS_DIR, nom)
    return p if os.path.isfile(p) else None


def supprimer_photo(nom):
    p = chemin_photo(nom)
    if p:
        try:
            os.remove(p)
        except OSError:
            pass


def chemin_logo():
    for n in ("logo.png", "logo.jpg", "logo.jpeg"):
        p = os.path.join(DATA_DIR, n)
        if os.path.isfile(p):
            return p
    return None


def enregistrer_logo(data):
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("Le logo dépasse 2 Mo.")
    ext = _type_image(data)
    if not ext:
        raise ValueError("Le logo doit être au format JPEG ou PNG.")
    for n in ("logo.png", "logo.jpg", "logo.jpeg"):
        try:
            os.remove(os.path.join(DATA_DIR, n))
        except OSError:
            pass
    with open(os.path.join(DATA_DIR, f"logo.{ext}"), "wb") as f:
        f.write(data)


# ---------------------------------------------------------------- sauvegardes
def sauvegarder(prefixe="shaks_max"):
    os.makedirs(SAUV_DIR, exist_ok=True)
    base_nom = f"{prefixe}_{datetime.now():%Y%m%d_%H%M%S}"
    nom, i = base_nom + ".db", 1
    while os.path.exists(os.path.join(SAUV_DIR, nom)):
        i += 1
        nom = f"{base_nom}_{i}.db"
    src, dst = sqlite3.connect(DB_PATH), sqlite3.connect(os.path.join(SAUV_DIR, nom))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return nom


def lister_sauvegardes():
    if not os.path.isdir(SAUV_DIR):
        return []
    res = []
    for f in sorted(os.listdir(SAUV_DIR), reverse=True):
        p = os.path.join(SAUV_DIR, f)
        if f.endswith(".db") and os.path.isfile(p):
            res.append({"nom": f, "taille": os.path.getsize(p),
                        "date": datetime.fromtimestamp(os.path.getmtime(p)).strftime("%d/%m/%Y %H:%M")})
    return res


def sauvegarde_auto(garder=30):
    """Une sauvegarde par jour (au premier démarrage ou à la première connexion du jour)."""
    jour = datetime.now().strftime("%Y%m%d")
    if not any(f["nom"].startswith(f"shaks_max_{jour}") for f in lister_sauvegardes()):
        sauvegarder()
    auto = [f for f in lister_sauvegardes() if f["nom"].startswith("shaks_max_")]
    for f in auto[garder:]:
        try:
            os.remove(os.path.join(SAUV_DIR, f["nom"]))
        except OSError:
            pass


def chemin_sauvegarde(nom):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.db", nom or ""):
        return None
    p = os.path.join(SAUV_DIR, nom)
    return p if os.path.isfile(p) else None


def restaurer(chemin):
    t = sqlite3.connect(chemin)
    try:
        tables = {r[0] for r in t.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.DatabaseError:
        raise ValueError("Ce fichier n'est pas une sauvegarde valide.")
    finally:
        t.close()
    if not {"utilisateurs", "etudiants", "notes", "parametres"} <= tables:
        raise ValueError("Ce fichier n'est pas une sauvegarde de SHAK'S MAX SCHOOL MANAGER.")
    sauvegarder("avant_restauration")
    src, dst = sqlite3.connect(chemin), sqlite3.connect(DB_PATH)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
