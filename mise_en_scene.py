"""Mise en scène d'une histoire, variante « citation » (retenue par l'auteur, 2026-12-13).

    python mise_en_scene.py <dossier> [--texte texte_corrige.md] [--fiches fiches.json]
    python mise_en_scene.py valider <dossier>

Pour chaque page, UN moment et UNE description de dessin, sans jamais redire la fiche des sujets :
  1. le metteur en scène (rôle `metteur_en_scene`) choisit un moment par page et cite, MOT POUR MOT, le passage du texte qui le dit
     (une ou deux phrases consécutives) ; le code vérifie sans modèle que la citation est un extrait exact du texte de la page,
     le metteur a trois tentatives par page ; une citation acceptée est FIGÉE : plus rien ne la change ;
  2. il décrit le dessin à partir des citations figées et des fiches (`fiches_recit.py`), un seul paragraphe par page ;
  3. le contrôleur (rôle `verificateur_mise_en_scene`, jamais le même modèle) juge chaque page : il ne lit que la citation, les
     fiches et la description (pas le texte entier), explique les incohérences sans dire comment corriger ; le code contrôle
     chiffres, paragraphe, sujets inconnus, citation exacte et allongement de plus de 15 % ;
  4. le metteur réécrit les pages en défaut (la citation et le moment restent figés), trois tours au plus.
Alerte restante = arrêt (2026-12-10) : `mise_en_scene.json` liste `a_revoir`, le programme s'arrête (code 2) et
`charger` refuse ces pages tant que `python mise_en_scene.py valider <dossier>` n'a pas enregistré l'intervention d'un humain.
Reprise : l'état est écrit dans mise_en_scene_brouillon.json après chaque appel. Sorties : mise_en_scene.json,
rapport_mise_en_scene.md, journal_mise_en_scene/ (appels). Chaque appel de modèle a un plafond de génération.
"""
import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import ecrivain
import fiches_recit
from llm import CONFIG, appeler_json, lire

TOURS = 3                 # tours de correction au plus
TENTATIVES = 3            # tentatives par page pour citer le texte
PLAFOND = 16000           # jetons au plus par appel
CROISSANCE = 1.15         # une description corrigée ne s'allonge pas de plus de 15 %
P_CHOIX = "agents/prompt_metteur_en_scene_citation_choix.md"
P_METTEUR = "agents/prompt_metteur_en_scene_fiches_citation.md"
P_CONTROLEUR = "agents/prompt_verificateur_mise_en_scene_citation.md"
P_CORRECTEUR = "agents/prompt_correcteur_mise_en_scene_citation.md"


def appel(modele, reflexion, systeme, entree, cle, etiquette, journal, temperature):
    t0 = time.time()
    try:
        r = appeler_json(modele, systeme, entree, cles=(cle,), journal=journal, etiquette=etiquette,
                         temperature=temperature, max_tokens=PLAFOND, reflexion=reflexion)
    except Exception as x:          # contrôle interrompu = non concluant, jamais validé ni planté
        r = {"erreur": str(x)[:300]}
    r["duree_s"] = round(time.time() - t0)
    return r


def pages_du_texte(texte_md):
    return {int(m.group(1)): m.group(2).strip()
            for m in re.finditer(r"^## Page (\d+)[^\n]*\n(.*?)(?=^## Page |\Z)", texte_md, re.M | re.S)}


def norm(t):
    return " ".join(str(t).replace("’", "'").split())


def defaut_citation(p, tp):
    """Le code juge, sans modèle, que la citation est un extrait EXACT du texte de la page."""
    c = (p.get("citation") or "").strip()
    if not c:
        return ("citation (code)", "la citation est absente : le passage du texte que montre la page doit être recopié mot pour mot")
    if norm(c) not in norm(tp.get(int(p.get("numero", 0)), "")):
        return ("citation (code)", "la citation n'est pas un extrait exact du texte de la page : elle doit être recopiée mot pour mot, d'un seul tenant")
    return None


def defauts_code(p, ids, tp):
    d, r = p.get("description_fr", ""), []
    if re.search(r"\d", d):
        r.append(("forme (code)", "un nombre est écrit en chiffres"))
    if len(d.strip().splitlines()) > 1:
        r.append(("forme (code)", "la description n'est pas un seul paragraphe"))
    inconnus = [s for s in p.get("sujets", []) if s not in ids]
    if inconnus:
        r.append(("forme (code)", f"sujets sans fiche : {', '.join(map(str, inconnus))}"))
    dc = defaut_citation(p, tp)
    if dc:
        r.append(dc)
    return r


def fmt(df):
    t = df.get("defaut", "")
    if df.get("phrase"):
        t += f" Phrase en cause : « {df['phrase']} »."
    return t


def empreinte(pages):
    net = [{k: p.get(k) for k in ("numero", "moment", "citation", "description_fr", "sujets")} for p in pages]
    return hashlib.sha256(json.dumps(net, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def charger(d, fichier="mise_en_scene.json"):
    """Pages de mise en scène, pour l'étape suivante. Refuse tant qu'une alerte reste sans intervention humaine."""
    chemin = Path(d) / fichier
    data = json.loads(chemin.read_text(encoding="utf-8"))
    restes = data.get("a_revoir", [])
    levee = data.get("validation_humaine", {})
    if restes and levee.get("empreinte") != empreinte(data["pages"]):
        raise SystemExit(f"ARRÊT : {chemin} garde {len(restes)} alerte(s), à revoir par un humain avant l'étape suivante :\n"
                         + "\n".join(f"- {x}" for x in restes)
                         + f"\nCorriger le fichier s'il le faut, puis : python mise_en_scene.py valider {d}")
    return data["pages"]


def valider(d, fichier="mise_en_scene.json"):
    chemin = Path(d) / fichier
    data = json.loads(chemin.read_text(encoding="utf-8"))
    data["validation_humaine"] = {"date": datetime.now().isoformat(timespec="seconds"), "empreinte": empreinte(data["pages"]),
                                  "alertes_vues": data.get("a_revoir", [])}
    chemin.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{chemin} : intervention humaine enregistrée ({len(data.get('a_revoir', []))} alerte(s) vues).")


def mise_en_scene(d, fichier_texte="texte.md", fichier_fiches="fiches.json"):
    d = Path(d)
    metteur = CONFIG["roles"]["metteur_en_scene"]
    controleur = CONFIG["roles"]["verificateur_mise_en_scene"]
    refl = CONFIG.get("reflexion_verificateur_mise_en_scene", "low")
    if metteur == controleur:
        raise SystemExit("le contrôleur de la mise en scène ne peut pas être le metteur en scène")
    fiches = fiches_recit.charger(d, fichier_fiches)
    ids = {f["id"] for f in fiches}
    texte_md = (d / fichier_texte).read_text(encoding="utf-8")
    texte = re.sub(r"^# .*\n", "", texte_md).strip()
    tp = pages_du_texte(texte_md)
    if not tp:
        raise SystemExit(f"{fichier_texte} : aucune page « ## Page N »")
    entree_base = f"{ecrivain.en_texte(ecrivain.commande(d))}\n\n## Fiches\n" + \
        "\n".join(f"- {f['id']} ({f.get('type')}), pages {f.get('pages')} : {fiches_recit.description(f)}" for f in fiches)
    consigne = "## Consigne du metteur en scène\n" + lire(P_METTEUR).split("Réponds UNIQUEMENT")[0].strip()
    ctx_ctrl = f"{consigne}\n\n{entree_base}"
    journal = str(d / "journal_mise_en_scene")
    brouillon = d / "mise_en_scene_brouillon.json"
    etat = json.loads(brouillon.read_text(encoding="utf-8")) if brouillon.exists() else \
        {"etape": "choix", "choix": {}, "tentatives": {}, "pages": {}, "defauts": {}, "tours": []}
    t_debut = time.time()

    def sauver():
        brouillon.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")

    def dire(t):
        print(t, flush=True)

    def juger(page, etiquette):
        r = appel(controleur, refl, lire(P_CONTROLEUR), f"{ctx_ctrl}\n\n## Page à contrôler\n" + json.dumps(page, ensure_ascii=False, indent=1),
                  "defauts", etiquette, journal, 0.1)
        if "erreur" in r:
            return [("non concluant", r["erreur"])]
        return [(df.get("type"), fmt(df)) for df in r.get("defauts", [])]

    def propre(p):
        return {k: p.get(k) for k in ("numero", "moment", "citation", "description_fr", "sujets")}

    # 1. choix du moment et citation mot pour mot, trois tentatives par page, vérifiées par le code
    if etat["etape"] == "choix":
        r1 = appel(metteur, False, lire(P_CHOIX), f"{entree_base}\n\n## Texte\n{texte}", "pages", "choix", journal, 0.4)
        choix = {int(q.get("numero", 0)): q for q in r1.get("pages", [])}
        for n in sorted(tp):
            pg = {**choix.get(n, {}), "numero": n}
            essais = 1
            while defaut_citation(pg, tp) and essais < TENTATIVES:
                essais += 1
                r = appel(metteur, False, lire(P_CHOIX), f"{entree_base}\n\n## Texte\n## Page {n}\n{tp[n]}\n\n## Citation refusée (page {n})\n{pg.get('citation', '')}",
                          "pages", f"choix_p{n}_essai{essais}", journal, 0.4)
                q = next((q for q in r.get("pages", []) if int(q.get("numero", n)) == n), None) or (r.get("pages") or [{}])[0]
                pg = {**pg, **{k: q[k] for k in ("moment", "citation") if k in q}}
            etat["choix"][str(n)] = {"numero": n, "moment": pg.get("moment", ""), "citation": pg.get("citation", "")}
            etat["tentatives"][str(n)] = essais
        bonnes = sum(1 for n in tp if not defaut_citation(etat["choix"][str(n)], tp))
        dire(f"citations : {bonnes}/{len(tp)} exactes, tentatives par page {etat['tentatives']}")
        etat["etape"] = "description"
        sauver()
    # 2. description à partir des citations figées
    if etat["etape"] == "description":
        figees = [etat["choix"][str(n)] for n in sorted(tp)]
        r2 = appel(metteur, False, lire(P_METTEUR), f"{entree_base}\n\n## Pages : moment et citation figés\n{json.dumps(figees, ensure_ascii=False, indent=1)}",
                   "pages", "description", journal, 0.4)
        desc = {int(q.get("numero", 0)): q for q in r2.get("pages", [])}
        for q in figees:
            n = q["numero"]
            etat["pages"][str(n)] = {**q, "description_fr": desc.get(n, {}).get("description_fr", ""), "sujets": desc.get(n, {}).get("sujets", [])}
        if not any(p["description_fr"] for p in etat["pages"].values()):
            dire(f"descriptions inexploitables ({str(r2.get('erreur', ''))[:150]})")
            raise SystemExit(1)
        etat["etape"] = "controle"
        sauver()
    # 3. contrôle de départ
    if etat["etape"] == "controle":
        for n in sorted(tp):
            p = etat["pages"][str(n)]
            etat["defauts"][str(n)] = juger(propre(p), f"juge_t0_p{n}") + defauts_code(p, ids, tp)
            sauver()
        dire(f"défauts au départ : {sum(len(v) for v in etat['defauts'].values())}")
        etat["etape"] = "boucle"
        sauver()
    # 4. corrections, trois tours au plus
    for tour in range(len(etat["tours"]) + 1, TOURS + 1):
        en_defaut = [n for n, v in etat["defauts"].items() if v]
        if not en_defaut:
            break
        t0 = time.time()
        for n in sorted(en_defaut, key=int):
            ancienne = etat["pages"][n]
            liste = "\n".join(f"- [{t}] {x}" for t, x in etat["defauts"][n])
            r = appel(metteur, False, lire(P_CORRECTEUR),
                      f"{consigne}\n\n{entree_base}\n\n## Texte de la page {n}\n{tp.get(int(n), '')}\n\n## Page à corriger\n"
                      f"{json.dumps(propre(ancienne), ensure_ascii=False, indent=1)}\n\n## Défauts\n{liste}", "page", f"cor_t{tour}_p{n}", journal, 0.3)
            nouvelle = r.get("page")
            if not isinstance(nouvelle, dict) or not nouvelle.get("description_fr"):
                dire(f"tour {tour} page {n} : correction inexploitable, page gardée")
                continue
            nouvelle = {**nouvelle, "numero": int(n), "citation": ancienne["citation"], "moment": ancienne["moment"]}     # figés
            nouvelle.setdefault("sujets", ancienne.get("sujets", []))
            grossi = len(nouvelle["description_fr"].split()) > CROISSANCE * max(len(ancienne["description_fr"].split()), 1)
            etat["pages"][n] = nouvelle
            etat["defauts"][n] = (juger(propre(nouvelle), f"juge_t{tour}_p{n}") + defauts_code(nouvelle, ids, tp)
                                  + ([("forme (code)", "la description s'est allongée de plus de 15 % : une correction retire ou remplace, elle n'ajoute pas")] if grossi else []))
            sauver()
        reste = sum(len(v) for v in etat["defauts"].values())
        etat["tours"].append({"tour": tour, "pages_reecrites": len(en_defaut), "defauts_restants": reste, "duree_s": round(time.time() - t0)})
        dire(f"tour {tour} : {len(en_defaut)} page(s) réécrite(s), {reste} défaut(s) restant(s)")
        sauver()
    # 5. sortie
    pages = [propre(etat["pages"][str(n)]) for n in sorted(tp)]
    a_revoir = [f"page {n} : [{t}] {x}" for n in sorted(tp) for t, x in etat["defauts"].get(str(n), [])]
    sortie = {"pages": pages, "a_revoir": a_revoir, "tentatives_citation": etat["tentatives"], "tours": etat["tours"],
              "modeles": {"metteur": metteur, "controleur": controleur, "reflexion_controleur": refl}, "duree_s": round(time.time() - t_debut)}
    (d / "mise_en_scene.json").write_text(json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")
    L = ["# Mise en scène", "", f"Metteur : {metteur} ; contrôleur : {controleur} (réflexion {refl}). Citations exactes au premier essai : "
         f"{sum(1 for v in etat['tentatives'].values() if v == 1)}/{len(etat['tentatives'])}.", ""]
    for t in etat["tours"]:
        L.append(f"- tour {t['tour']} : {t['pages_reecrites']} page(s) réécrite(s), {t['defauts_restants']} défaut(s) restant(s) ({t['duree_s']} s)")
    L.append("")
    for p in pages:
        L += [f"## Page {p['numero']}", "", f"Moment : {p['moment']}", "", f"> {p['citation']}", "", p["description_fr"], "",
              f"Sujets : {', '.join(p.get('sujets') or [])}", ""]
    if a_revoir:
        L += ["## Alertes restantes (arrêt pour un humain)", ""] + [f"- {x}" for x in a_revoir]
    (d / "rapport_mise_en_scene.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    if a_revoir:
        dire(f"{len(a_revoir)} alerte(s) restante(s)")
        dire(f"ARRÊT : intervention humaine nécessaire (corriger {d / 'mise_en_scene.json'} s'il le faut, puis python mise_en_scene.py valider {d})")
        sys.exit(2)
    dire(f"mise en scène terminée : {len(pages)} pages, aucune alerte")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "valider":
        valider(Path(args[1]))
    elif args and not args[0].startswith("--"):
        opt = dict(zip(args[1::2], args[2::2]))
        mise_en_scene(Path(args[0]), opt.get("--texte", "texte.md"), opt.get("--fiches", "fiches.json"))
    else:
        raise SystemExit(__doc__)
