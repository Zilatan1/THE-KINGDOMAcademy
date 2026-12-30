# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - serveur web (stdlib), sessions, CSRF, contrôle des accès."""
import hashlib
import json
import mimetypes
import os
import re
import secrets
import sys
import traceback
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler

import sm_db
import sm_ui

ROUTES = []
IDLE = timedelta(hours=2)
MAXIMUM = timedelta(hours=12)
MAX_CORPS = 15 * 1024 * 1024
MAX_CORPS_RESTAURATION = 150 * 1024 * 1024


class Rep:
    def __init__(self, corps=b"", statut=200, ctype="text/html; charset=utf-8", entetes=None, flash=None):
        self.corps = corps.encode("utf-8") if isinstance(corps, str) else corps
        self.statut, self.ctype, self.entetes, self.flash, self.cookies = statut, ctype, entetes or [], flash, []


def redirect(url, flash=None):
    url = urllib.parse.quote(url, safe="/?&=%#:@+,;~!$'()*-._")   # accents et espaces des messages d'erreur
    return Rep(b"", 303, entetes=[("Location", url)], flash=flash)


def fichier(octets, ctype, nom=None, inline=False):
    e = []
    if nom:
        e.append(("Content-Disposition", f'{"inline" if inline else "attachment"}; filename="{nom}"'))
    return Rep(octets, 200, ctype, e)


class Req:
    def __init__(self, methode, chemin, query, form, multi, fichiers, cookies, ip):
        self.methode, self.path, self.query, self.form, self.multi = methode, chemin, query, form, multi
        self.fichiers, self.cookies, self.ip = fichiers, cookies, ip
        self.user, self.csrf, self.sid, self.params = None, "", None, ()

    def q(self, nom, defaut=""):
        return self.query.get(nom, defaut)

    def f(self, nom, defaut=""):
        return self.form.get(nom, defaut).strip()

    def entier(self, source, nom):
        try:
            return int(source.get(nom, "") or 0) or None
        except ValueError:
            return None

    def pop_flash(self):
        if not self.sid:
            return None
        with sm_db.db() as c:
            r = c.execute("SELECT flash FROM sessions WHERE jeton=?", (self.sid,)).fetchone()
            if r and r["flash"]:
                c.execute("UPDATE sessions SET flash=NULL WHERE jeton=?", (self.sid,))
                return json.loads(r["flash"])
        return None


def route(methode, motif, roles="any"):
    """roles : None = public ; 'any' = tout utilisateur connecté ; ('admin',) / ('enseignant',) = restreint."""
    def deco(fn):
        ROUTES.append((methode, re.compile("^" + motif + "$"), fn, roles))
        return fn
    return deco


def page(req, titre, contenu, actif="", statut=200):
    return Rep(sm_ui.layout(req, titre, contenu, actif), statut)


def erreur(req, statut, message):
    titres = {403: "Accès refusé", 404: "Page introuvable", 500: "Erreur"}
    if req.user:
        return page(req, titres.get(statut, "Erreur"), f'<div class="card"><p>{sm_ui.h(message)}</p>'
                    f'<a class="btn" href="/">Retour à l\'accueil</a></div>', statut=statut)
    return Rep(sm_ui.page_publique(titres.get(statut, "Erreur"), f"<h2>{sm_ui.h(titres.get(statut, 'Erreur'))}</h2>"
                                   f"<p>{sm_ui.h(message)}</p><a class='btn' href='/connexion'>Connexion</a>"), statut)


# ---------------------------------------------------------------- sessions
def _hash(jeton):
    return hashlib.sha256(jeton.encode()).hexdigest()


def creer_session(user_id, ip):
    jeton = secrets.token_urlsafe(32)
    with sm_db.db() as c:
        c.execute("DELETE FROM sessions WHERE cree_le < ?", ((datetime.now() - MAXIMUM).strftime("%Y-%m-%d %H:%M:%S"),))
        c.execute("INSERT INTO sessions(jeton, utilisateur_id, csrf, cree_le, dernier_acces, ip) VALUES(?,?,?,?,?,?)",
                  (_hash(jeton), user_id, secrets.token_urlsafe(24), sm_db.maintenant(), sm_db.maintenant(), ip))
    return jeton


def charger_session(req):
    jeton = req.cookies.get("sid")
    if not jeton:
        return
    h = _hash(jeton)
    with sm_db.db() as c:
        s = c.execute("SELECT * FROM sessions WHERE jeton=?", (h,)).fetchone()
        if not s:
            return
        now = datetime.now()
        cree = datetime.strptime(s["cree_le"], "%Y-%m-%d %H:%M:%S")
        dernier = datetime.strptime(s["dernier_acces"], "%Y-%m-%d %H:%M:%S")
        u = c.execute("SELECT * FROM utilisateurs WHERE id=? AND actif=1", (s["utilisateur_id"],)).fetchone()
        if now - cree > MAXIMUM or now - dernier > IDLE or not u:
            c.execute("DELETE FROM sessions WHERE jeton=?", (h,))
            return
        c.execute("UPDATE sessions SET dernier_acces=? WHERE jeton=?", (sm_db.maintenant(), h))
        req.user, req.csrf, req.sid = dict(u), s["csrf"], h


def fermer_session(req):
    if req.sid:
        with sm_db.db() as c:
            c.execute("DELETE FROM sessions WHERE jeton=?", (req.sid,))


def cookie_session(jeton, supprimer=False):
    if supprimer:
        return "sid=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
    return f"sid={jeton}; Path=/; HttpOnly; SameSite=Lax; Max-Age={int(MAXIMUM.total_seconds())}"


# ---------------------------------------------------------------- limitation des tentatives de connexion
def tentatives_recentes(cle):
    limite = (datetime.now() - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    with sm_db.db() as c:
        c.execute("DELETE FROM tentatives WHERE date < ?", (limite,))
        return c.execute("SELECT COUNT(*) FROM tentatives WHERE cle=?", (cle,)).fetchone()[0]


def noter_echec(cle):
    with sm_db.db() as c:
        c.execute("INSERT INTO tentatives(cle, date) VALUES(?,?)", (cle, sm_db.maintenant()))


def effacer_echecs(cle):
    with sm_db.db() as c:
        c.execute("DELETE FROM tentatives WHERE cle=?", (cle,))


# ---------------------------------------------------------------- analyse des requêtes
def parse_multipart(ctype, corps):
    m = re.search(r'boundary="?([^";]+)"?', ctype)
    form, multi, fichiers = {}, {}, {}
    if not m:
        return form, multi, fichiers
    sep = b"--" + m.group(1).encode()
    for part in corps.split(sep)[1:]:
        if part.startswith(b"--"):
            break
        part = part[2:] if part.startswith(b"\r\n") else part
        part = part[:-2] if part.endswith(b"\r\n") else part
        entete, _, contenu = part.partition(b"\r\n\r\n")
        nom = re.search(rb'name="([^"]*)"', entete)
        if not nom:
            continue
        nom = nom.group(1).decode("utf-8", "replace")
        fn = re.search(rb'filename="([^"]*)"', entete)
        if fn is not None:
            if fn.group(1):
                fichiers[nom] = (fn.group(1).decode("utf-8", "replace"), contenu)
        else:
            val = contenu.decode("utf-8", "replace")
            form.setdefault(nom, val)
            multi.setdefault(nom, []).append(val)
    return form, multi, fichiers


def lire_cookies(entete):
    res = {}
    for morceau in (entete or "").split(";"):
        if "=" in morceau:
            k, v = morceau.strip().split("=", 1)
            res[k] = v
    return res


def admin_existe():
    with sm_db.db() as c:
        return c.execute("SELECT 1 FROM utilisateurs WHERE role='admin' LIMIT 1").fetchone() is not None


SECURITE = [("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin"),
            ("Cache-Control", "no-store"),
            ("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                        "script-src 'self'; frame-ancestors 'none'; form-action 'self'")]


def log_erreur(texte):
    try:
        os.makedirs(sm_db.DATA_DIR, exist_ok=True)
        with open(os.path.join(sm_db.DATA_DIR, "erreurs.log"), "a", encoding="utf-8") as f:
            f.write(f"[{sm_db.maintenant()}] {texte}\n")
    except OSError:
        pass


def traiter(handler, methode):
    url = urllib.parse.urlsplit(handler.path)
    chemin = urllib.parse.unquote(url.path)
    query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query, keep_blank_values=True).items()}
    form, multi, fichiers = {}, {}, {}
    if methode == "POST":
        try:
            n = int(handler.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        limite = MAX_CORPS_RESTAURATION if chemin == "/sauvegardes/restaurer" else MAX_CORPS
        if n > limite:
            return Rep("Fichier trop volumineux.", 413, "text/plain; charset=utf-8")
        corps = handler.rfile.read(n) if n else b""
        ctype = handler.headers.get("Content-Type", "")
        if ctype.startswith("multipart/form-data"):
            form, multi, fichiers = parse_multipart(ctype, corps)
        else:
            parsed = urllib.parse.parse_qs(corps.decode("utf-8", "replace"), keep_blank_values=True)
            form = {k: v[0] for k, v in parsed.items()}
            multi = parsed
    req = Req(methode, chemin, query, form, multi, fichiers, lire_cookies(handler.headers.get("Cookie")),
              handler.client_address[0])
    try:
        rep = _dispatch(req)
    except PermissionError as e:
        rep = erreur(req, 403, str(e) or "Action non autorisée.")
    except Exception:
        log_erreur(traceback.format_exc())
        rep = erreur(req, 500, "Une erreur interne est survenue. Elle a été enregistrée.")
    if rep.flash and req.sid:
        with sm_db.db() as c:
            c.execute("UPDATE sessions SET flash=? WHERE jeton=?", (json.dumps(list(rep.flash)), req.sid))
    return rep


def _dispatch(req):
    if req.path == "/static/app.css":
        return Rep(sm_ui.CSS, 200, "text/css; charset=utf-8", [("Cache-Control", "max-age=300")])
    if req.path == "/static/app.js":
        return Rep(sm_ui.JS, 200, "application/javascript; charset=utf-8", [("Cache-Control", "max-age=300")])
    cible = None
    for methode, motif, fn, roles in ROUTES:
        m = motif.match(req.path)
        if m and methode == req.methode:
            cible, req.params = (fn, roles), m.groups()
            break
    if not cible:
        charger_session(req)
        return erreur(req, 404, "Cette page n'existe pas.")
    fn, roles = cible
    if not admin_existe() and req.path != "/installation":
        return redirect("/installation")
    charger_session(req)
    if roles is not None:
        if not req.user:
            return redirect("/connexion")
        if roles != "any" and req.user["role"] not in roles:
            raise PermissionError("Vous n'avez pas le droit d'accéder à cette fonction.")
        if req.user["mdp_a_changer"] and not req.path.startswith(("/mon-compte", "/deconnexion")):
            return redirect("/mon-compte", flash=("info", "Vous devez choisir un nouveau mot de passe."))
        if req.methode == "POST" and not secrets.compare_digest(req.form.get("_csrf", ""), req.csrf):
            raise PermissionError("Jeton de sécurité invalide. Rechargez la page et recommencez.")
    return fn(req, *req.params)


class Handler(BaseHTTPRequestHandler):
    server_version = "ShaksMax"
    sys_version = ""

    def _repondre(self, methode):
        rep = traiter(self, methode)
        self.send_response(rep.statut)
        self.send_header("Content-Type", rep.ctype)
        self.send_header("Content-Length", str(len(rep.corps)))
        deja = {k for k, _ in rep.entetes}
        for k, v in SECURITE:
            if k not in deja:
                self.send_header(k, v)
        for k, v in rep.entetes:
            self.send_header(k, v)
        for c in rep.cookies:
            self.send_header("Set-Cookie", c)
        self.end_headers()
        if methode != "HEAD":
            self.wfile.write(rep.corps)

    def do_GET(self):
        self._repondre("GET")

    def do_POST(self):
        self._repondre("POST")

    def log_message(self, fmt, *args):
        pass
