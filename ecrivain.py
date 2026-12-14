"""Amont du pipeline : un modèle écrit l'histoire à partir d'une commande de l'auteur.

    python ecrivain.py plan <dossier>      commande.json -> plan.json et plan.md, puis ARRÊT pour validation
    python ecrivain.py ecrire <dossier>    plan.json (relu ou corrigé par l'auteur) -> texte.md et rapport_ecriture.md
    python ecrivain.py reprendre <dossier> contrôle et réécriture d'un texte.md existant -> texte_repris.md

commande.json : age, pages, mots_par_page, ordre (« chronologique » ou « thème »), personnages, points (liste, dans
l'ordre), a_eviter, ton. texte.md prend la suite du pipeline : `python texte_auteur.py corriger <dossier>`.
L'écrivain (rôle `ecrivain`) et le contrôleur du récit (rôle `relecteur`) sont deux modèles différents.
"""
import json
import re
import sys
from pathlib import Path

import lisibilite
from llm import CONFIG, appeler_json, lire

ESSAIS = 3
TOURS_CONTROLE = 2
TOLERANCE = 0.3          # écart admis sur le nombre de mots par page


def commande(d):
    c = json.loads((d / "commande.json").read_text(encoding="utf-8"))
    manque = [k for k in ("age", "pages", "mots_par_page", "points") if k not in c]
    if manque:
        raise SystemExit(f"commande.json incomplète : {', '.join(manque)}")
    c.setdefault("ordre", "chronologique")
    if not c.get("genre"):
        print("commande.json : genre du livre absent (catégorie du livre, qui guide ce que les modèles proposent)", flush=True)
    return c


def en_texte(c):
    points = "\n".join(f"{i}. {p}" for i, p in enumerate(c["points"], 1))
    persos = ("\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(c["personnages"], 1))) if c.get("personnages") else " libres"
    return (f"## Commande\nÂge du lecteur : {c['age']} ans\nPages : {c['pages']}\nMots par page : environ {c['mots_par_page']}\n"
            f"Ordre : {c['ordre']}\nPersonnages :{persos}\n"
            f"Genre du livre : {c.get('genre', 'non précisé')}\nTon : {c.get('ton', 'libre')}\nÀ éviter : {', '.join(c.get('a_eviter', [])) or 'rien de particulier'}\n"
            f"Points obligatoires :\n{points}")


def defauts_plan(plan, c):
    pages = plan.get("pages") or []
    pb = [] if len(pages) == c["pages"] else [f"{len(pages)} pages au lieu de {c['pages']}"]
    pb += [f"la page {i} n'a aucun événement" for i, p in enumerate(pages, 1) if not str(p.get("evenements", "")).strip()]
    places = [n for p in pages for n in p.get("points") or []]
    pb += [f"le point {n} n'est placé sur aucune page" for n in range(1, len(c["points"]) + 1) if n not in places]
    if c["ordre"] == "chronologique" and places != sorted(places):
        pb.append("les points ne sont pas dans l'ordre de leur numéro")
    return pb


def faire_plan(d):
    c, retour = commande(d), ""
    for essai in range(1, ESSAIS + 1):
        plan = appeler_json(CONFIG["roles"]["ecrivain"], lire("agents/prompt_planificateur.md"), en_texte(c) + retour,
                            cles=("titre", "pages"), journal=str(d / "journal_ecriture"), etiquette=f"plan_e{essai}",
                            temperature=0.7, max_tokens=4000)
        pb = defauts_plan(plan, c)
        print(f"plan, essai {essai} : {'conforme' if not pb else ' ; '.join(pb)}", flush=True)
        if not pb:
            break
        retour = "\n\nTon plan précédent ne convient pas : " + " ; ".join(pb)
    (d / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    L = [f"# Plan : {plan['titre']}", ""] + ([f"**Défauts restants : {' ; '.join(pb)}**", ""] if pb else [])
    for p in plan["pages"]:
        L += [f"## Page {p.get('numero')} ({p.get('partie', '')})", p.get("evenements", ""),
              f"Points : {', '.join(map(str, p.get('points') or [])) or 'aucun'}", ""]
    (d / "plan.md").write_text("\n".join(L), encoding="utf-8")
    print(f"-> {d / 'plan.md'} : à relire ; corriger plan.json si besoin, puis `ecrire`.")


def plan_en_texte(plan):
    return "## Plan complet\n" + "\n".join(f"Page {p['numero']} : {p['evenements']}" for p in plan["pages"])


def ecrire_page(d, c, plan, textes, i, retours, etiquette):
    """Écrit la page i (à partir de 0) ; réessaie tant que le code trouve un défaut. Rend (texte, défauts restants)."""
    mots = c["mots_par_page"]
    avant = "\n\n".join(f"Page {k + 1} :\n{t}" for k, t in enumerate(textes[:i])) or "(aucune)"
    meilleur = None
    for essai in range(1, ESSAIS + 1):
        message = (f"{en_texte(c)}\n\n{plan_en_texte(plan)}\n\n## Pages déjà écrites\n{avant}\n\n"
                   f"## Page à écrire : la page {i + 1}\n{plan['pages'][i]['evenements']}{retours}")
        texte = str(appeler_json(CONFIG["roles"]["ecrivain"], lire("agents/prompt_ecrivain.md"), message, cles=("texte",),
                                 journal=str(d / "journal_ecriture"), etiquette=f"{etiquette}_p{i + 1}_e{essai}",
                                 temperature=0.7, max_tokens=2000)["texte"]).strip()
        pb = lisibilite.problemes(texte, c["age"], round(mots * (1 - TOLERANCE)), round(mots * (1 + TOLERANCE)),
                                  c.get("personnages", []))
        if "—" in texte or "–" in texte:
            pb.append("tiret cadratin ou demi-cadratin interdit")
        if meilleur is None or len(pb) < len(meilleur[1]):
            meilleur = (texte, pb)
        if not pb:
            break
        retours = f"\n\nTa version précédente :\n{texte}\nÀ corriger : " + " ; ".join(pb)
    return meilleur


def controler(d, c, textes, tour):
    histoire = "\n\n".join(f"## Page {i}\n{t}" for i, t in enumerate(textes, 1))
    try:
        r = appeler_json(CONFIG["roles"]["relecteur"], lire("agents/prompt_controleur_recit.md"), f"{en_texte(c)}\n\n{histoire}",
                         cles=("points", "defauts"), journal=str(d / "journal_ecriture"), etiquette=f"controle_t{tour}",
                         temperature=0.1, max_tokens=12000, reflexion=CONFIG["reflexion_relecteur"])
    except Exception as x:
        return None, str(x)                                     # non concluant : jamais validé ni planté
    defauts = []
    vus = {p.get("numero"): p for p in r["points"]}
    valide = lambda n: isinstance(n, int) and 0 < n <= len(textes)
    for n, point in enumerate(c["points"], 1):
        if not vus.get(n, {}).get("raconte"):
            page = vus.get(n, {}).get("page")
            defauts.append(([page if valide(page) else len(textes)], f"le point obligatoire n'est pas raconté : {point}"))
    for x in r["defauts"] or []:
        pages = sorted({n for n in x.get("pages") or [] if valide(n)})
        if pages:
            defauts.append((pages, str(x.get("defaut", ""))))
    return defauts, ""


def blocs(defauts):
    """Réunit les défauts dont les pages se recoupent : [(pages, défauts)]."""
    res = []
    for pages, texte in defauts:
        pages, textes = set(pages), [texte]
        for b in [b for b in res if b[0] & pages]:
            res.remove(b)
            pages |= b[0]
            textes += b[1]
        res.append((pages, textes))
    return sorted((sorted(p), t) for p, t in res)


def reviser_plan(d, c, plan, pages, pb, tour):
    """Nouveau plan pour un bloc de pages. Gardé seulement si le plan entier reste conforme, sinon l'ancien est conservé."""
    message = (f"{en_texte(c)}\n\n{plan_en_texte(plan)}\n\n## Pages à revoir : {', '.join(map(str, pages))}\n"
               f"## Défauts constatés\n" + "\n".join(f"- {x}" for x in pb))
    try:
        r = appeler_json(CONFIG["roles"]["ecrivain"], lire("agents/prompt_reviseur_plan.md"), message, cles=("pages",),
                         journal=str(d / "journal_ecriture"), etiquette=f"revision_t{tour}_p{pages[0]}", temperature=0.5, max_tokens=3000)
        neuf = {p["numero"]: p for p in r["pages"] if p.get("numero") in pages}
        revu = dict(plan, pages=[neuf.get(i, p) for i, p in enumerate(plan["pages"], 1)])
        refus = defauts_plan(revu, c) if len(neuf) == len(pages) else ["toutes les pages du bloc ne sont pas rendues"]
    except Exception as x:
        refus = [str(x)]
    if refus:
        print(f"  plan des pages {pages} gardé ({' ; '.join(refus)[:120]})", flush=True)
        return plan
    for i in pages:
        print(f"  plan page {i} : {revu['pages'][i - 1]['evenements']}", flush=True)
    return revu


def ecrire(d):
    c = commande(d)
    plan = json.loads((d / "plan.json").read_text(encoding="utf-8"))
    textes, mesures = [], {}
    for i in range(len(plan["pages"])):
        texte, mesures[i + 1] = ecrire_page(d, c, plan, textes, i, "", "ecriture")
        textes.append(texte)
        print(f"page {i + 1}/{len(plan['pages'])} : {', '.join(mesures[i + 1]) or 'conforme aux mesures'}", flush=True)
    finir(d, c, plan, textes, mesures, "texte.md", "rapport_ecriture.md")


def finir(d, c, plan, textes, mesures, sortie, rapport):
    """Boucle contrôle du récit puis réécriture, et écriture du texte et du rapport. Un défaut qui touche plusieurs pages
    fait d'abord revoir le plan de ce bloc (le plan n'est pas figé), puis ses pages sont réécrites ensemble."""
    signales, erreur = controler(d, c, textes, 1)
    tour = 1
    while signales and tour <= TOURS_CONTROLE:
        for pages, pb in blocs(signales):
            print(f"tour {tour}, page(s) {pages} : {' ; '.join(pb)[:200]}", flush=True)
            revu = reviser_plan(d, c, plan, pages, pb, tour) if len(pages) > 1 else plan
            change, plan = revu is not plan, revu
            for n in pages:
                suite = f"\n\n## Page qui suit, déjà écrite\n{textes[n]}" if n < len(textes) and n + 1 not in pages else ""
                # plan revu : la page repart du nouveau plan, sans sa version précédente qui la retiendrait
                ancien = "" if change else f"\n\nTa version précédente :\n{textes[n - 1]}"
                textes[n - 1], mesures[n] = ecrire_page(d, c, plan, textes, n - 1,
                                                        suite + ancien + "\nÀ corriger : " + " ; ".join(pb), f"reprise{tour}")
        tour += 1
        signales, erreur = controler(d, c, textes, tour)
    (d / "plan_final.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / sortie).write_text("\n\n".join([f"# {plan['titre']}"] + [f"## Page {i}\n{t}" for i, t in enumerate(textes, 1)]) + "\n",
                            encoding="utf-8")
    L = [f"# Écriture : {plan['titre']}", "", f"Écrivain : {CONFIG['roles']['ecrivain']} ; contrôle : {CONFIG['roles']['relecteur']}.", "",
         "## Contrôle du récit"]
    if signales is None:
        L.append(f"**Non concluant** : {erreur}")
    elif not signales:
        L.append("Points racontés, aucun défaut signalé.")
    else:
        L += [f"- page(s) {', '.join(map(str, p))} : {t}" for p, t in signales]
    L += ["", "## Mesures par page"] + [f"- page {n} : {', '.join(pb) or 'conforme'}" for n, pb in sorted(mesures.items())]
    (d / rapport).write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"-> {d / sortie} et {d / rapport}")


def reprendre(d):
    """Le contrôle et la réécriture sur un texte.md existant, sans l'écraser : texte_repris.md et rapport_reprise.md."""
    c = commande(d)
    plan = json.loads((d / "plan.json").read_text(encoding="utf-8"))
    textes = [x.strip() for x in re.split(r"^## Page \d+\s*$", (d / "texte.md").read_text(encoding="utf-8"), flags=re.M)[1:]]
    finir(d, c, plan, textes, {}, "texte_repris.md", "rapport_reprise.md")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("plan", "ecrire", "reprendre"):
        raise SystemExit(__doc__)
    {"plan": faire_plan, "ecrire": ecrire, "reprendre": reprendre}[sys.argv[1]](Path(sys.argv[2]))
