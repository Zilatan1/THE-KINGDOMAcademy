# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - démarrage du serveur.

Utilisation :
    python run.py                       démarre l'application (http://localhost:8000)
    python run.py --port 8080           autre port
    python run.py --local               accessible seulement depuis cet ordinateur
    python run.py --reset-password ID   réinitialise le mot de passe du compte ID (console)
"""
import argparse
import getpass
import os
import socket
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sm_db      # noqa: E402
import sm_pages   # noqa: E402,F401  (enregistre les pages)
import sm_pages_scolarite   # noqa: E402,F401  (inscriptions, scolarité, cartes)
import sm_pdf     # noqa: E402
import sm_web     # noqa: E402


def ip_locale():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def reinitialiser(identifiant):
    sm_db.init_db()
    with sm_db.db() as c:
        u = c.execute("SELECT * FROM utilisateurs WHERE identifiant=?", (identifiant,)).fetchone()
        if not u:
            print("Compte introuvable :", identifiant)
            return
        m1 = getpass.getpass("Nouveau mot de passe (8 caractères min., lettres et chiffres) : ")
        m2 = getpass.getpass("Confirmez : ")
        err = sm_db.erreur_mdp(m1) or (None if m1 == m2 else "Les mots de passe ne correspondent pas.")
        if err:
            print(err)
            return
        c.execute("UPDATE utilisateurs SET mdp=?, mdp_a_changer=0, actif=1 WHERE id=?", (sm_db.hacher(m1), u["id"]))
        c.execute("DELETE FROM sessions WHERE utilisateur_id=?", (u["id"],))
        sm_db.historiser(c, None, "Mot de passe réinitialisé en console", "compte", identifiant)
    print("Mot de passe modifié pour", identifiant)


def main():
    ap = argparse.ArgumentParser(description="SHAK'S MAX SCHOOL MANAGER")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--local", action="store_true", help="n'accepter que les connexions de cet ordinateur")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--reset-password", metavar="IDENTIFIANT")
    a = ap.parse_args()
    if a.reset_password:
        return reinitialiser(a.reset_password)
    sm_db.init_db()
    try:
        sm_db.sauvegarde_auto()
    except Exception:
        pass
    hote = "127.0.0.1" if a.local else "0.0.0.0"
    try:
        srv = ThreadingHTTPServer((hote, a.port), sm_web.Handler)
    except OSError:
        print(f"Le port {a.port} est déjà utilisé. Essayez : python run.py --port {a.port + 1}")
        return
    srv.daemon_threads = True
    print("=" * 62)
    print("  SHAK'S MAX SCHOOL MANAGER est démarré")
    print(f"  Sur cet ordinateur :       http://localhost:{a.port}")
    if not a.local:
        print(f"  Téléphone / tablette (même Wi-Fi) : http://{ip_locale()}:{a.port}")
    if not sm_pdf.DISPONIBLE:
        print("  ATTENTION : module PDF absent. Lancez INSTALLER.bat (pip install reportlab pillow).")
    print("  Pour arrêter : fermez cette fenêtre (ou Ctrl + C).")
    print("=" * 62)
    if not a.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{a.port}")).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt.")


if __name__ == "__main__":
    main()
