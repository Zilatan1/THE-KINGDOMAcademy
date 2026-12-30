# -*- coding: utf-8 -*-
"""SHAK'S MAX SCHOOL MANAGER - interface : charte graphique, mise en page, composants HTML."""
from html import escape as h

import sm_db

CSS = """
:root{--bleu:#0B1F4B;--bleu2:#17316F;--or:#D4A017;--orc:#F8EBBE;--gris:#F3F5FA;--txt:#1B2437;--rouge:#B3261E;--vert:#1E7B4A}
*{box-sizing:border-box}
body{margin:0;font-family:"Segoe UI",Roboto,Arial,sans-serif;color:var(--txt);background:var(--gris);font-size:15px}
a{color:var(--bleu2)}
.app{display:flex;min-height:100vh}
.side{width:250px;background:var(--bleu);color:#fff;display:flex;flex-direction:column;position:sticky;top:0;height:100vh;overflow-y:auto;flex-shrink:0}
.side .marque{padding:20px 16px 10px;text-align:center}
.side .marque img,.side .marque svg{width:74px;height:74px;border-radius:50%;background:#fff;object-fit:contain}
.side .marque b{display:block;color:var(--or);font-size:17px;margin-top:8px}
.side .marque small{color:#9FB0D6}
.side .moi{padding:8px 16px 12px;border-bottom:2px solid var(--or);font-size:13px;text-align:center}
.side nav{padding:8px 0;flex:1}
.side nav .grp{padding:10px 18px 4px;color:#9FB0D6;font-size:11px;text-transform:uppercase;letter-spacing:.08em}
.side nav a{display:block;padding:10px 18px;color:#fff;text-decoration:none;border-left:4px solid transparent}
.side nav a:hover{background:var(--bleu2)}
.side nav a.actif{background:var(--bleu2);border-left-color:var(--or);color:var(--or);font-weight:600}
.side form{padding:12px 16px}
.main{flex:1;min-width:0}
.top{background:var(--bleu);color:#fff;display:flex;align-items:center;gap:12px;padding:0 20px;height:58px;border-bottom:3px solid var(--or)}
.top h1{font-size:19px;margin:0;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.top .who{font-size:13px;color:#cfd8f0;white-space:nowrap}
.burger{display:none;font-size:26px;cursor:pointer;color:var(--or)}
.menu-toggle,.overlay{display:none}
.content{padding:20px;max-width:1400px}
.card{background:#fff;border-radius:10px;padding:16px;margin-bottom:16px;box-shadow:0 1px 4px rgba(11,31,75,.1)}
.card h2{margin:0 0 12px;font-size:17px;color:var(--bleu);border-bottom:2px solid var(--or);padding-bottom:6px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:16px}
.stat{background:var(--bleu);color:#fff;border-radius:10px;padding:14px;text-align:center}
.stat b{display:block;font-size:28px;color:var(--or)}
.stat span{font-size:13px}
.btn{display:inline-block;border:0;border-radius:8px;padding:9px 16px;font-size:14px;font-weight:600;cursor:pointer;text-decoration:none;background:var(--or);color:var(--bleu);margin:2px 4px 2px 0}
.btn:hover{filter:brightness(1.07)}
.btn-bleu{background:var(--bleu);color:#fff}.btn-rouge{background:var(--rouge);color:#fff}.btn-vert{background:var(--vert);color:#fff}
.btn-gris{background:#dfe4f0;color:var(--bleu)}.btn-sm{padding:5px 10px;font-size:13px}
.barre{display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end;margin-bottom:12px}
.table-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch}
table.t{width:100%;border-collapse:collapse;background:#fff}
table.t th{background:var(--bleu);color:#fff;padding:8px 10px;text-align:left;font-size:13px;white-space:nowrap}
table.t td{padding:7px 10px;border-bottom:1px solid #e3e7f0;vertical-align:middle}
table.t tr:nth-child(even) td{background:#f6f8fc}
table.t tr:hover td{background:var(--orc)}
table.t td.c,table.t th.c{text-align:center}
tr.top3 td{background:var(--orc)!important}
.badge{display:inline-block;padding:2px 9px;border-radius:12px;font-size:12px;font-weight:600;white-space:nowrap}
.b-ok{background:#d9f2e3;color:#0e5a32}.b-warn{background:#fdecc8;color:#7a5200}.b-bad{background:#fbdcd9;color:#8e1f18}
.b-info{background:#dbe5fb;color:#17316F}.b-gray{background:#e6e9f0;color:#444}
.form-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}
.champ label{display:block;font-weight:600;font-size:13px;margin-bottom:3px;color:var(--bleu)}
.champ input,.champ select,.champ textarea{width:100%;padding:9px 10px;border:1px solid #b9c2d8;border-radius:8px;font-size:16px;font-family:inherit;background:#fff}
.champ small{color:#667}
.flash{padding:11px 14px;border-radius:8px;margin-bottom:14px;font-weight:600}
.flash.ok{background:#d9f2e3;color:#0e5a32}.flash.err{background:#fbdcd9;color:#8e1f18}.flash.info{background:#dbe5fb;color:#17316F}
.alerte{background:#fff7dd;border-left:5px solid var(--or);padding:10px 14px;border-radius:6px;margin-bottom:14px}
.grille-notes input{width:76px;padding:6px;text-align:center;border:1px solid #b9c2d8;border-radius:6px;font-size:16px}
.grille-notes input.err{border-color:var(--rouge);background:#fbdcd9}
.grille-notes th:nth-child(2),.grille-notes td:nth-child(2){position:sticky;left:0;background:#fff;z-index:1}
.grille-notes td.moy{font-weight:700;color:var(--bleu)}
.photo{width:44px;height:54px;object-fit:cover;border-radius:4px;background:#dfe4f0}
.photo-gd{width:130px;height:160px;object-fit:cover;border-radius:8px;border:2px solid var(--or)}
.cols2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.kv{display:grid;grid-template-columns:150px 1fr;gap:6px 12px}.kv dt{font-weight:600;color:var(--bleu)}.kv dd{margin:0}
.login{min-height:100vh;display:flex}
.login .g{flex:1;background:var(--bleu);color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:30px;text-align:center}
.login .g img,.login .g svg{width:130px;height:130px;border-radius:50%;background:#fff;object-fit:contain}
.login .g h1{font-size:28px;margin:18px 0 6px}.login .g .tr{width:90px;height:4px;background:var(--or);margin:10px auto}
.login .d{flex:1;background:#fff;display:flex;align-items:center;justify-content:center;padding:30px}
.login .box{width:100%;max-width:400px}
.login .box h2{color:var(--bleu);font-size:26px;margin:0 0 4px}
.espace{display:block;border-left:7px solid var(--or);background:var(--gris);padding:16px 20px;margin:10px 0;border-radius:6px;text-decoration:none;color:var(--bleu)}
.espace:hover{background:var(--orc)}.espace b{font-size:18px;display:block}.espace span{color:#555;font-size:14px}
.chart text{font-size:11px;fill:var(--bleu)}
@media(max-width:900px){
 .burger{display:block}
 .side{position:fixed;left:0;top:0;z-index:50;transform:translateX(-100%);transition:transform .2s}
 .menu-toggle:checked ~ .app .side{transform:translateX(0)}
 .menu-toggle:checked ~ .overlay{display:block;position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:40}
 .content{padding:12px}.cols2{grid-template-columns:1fr}
 .top .who{display:none}.login{flex-direction:column}.login .g{padding:24px 16px}
 .kv{grid-template-columns:1fr}.kv dt{margin-top:6px}
}
@media print{.side,.top,.barre,.btn,.no-print{display:none!important}.content{padding:0}body{background:#fff}}
"""

JS = """
document.addEventListener('submit',function(e){var m=e.target.getAttribute('data-confirm')||(e.submitter&&e.submitter.getAttribute('data-confirm'));if(m&&!confirm(m))e.preventDefault();});
document.addEventListener('click',function(e){var a=e.target.closest('a[data-confirm]');if(a&&!confirm(a.getAttribute('data-confirm')))e.preventDefault();});
(function(){
 var f=document.querySelector('[data-grille]');if(!f)return;
 var P=JSON.parse(f.getAttribute('data-params'));
 function val(t){t=t.trim().toLowerCase().replace(',','.');if(t==='')return {v:null,a:false};
  if(t==='abs'||t==='a'||t==='absent')return {v:null,a:true};var n=Number(t);
  if(isNaN(n)||n<0||n>20)return {err:true};return {v:n,a:false};}
 function calc(tr){var ins=tr.querySelectorAll('.note-in');var tot=0,poids=0,vide=true,err=false;
  ['tpe','cc','examen'].forEach(function(k,i){var r=val(ins[i].value);ins[i].classList.toggle('err',!!r.err);
   if(r.err){err=true;return;}if(r.a||r.v!==null)vide=false;var w=P[k];if(w<=0)return;
   if(r.a){if(P.abs==='zero')poids+=w;return;}
   if(r.v===null){if(P.man==='zero')poids+=w;return;}tot+=r.v*w;poids+=w;});
  var c=tr.querySelector('.moy');if(!c)return;
  c.textContent=(err||vide||!poids)?'-':(Math.round(tot/poids*Math.pow(10,P.arr))/Math.pow(10,P.arr)).toFixed(P.arr);}
 f.querySelectorAll('tbody tr').forEach(function(tr){calc(tr);tr.addEventListener('input',function(){calc(tr);});});
 f.addEventListener('keydown',function(e){if(e.key!=='Enter'||!e.target.classList.contains('note-in'))return;e.preventDefault();
  var col=e.target.getAttribute('data-col');var l=[].slice.call(f.querySelectorAll('.note-in[data-col="'+col+'"]'));
  var i=l.indexOf(e.target);if(l[i+1]){l[i+1].focus();l[i+1].select();}});
})();
"""

SIGLE_SVG = ('<svg viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg"><circle cx="50" cy="50" r="46" '
             'fill="#D4A017" stroke="#0B1F4B" stroke-width="3"/><text x="50" y="62" text-anchor="middle" '
             'font-size="38" font-weight="700" font-family="Arial" fill="#0B1F4B">SM</text></svg>')


def logo_html():
    return '<img src="/logo" alt="Logo">' if sm_db.chemin_logo() else SIGLE_SVG


# ---------------------------------------------------------------- composants
def badge(texte, couleur="gray"):
    return f'<span class="badge b-{couleur}">{h(str(texte))}</span>'


STATUT_LOT = {"brouillon": ("Brouillon", "warn"), "soumis": ("Soumis", "info"), "valide": ("Validé", "ok"),
              "correction": ("Correction demandée", "bad"), None: ("Non commencé", "gray")}


def badge_lot(statut):
    t, c = STATUT_LOT.get(statut, STATUT_LOT[None])
    return badge(t, c)


def badge_decision(d):
    return badge(d, {"Admis": "ok", "Ajourné": "bad", "En attente": "warn"}.get(d, "gray"))


def csrf(req):
    return f'<input type="hidden" name="_csrf" value="{h(req.csrf)}">'


def champ(nom, label, valeur="", type="text", options=None, requis=False, aide="", extra=""):
    valeur = "" if valeur is None else valeur
    req = " required" if requis else ""
    etoile = " *" if requis else ""
    if options is not None:
        opts = "".join(f'<option value="{h(str(v))}"{" selected" if str(v) == str(valeur) else ""}>{h(str(l))}</option>'
                       for v, l in options)
        ctrl = f'<select id="{nom}" name="{nom}"{req} {extra}>{opts}</select>'
    elif type == "textarea":
        ctrl = f'<textarea id="{nom}" name="{nom}" rows="3"{req} {extra}>{h(str(valeur))}</textarea>'
    else:
        ctrl = f'<input id="{nom}" name="{nom}" type="{type}" value="{h(str(valeur))}"{req} {extra}>'
    a = f"<small>{h(aide)}</small>" if aide else ""
    return f'<div class="champ"><label for="{nom}">{h(label)}{etoile}</label>{ctrl}{a}</div>'


def table(entetes, lignes, classes=None, vide="Aucun enregistrement.", classes_lignes=None):
    """lignes : liste de listes de cellules (HTML déjà sûr). classes : classes CSS de colonnes (ex. 'c')."""
    if not lignes:
        return f'<p class="no-data">{h(vide)}</p>'
    classes = classes or [""] * len(entetes)
    th = "".join(f'<th class="{c}">{h(e)}</th>' for e, c in zip(entetes, classes))
    cl = classes_lignes or [""] * len(lignes)
    tr = "".join(f'<tr class="{k}">' + "".join(f'<td class="{c}">{cell}</td>' for cell, c in zip(l, classes)) + "</tr>"
                 for l, k in zip(lignes, cl))
    return f'<div class="table-wrap"><table class="t"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def bouton_post(req, action, texte, classe="btn btn-sm", confirmer=None, champs=None):
    conf = f' data-confirm="{h(confirmer)}"' if confirmer else ""
    cach = "".join(f'<input type="hidden" name="{h(k)}" value="{h(str(v))}">' for k, v in (champs or {}).items())
    return (f'<form method="post" action="{h(action)}" style="display:inline"{conf}>{csrf(req)}{cach}'
            f'<button class="{classe}">{h(texte)}</button></form>')


def barres_svg(donnees, largeur=420, hauteur=210, titre=""):
    if not donnees:
        return ""
    mx = max([v for _, v in donnees] + [1])
    n = len(donnees)
    lg = (largeur - 30) / n
    barres = []
    for i, (lib, v) in enumerate(donnees):
        hh = (hauteur - 70) * v / mx
        x = 20 + i * lg
        couleur = "#D4A017" if i % 2 == 0 else "#0B1F4B"
        barres.append(f'<rect x="{x:.1f}" y="{hauteur - 38 - hh:.1f}" width="{lg - 10:.1f}" height="{hh:.1f}" '
                      f'fill="{couleur}" rx="3"/><text x="{x + (lg - 10) / 2:.1f}" y="{hauteur - 43 - hh:.1f}" '
                      f'text-anchor="middle" font-weight="700">{v}</text>'
                      f'<text x="{x + (lg - 10) / 2:.1f}" y="{hauteur - 22}" text-anchor="middle">{h(str(lib)[:14])}</text>')
    t = f'<text x="10" y="16" font-weight="700" font-size="13">{h(titre)}</text>' if titre else ""
    return (f'<svg class="chart" viewBox="0 0 {largeur} {hauteur}" width="100%" style="max-width:{largeur}px">'
            f'{t}{"".join(barres)}</svg>')


def barres_h_svg(donnees, largeur=460):
    """Barres horizontales : lisible même avec des noms de filières longs."""
    if not donnees:
        return ""
    mx = max([v for _, v in donnees] + [1])
    ligne, zone = 26, largeur - 215
    hauteur = ligne * len(donnees) + 8
    out = []
    for i, (lib, v) in enumerate(donnees):
        y = 4 + i * ligne
        w = max(zone * v / mx, 2 if v else 0)
        out.append(f'<text x="0" y="{y + 15}">{h(str(lib)[:30])}</text>'
                   f'<rect x="205" y="{y + 3}" width="{w:.1f}" height="16" rx="3" fill="{"#D4A017" if i % 2 == 0 else "#0B1F4B"}"/>'
                   f'<text x="{210 + w:.1f}" y="{y + 15}" font-weight="700">{v}</text>')
    return (f'<svg class="chart" viewBox="0 0 {largeur} {hauteur}" width="100%" style="max-width:{largeur}px">'
            f'{"".join(out)}</svg>')


# ---------------------------------------------------------------- mise en page
NAV_ADMIN = [
    ("Pilotage", [("/admin", "Tableau de bord"), ("/notes", "Notes et validation"), ("/resultats", "Résultats et bulletins")]),
    ("Gestion", [("/inscriptions", "Inscriptions et scolarité"), ("/etudiants", "Étudiants"), ("/enseignants", "Enseignants"), ("/filieres", "Filières"),
                 ("/niveaux", "Niveaux"), ("/matieres", "Matières"), ("/annees", "Années et semestres"),
                 ("/tarifs", "Tarifs de scolarité")]),
    ("Administration", [("/historique", "Historique"), ("/parametres", "Paramètres"), ("/comptes", "Comptes"),
                        ("/sauvegardes", "Sauvegardes")]),
]
NAV_ENS = [("Mon espace", [("/enseignant", "Mes matières"), ("/etudiants", "Liste des étudiants")])]


def layout(req, titre, contenu, actif=""):
    u = req.user
    nav = NAV_ADMIN if u["role"] == "admin" else NAV_ENS
    liens = ""
    for grp, items in nav:
        liens += f'<div class="grp">{h(grp)}</div>'
        for href, lib in items:
            cls = "actif" if (actif or req.path) == href or (href != "/admin" and req.path.startswith(href + "/")) else ""
            liens += f'<a class="{cls}" href="{href}">{h(lib)}</a>'
    liens += f'<div class="grp">Mon compte</div><a class="{"actif" if req.path == "/mon-compte" else ""}" href="/mon-compte">Mot de passe</a>'
    role = "Administration" if u["role"] == "admin" else "Enseignant"
    qui = f'{h(u["nom"])} {h(u["prenom"])}'.strip()
    flash = req.pop_flash()
    fl = ""
    if flash:
        fl = f'<div class="flash {h(flash[0])}">{h(flash[1])}</div>'
    with sm_db.db() as c:
        sigle = sm_db.param(c, "sigle")
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(titre)} - {h(sigle)} SCHOOL MANAGER</title><link rel="stylesheet" href="/static/app.css"></head>
<body><input type="checkbox" id="menu-toggle" class="menu-toggle">
<div class="app"><aside class="side"><div class="marque">{logo_html()}<b>{h(sigle)}</b><small>SCHOOL MANAGER</small></div>
<div class="moi">{qui}<br><small>{h(u.get("titre") or role)}</small></div><nav>{liens}</nav>
<form method="post" action="/deconnexion">{csrf(req)}<button class="btn btn-gris" style="width:100%">Se déconnecter</button></form></aside>
<div class="main"><header class="top"><label for="menu-toggle" class="burger">&#9776;</label><h1>{h(titre)}</h1>
<span class="who">{h(role)}</span></header><main class="content">{fl}{contenu}</main></div></div>
<label for="menu-toggle" class="overlay"></label><script src="/static/app.js"></script></body></html>"""


def page_publique(titre, contenu, sigle="SHAK'S MAX", nom="INSTITUT SUPÉRIEUR SHAK'S MAX"):
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{h(titre)} - {h(sigle)} SCHOOL MANAGER</title>
<link rel="stylesheet" href="/static/app.css"></head><body><div class="login"><div class="g">{logo_html()}
<h1>{h(nom)}</h1><div class="tr"></div><p style="color:#D4A017;font-size:18px;margin:4px">SCHOOL MANAGER</p>
<p style="color:#9FB0D6">Gestion scolaire, académique et administrative</p></div>
<div class="d"><div class="box">{contenu}</div></div></div></body></html>"""
