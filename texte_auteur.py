"""Texte écrit par l'auteur : correction, puis adaptation à l'âge des lecteurs, pour N'IMPORTE QUELLE histoire.

Entrée : <dossier>/texte.md, le texte de l'auteur, jamais modifié. Pages en titres « ## Page N » (titre libre après) ;
les passages entre crochets [ ... ] sont des notes de l'auteur (images, compléments), pas du texte de lecture.
Modèles locaux uniquement (Ollama) : les histoires peuvent être vraies.

    1. corriger : orthographe, accords, ponctuation, majuscules, nombres en lettres, rien d'autre. Chaîne de correcteur.py :
       une lecture du correcteur (page entière), chaque phrase corrigée jugée par le vérificateur, puis le code applique les
       seules corrections acceptées sur le texte de l'auteur (paragraphes et notes intacts, noms propres gardés).
    2. adapter : réécriture page par page pour l'âge cible. Contrôles : lisibilité mesurée par le code (lisibilite.py,
       noms propres exclus des mots longs), typographie (pas de tiret cadratin), faits gardés et rien d'inventé
       (un modèle liste les faits du texte corrigé, un autre vérifie le texte adapté), place dans le livre au format choisi
       (mise_en_page.py : une page, ou une double page paire + impaire, jamais plus ; selon le format de l'image de la
       page, déclaré dans <dossier>/images.json, 4:3 supposé sinon). Jusqu'à 3 essais avec les
       problèmes renvoyés ; on garde le moins défectueux et le rapport le dit.

    3. cohérence du livre (niveau livre) : après l'adaptation de toutes les pages, une relecture de l'ENSEMBLE, car une
       phrase changée dans une page peut défaire la cohérence des autres. Le code mesure (lisibilité sur tout le texte,
       phrases reprises à l'identique d'une page à l'autre, noms propres du texte d'origine absents du texte adapté) et un
       modèle juge (contradictions, sens changé, personnages incohérents, chronologie, ruptures, fil de l'histoire).
       Un contrôle interrompu est « non concluant », jamais « validé ». Refait si un texte adapté a changé.

    4. BOUCLE HUMAINE (décision du 2026-11-19) : tant que le texte ne convient pas à l'auteur, il n'y a pas de limite
       de tours, et c'est l'humain qui décide quand c'est fini. Versions numérotées dans le dossier : texte_6ans_auteur.md
       (v1, corrigée à la main), puis à chaque tour `reprendre` lit la DERNIÈRE version de l'auteur (texte_6ans_vN_auteur.md)
       et produit texte_6ans_v<N+1>.md (le modèle respecte les ajouts de l'auteur, corrige les fautes, ne simplifie que ce
       qui dépasse la lisibilité ; mêmes contrôles : faits de la version de l'auteur, lisibilité, place, cohérence de
       l'ensemble, mots de l'auteur remplacés) avec rapport_reprise_v<N+1>.md et une copie texte_6ans_v<N+1>_auteur.md à
       retravailler. Le code ne modifie JAMAIS une version « _auteur ». Les pages sont renumérotées 1, 2, 3... par le
       pipeline dans l'ordre du fichier (doublon ou trou corrigé, fichier de l'auteur laissé tel quel).
    5. valider : quand l'auteur valide son texte, SEUL le correcteur passe (orthographe, grammaire, aucune réécriture) sur
       sa dernière version ; sorties texte_6ans_final.md, corrections_finales.md, valide.json.

Sorties dans <dossier> : texte_corrige.md, corrections.md, texte_<age>ans.md, rapport_texte.md, etat_texte.json
(reprise : une page déjà faite n'est refaite que si son texte a changé), journal_texte/ (appels aux modèles).

    python texte_auteur.py tout <dossier> [--age 6]
    python texte_auteur.py corriger <dossier>
    python texte_auteur.py adapter <dossier> --age 6
"""
import argparse
import difflib
import hashlib
import json
import re
from pathlib import Path

import correcteur
import lisibilite
import mise_en_page
import noms_propres as tri_noms
from llm import CONFIG, appeler_json, lire

MODELE_CORRECTEUR = CONFIG["roles"].get("correcteur", "gemma4:26b")
MODELE_ADAPTATEUR = CONFIG["roles"].get("adaptateur", "gemma4:26b")
MODELE_FAITS = CONFIG["roles"].get("controleur_texte", "gemma4:26b")
MODELE_VERIFICATEUR = CONFIG["roles"]["verificateur_correction"]
REFLEXION_VERIFICATEUR = CONFIG["reflexion_verificateur_correction"]
TIRETS = ("—", "–")
NOTE = re.compile(r"\[[^\]]*\]")


# --- Lecture du texte de l'auteur --------------------------------------------

def lire_pages(chemin):
    """[{num, titre, texte}] ; texte avec ses notes [ ... ] en place."""
    pages, cour = [], None
    for ligne in Path(chemin).read_text(encoding="utf-8").splitlines():
        m = re.match(r"##\s*Page\s*(\d+)\s*(?::\s*(.*)|\((.*)\))?$", ligne.strip(), re.I)
        saut = re.match(r"#{1,3}\s*(?:nouvelle\s+page|page\s+suivante)\s*$", ligne.strip(), re.I)   # saut de page de l'auteur, sans numéro
        if m or saut:
            cour = {"num": int(m.group(1)) if m else 0, "titre": (m.group(2) or m.group(3) or "").strip() if m else "", "lignes": []}
            pages.append(cour)
        elif cour is not None:
            cour["lignes"].append(ligne)
    return [{"num": p["num"], "titre": p["titre"], "texte": "\n".join(p["lignes"]).strip()} for p in pages]


def renumeroter(pages, fichier):
    """Numérote les pages 1, 2, 3... dans l'ordre où elles apparaissent : le pipeline corrige lui-même un doublon ou un
    trou (décision du 2026-11-19). Le fichier de l'auteur n'est pas modifié ; les sorties portent la bonne
    numérotation et le message dit ce qui a changé."""
    anciens = [p["num"] or "nouvelle page" for p in pages]
    nouveaux = list(range(1, len(pages) + 1))
    if anciens != nouveaux:                       # un saut « ## nouvelle page » (sans numéro) compte comme une page
        print(f"{fichier} : pages renumérotées par le pipeline (fichier laissé tel quel) : "
              f"{', '.join(map(str, anciens))} -> {', '.join(map(str, nouveaux))}", flush=True)
    return [dict(p, num=n) for p, n in zip(pages, nouveaux)]


def masquer_notes(texte):
    """Remplace chaque note par un repère ⟦NOTEk⟧ ; retourne (texte, notes)."""
    notes = NOTE.findall(texte)
    for k, n in enumerate(notes, 1):
        texte = texte.replace(n, f"⟦NOTE{k}⟧", 1)
    return texte, notes


def remettre_notes(texte, notes):
    for k, n in enumerate(notes, 1):
        texte = texte.replace(f"⟦NOTE{k}⟧", n)
    return texte


def sans_notes(texte):
    """Texte de lecture seul (notes retirées, espaces propres)."""
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"[ \t]{2,}", " ", NOTE.sub("", texte))).strip()


OUVREURS = set("""le la les l un une des du de d il ils elle elles on nous vous je j tu ce cet cette ces c ça cela
son sa ses mon ma mes ton ta tes leur leurs notre nos votre vos mais et ou puis alors quand lorsque comme si
quelque quelques soudain tout tous toute toutes dans au aux en à a pour par avec sur sous chez après avant ensuite
enfin aujourd demain hier voici voilà oui non qui que quoi où pourquoi comment déjà bientôt maintenant parfois
toujours jamais plus moins très bien même aussi encore petit petite grand grande cela ceci""".split())


def noms_propres(textes):
    """Noms propres (prénoms, villes...), repérés par le code : mot à majuscule en milieu de phrase, ou mot à majuscule
    dont la forme en minuscules n'apparaît jamais dans les textes (hors mots courants qui ouvrent une phrase)."""
    tout = "\n".join(textes)
    minuscules = set(re.findall(r"\b[a-zà-ÿ]+\b", tout))
    noms = set()
    for m in re.finditer(r"(?<![\wÀ-ÿ'’])([A-ZÀÂÉÈÊÎÔÛÇ][a-zà-ÿ]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)?)", tout):
        mot = m.group(1)
        avant = tout[:m.start()].rstrip(" \t«\"")
        milieu = bool(avant) and avant[-1] not in ".!?…\n:#"
        if milieu or (mot.lower() not in minuscules and mot.lower() not in OUVREURS):
            noms.add(mot)
    return sorted(noms)


def _hash(*x):
    return hashlib.sha1("\x00".join(map(str, x)).encode()).hexdigest()[:16]


# --- 1. Correction ------------------------------------------------------------

def _neutre(mot):
    """Mot sans accents ni majuscules : corriger un accent ou une majuscule n'est pas réécrire."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", mot.lower()) if unicodedata.category(c) != "Mn")


def corriger_pages(pages, noms, journal):
    """Correction de pages par la chaîne validée (2026-11-29) : le correcteur propose en une lecture, le vérificateur
    juge chaque phrase corrigée, le code applique les acceptées sur le texte de l'auteur (paragraphes et notes intacts).
    Un changement qui ferait disparaître un nom propre est écarté. Un seul modèle à la fois en mémoire.
    Retourne {num: {corrige, corrections, ok, problemes, refusees}} ; sans verdict, le texte de l'auteur est gardé."""
    res = correcteur.corriger_lot({f"p{p['num']}": p["texte"] for p in pages}, MODELE_CORRECTEUR, MODELE_VERIFICATEUR, journal,
                                  "histoire", REFLEXION_VERIFICATEUR, suivi=lambda m: print(m, flush=True))
    sortie = {}
    for p in pages:
        r = res[f"p{p['num']}"]
        pb = list(r["problemes"])
        gardees = []
        for c in r["acceptes"]:
            avant, apres = p["texte"][c["debut"]:c["fin"]], c["texte"]
            perdus = [n for n in noms if len(re.findall(rf"\b{re.escape(n)}\b", apres)) < len(re.findall(rf"\b{re.escape(n)}\b", avant))]
            if perdus:
                pb.append(f"correction écartée, nom propre disparu : {', '.join(perdus)}")
            else:
                gardees.append(c)
        corrige = correcteur.appliquer(p["texte"], gardees)
        if any(x in corrige and x not in p["texte"] for x in TIRETS):
            corrige, gardees = p["texte"], []
            pb.append("tiret cadratin ou demi-cadratin proposé : texte d'origine gardé")
        pb += [f"sans verdict, texte gardé : « {c['ancien']} » -> « {c['nouveau']} »" for c in r["non_concluants"]]
        sortie[p["num"]] = {"corrige": corrige, "ok": not pb, "problemes": pb,
                            "corrections": [(c["ancien"], c["nouveau"]) for c in gardees],
                            "refusees": [(c["ancien"], c["nouveau"], c["raison"]) for c in r["refuses"]]}
    return sortie


# --- 2. Adaptation à l'âge -----------------------------------------------------

def faits(texte, journal, etiquette):
    d = appeler_json(MODELE_FAITS, lire("agents/prompt_extracteur_faits.md"), texte, cles=("faits",),
                     journal=journal, etiquette=etiquette, temperature=0.1)
    return [str(f) for f in d["faits"]] if isinstance(d["faits"], list) else []


def controler_adaptation(texte, liste_faits, age, mots, noms, journal, etiquette, expliques=(), ratio=None, titre=None):
    """Problèmes de l'adaptation (vide si bonne) : lisibilité, typographie, place dans le livre, faits manquants, ajouts.

    expliques : mots difficiles que l'adaptateur dit avoir gardés faute de mieux ; ne comptent pas comme mots longs
    comme mots longs (un métier ou une institution qu'on ne peut pas éviter)."""
    exclus = list(noms) + [m for e in list(expliques) for m in str(e).split() if m in texte]
    pb = [f"lisibilité : {x}" for x in lisibilite.problemes(texte, age, mots[0], mots[1], exclus=exclus)]
    place = mise_en_page.probleme(texte, age, ratio, titre)
    if place:
        pb.append(f"mise en page : {place}")
    if any(t in texte for t in TIRETS):
        pb.append("typographie : tiret cadratin ou demi-cadratin, à remplacer par la ponctuation adaptée")
    try:
        d = appeler_json(MODELE_FAITS, lire("agents/prompt_controleur_faits.md"),
                         "## Faits du texte d'origine\n" + "\n".join(f"- {f}" for f in liste_faits) +
                         f"\n\n## Texte adapté\n{texte}", cles=("faits_manquants", "ajouts"),
                         journal=journal, etiquette=etiquette, temperature=0.1)
        pb += [f"fait manquant : {f}" for f in d["faits_manquants"] or []]
        pb += [f"ajout inventé : {f}" for f in d["ajouts"] or []]
    except Exception as x:
        pb.append(f"contrôle des faits non concluant : {x}")
    return pb


def adapter_page(page, texte_corrige, age, mots, noms, journal, essais=3, ratio=None):
    """{adapte, ok, problemes, essais, mesures} ; garde l'essai le moins défectueux (le plus récent à égalité)."""
    source = sans_notes(texte_corrige)
    liste = faits(source, journal, f"faits_p{page['num']}")
    moy_max, phrase_max, _ = lisibilite.LIMITES.get(age, lisibilite.LIMITES_DEFAUT)
    tentatives, retours = [], ""
    for e in range(1, essais + 1):
        systeme = lire("agents/prompt_adaptateur.md").format(age=age, moy_max=moy_max, phrase_max=phrase_max, retours=retours)
        try:
            d = appeler_json(MODELE_ADAPTATEUR, systeme, source, cles=("texte_adapte",), journal=journal,
                             etiquette=f"adaptation_p{page['num']}_e{e}", temperature=0.4)
            texte = str(d["texte_adapte"]).strip()
            expliques = d.get("mots_gardes") if isinstance(d.get("mots_gardes"), list) else []
            pb = controler_adaptation(texte, liste, age, mots, noms, journal, f"controle_p{page['num']}_e{e}", expliques, ratio, page["titre"])
        except Exception as x:
            texte, pb = "", [f"adaptation non concluante : {x}"]
        tentatives.append({"texte": texte, "problemes": pb})
        if not pb:
            break
        retours = ("\nTon essai précédent avait ces problèmes, corrige-les :\n" + "\n".join(f"- {x}" for x in pb) + "\n")
    meilleure = min(reversed([t for t in tentatives if t["texte"]] or tentatives),
                    key=lambda t: (any(x.startswith("perte") for x in t["problemes"]), len(t["problemes"])))
    if any(x.startswith("perte") for x in meilleure["problemes"]):      # jamais une version amputée : celle de l'auteur reste
        meilleure = {"texte": source, "problemes": ["version de l'auteur gardée telle quelle : toutes les reprises du modèle perdaient du contenu"]
                     + meilleure["problemes"]}
    return {"adapte": meilleure["texte"], "ok": not meilleure["problemes"], "problemes": meilleure["problemes"],
            "essais": len(tentatives), "faits": liste,
            "mesures": {"avant": _mesures(source, noms), "apres": _mesures(meilleure["texte"], noms)},
            "disposition": mise_en_page.disposition(meilleure["texte"], age, ratio, titre=page["titre"]) if meilleure["texte"] else None}


def _mesures(texte, noms):
    m = lisibilite.analyser(texte, noms)
    return {k: m[k] for k in ("mots", "phrases", "mots_par_phrase", "phrase_max", "mots_longs_pct")}


# --- 3. Cohérence du livre ------------------------------------------------------

def phrases_repetees(textes):
    """Phrases (d'au moins 4 mots) reprises à l'identique dans deux pages ou plus : [(phrase, [pages])]."""
    vues = {}
    for num, t in textes.items():
        for ph in {re.sub(r"\s+", " ", x).strip() for x in re.split(r"(?<=[.!?])\s+", t) if len(x.split()) >= 4}:
            vues.setdefault(ph.lower(), []).append(num)
    return [(ph, sorted(p)) for ph, p in vues.items() if len(p) > 1]


def coherence_livre(corriges, adaptes, age, mots, noms, journal):
    """Contrôle de l'ensemble de l'histoire. corriges, adaptes : {num: texte}. Retourne
    {ok, concluant, fil_ok, mesures, problemes: [{source, pages, type, detail}]}."""
    ensemble = "\n\n".join(adaptes[n] for n in sorted(adaptes))
    pb = []
    for x in lisibilite.problemes(ensemble, age, mots[0] * len(adaptes), mots[1] * len(adaptes), exclus=list(noms)):
        pb.append({"source": "code", "pages": [], "type": "lisibilité", "detail": x})
    for ph, pages in phrases_repetees(adaptes):
        pb.append({"source": "code", "pages": pages, "type": "répétition", "detail": f"phrase reprise à l'identique : « {ph} »"})
    origine = "\n".join(corriges.values())
    for n in noms:
        if n in origine and n not in ensemble:
            pb.append({"source": "code", "pages": [], "type": "nom propre absent",
                       "detail": f"{n} figure dans le texte d'origine mais plus dans le texte adapté"})
    concluant, fil_ok = True, True
    try:
        # cohérence GLOBALE : le texte adapté seul (la fidélité à l'original est une autre étape, verifier_fidelite)
        entree = f"## Texte adapté pour {age} ans\n\n" + "\n\n".join(f"### Page {n}\n{adaptes[n]}" for n in sorted(adaptes))
        d = appeler_json(MODELE_FAITS, lire("agents/prompt_coherence_texte.md").format(age=age), entree,
                         cles=("problemes",), journal=journal, etiquette="coherence_livre", temperature=0.1)
        for x in d["problemes"] or []:
            if isinstance(x, dict):
                pages = [int(p) for p in x.get("pages", []) if str(p).isdigit()]
                pb.append({"source": "modèle", "pages": pages, "type": str(x.get("type", "")), "detail": str(x.get("detail", ""))})
        fil_ok = d.get("fil_ok", True) is not False
    except Exception as x:
        concluant = False
        pb.append({"source": "contrôle", "pages": [], "type": "non concluant", "detail": f"le modèle n'a pas pu juger l'ensemble : {x}"})
    return {"ok": concluant and fil_ok and not pb, "concluant": concluant, "fil_ok": fil_ok,
            "mesures": _mesures(ensemble, noms), "problemes": pb}


# --- Orchestration --------------------------------------------------------------

def formats_images(dossier):
    """Format de l'image de chaque page : <dossier>/images.json, {"<page>": "4:3" | "3:4" | 1.5 | "chemin/image.png"}
    (chemin relatif au dossier de l'histoire). Retourne {num: (ratio, origine)} ; page absente : format supposé."""
    f = Path(dossier) / "images.json"
    d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    res = {}
    for k, v in d.items():
        if isinstance(v, str) and not re.fullmatch(r"[\d.,]+\s*[:/x]\s*[\d.,]+", v.strip()):
            chemin = Path(v) if Path(v).is_absolute() else Path(dossier) / v
            res[int(k)] = (mise_en_page.lire_ratio(str(chemin)), f"{Path(v).name}")
        else:
            res[int(k)] = (mise_en_page.lire_ratio(v), f"déclarée {v}")
    return res


def executer(dossier, etapes=("corriger", "adapter"), age=6, mots=(10, 1000)):
    dossier = Path(dossier)
    pages = renumeroter(lire_pages(dossier / "texte.md"), "texte.md")
    if not pages:
        raise SystemExit(f"Aucune page « ## Page N » dans {dossier / 'texte.md'}")
    fichier_etat = dossier / "etat_texte.json"
    etat = json.loads(fichier_etat.read_text(encoding="utf-8")) if fichier_etat.exists() else {}
    journal = str(dossier / "journal_texte")
    noms = noms_propres([p["texte"] for p in pages])
    formats = formats_images(dossier)
    print(f"{len(pages)} pages ; noms propres repérés : {', '.join(noms) or 'aucun'}", flush=True)

    def sauver():
        tmp = fichier_etat.with_suffix(".tmp")
        tmp.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(fichier_etat)

    if "corriger" in etapes:
        a_corriger = [p for p in pages if etat.get(str(p["num"]), {}).get("cle_correction") != _hash(p["texte"])]
        if a_corriger:
            corrections = corriger_pages(a_corriger, noms, journal)
            for p in a_corriger:
                e = etat.setdefault(str(p["num"]), {})
                e.update(correction=corrections[p["num"]], cle_correction=_hash(p["texte"]))
                e.pop("adaptation", None)
            sauver()
    for p in pages:
        e = etat.setdefault(str(p["num"]), {})
        if "adapter" in etapes:
            if "correction" not in e:
                raise SystemExit(f"page {p['num']} : pas encore corrigée (lancer l'étape corriger)")
            ratio, origine = formats.get(p["num"], (mise_en_page.RATIO_IMAGE, "supposée 4:3"))
            e["format_image"] = {"ratio": round(ratio, 3), "origine": origine}
            cle = _hash(e["correction"]["corrige"], age, mots, round(ratio, 3))
            if e.get("cle_adaptation") != cle:
                print(f"page {p['num']} : adaptation à {age} ans...", flush=True)
                e.update(adaptation=adapter_page(p, e["correction"]["corrige"], age, mots, noms, journal, ratio=ratio),
                         cle_adaptation=cle)
                sauver()
    if "adapter" in etapes:
        adaptes = {p["num"]: etat[str(p["num"])]["adaptation"]["adapte"] for p in pages
                   if (etat.get(str(p["num"]), {}).get("adaptation") or {}).get("adapte")}
        corriges = {p["num"]: etat[str(p["num"])]["correction"]["corrige"] for p in pages}
        if len(adaptes) == len(pages):
            cle = _hash(sorted(adaptes.items()), sorted(corriges.items()), age)
            if etat.get("_livre", {}).get("cle") != cle:
                print("cohérence du livre : relecture de l'ensemble...", flush=True)
                etat["_livre"] = {"cle": cle, "coherence": coherence_livre(corriges, adaptes, age, mots, noms, journal)}
                sauver()
    ecrire_sorties(dossier, pages, etat, age, noms)


def _titre(p):
    return f"## Page {p['num']}" + (f" : {p['titre']}" if p["titre"] else "")


def ecrire_sorties(dossier, pages, etat, age, noms):
    tete = (dossier / "texte.md").read_text(encoding="utf-8").splitlines()[0]
    corrige, corrections, adapte, rapport = [tete + " (corrigé)", ""], ["# Corrections", ""], \
        [tete + f" (adapté à {age} ans)", ""], ["# Rapport du texte", "", f"Âge cible : {age} ans. Noms propres : {', '.join(noms)}.", ""]
    for p in pages:
        e = etat.get(str(p["num"]), {})
        c, a = e.get("correction"), e.get("adaptation")
        if c:
            corrige += [_titre(p), "", c["corrige"], ""]
            corrections += [_titre(p), ""] + ([f"- « {x} » devient « {y} »" for x, y in c["corrections"]] or ["- aucune correction"]) + [""]
        if a:
            notes = NOTE.findall(c["corrige"])
            adapte += [_titre(p), "", a["adapte"], ""] + [f"{n}" for n in notes] + ([""] if notes else [])
        rapport.append(_titre(p))
        rapport.append("")
        if c:
            rapport.append(f"- Correction : {'validée' if c['ok'] else 'DÉFAUTS'} ; {len(c['corrections'])} correction(s)")
            rapport += [f"  - {x}" for x in c["problemes"]]
        if a:
            av, ap = a["mesures"]["avant"], a["mesures"]["apres"]
            rapport.append(f"- Adaptation : {'validée' if a['ok'] else 'DÉFAUTS PERSISTANTS'} en {a['essais']} essai(s) ; "
                           f"mots par phrase {av['mots_par_phrase']} -> {ap['mots_par_phrase']}, phrase la plus longue "
                           f"{av['phrase_max']} -> {ap['phrase_max']}, mots longs {av['mots_longs_pct']} % -> {ap['mots_longs_pct']} %")
            if a.get("disposition"):
                d = a["disposition"]
                rapport.append(f"- Place dans le livre ({mise_en_page.NOM_FORMAT}) : " + {"page": "une page (image + texte)",
                               "double": "double page paire + impaire", "trop_long": "TROP LONG même sur une double page"}[d["type"]]
                               + f", {d['lignes']} lignes, remplissage {d['remplissage']:.0%}"
                               + (f" ; image {e['format_image']['origine']}" if e.get("format_image") else ""))
            rapport += [f"  - {x}" for x in a["problemes"]]
        rapport.append("")
    c = etat.get("_livre", {}).get("coherence")
    if c:
        rapport += ["## Cohérence du livre (relecture de l'ensemble)", "",
                    f"- Verdict : {'validée' if c['ok'] else 'NON CONCLUANT' if not c['concluant'] else 'DÉFAUTS'}"
                    + ("" if c["fil_ok"] else " ; le fil de l'histoire n'est pas compréhensible d'un bout à l'autre"),
                    f"- Lisibilité de l'ensemble : {c['mesures']['mots']} mots, {c['mesures']['mots_par_phrase']} mots par phrase, "
                    f"phrase la plus longue {c['mesures']['phrase_max']}, mots longs {c['mesures']['mots_longs_pct']} %"]
        for x in c["problemes"]:
            pg = f" (page{'s' if len(x['pages']) > 1 else ''} {', '.join(map(str, x['pages']))})" if x["pages"] else ""
            rapport.append(f"  - [{x['source']}] {x['type']}{pg} : {x['detail']}")
        rapport.append("")
    types = [(etat.get(str(p["num"]), {}).get("adaptation") or {}).get("disposition") for p in pages]
    if all(types):
        types = [d["type"] for d in types]
        if "trop_long" in types:
            rapport += ["## Plan des pages du livre", "", "- impossible : une page est encore trop longue pour une double page", ""]
        else:
            plan = mise_en_page.plan_pages(types)
            rapport += ["## Plan des pages du livre", ""]
            for el in plan["pages"]:
                pg = "-".join(map(str, el["pages"]))
                if el["element"] == "titre":
                    rapport.append(f"- page {pg} (impaire) : titre principal + image en lien")
                elif el["element"] == "page_de_fin":
                    rapport.append(f"- page {pg} : page de fin, à remplir (l'histoire suivante repart sur une impaire)")
                else:
                    rapport.append(f"- page{'s' if len(el['pages']) > 1 else ''} {pg} : page {el['page_histoire']} de l'histoire"
                                   + (", double page (texte à gauche, suite et image à droite)" if len(el["pages"]) > 1 else
                                      ", image et texte")
                                   + (" ; étalée en double page pour que la suivante commence sur une page paire"
                                      if el.get("promue") else ""))
            rapport.append("")
    if any("correction" in e for e in etat.values()):
        (dossier / "texte_corrige.md").write_text("\n".join(corrige), encoding="utf-8")
        (dossier / "corrections.md").write_text("\n".join(corrections), encoding="utf-8")
    if any("adaptation" in e for e in etat.values()):
        (dossier / f"texte_{age}ans.md").write_text("\n".join(adapte), encoding="utf-8")
    (dossier / "rapport_texte.md").write_text("\n".join(rapport), encoding="utf-8")
    print("\n".join(rapport))


# --- 4. Seconde couche et passe finale -------------------------------------------

def mots_remplaces(avant, apres, noms):
    """Mots de l'auteur (d'au moins 6 lettres, noms propres et chiffres compris) qui ne figurent plus dans la page reprise.
    Information pour l'auteur : un remplacement peut être voulu (simplification), mais pas toujours."""
    def lex(t):
        return {_neutre(m) for m in re.findall(r"[\wÀ-ÿ]+", t) if len(m) >= 6 or m.isdigit()}
    garde = lex(apres)
    perdus = sorted(m for m in lex(avant) if m not in garde)
    return perdus


def pertes(source, texte, noms):
    """Pertes graves d'une reprise (le modèle a supprimé du contenu de l'auteur) : noms propres disparus, texte raccourci
    de plus d'un quart. Un contrôle des faits par modèle ne les voit pas toujours : ce garde-fou est fait par le code."""
    pb = []
    for n in noms:
        if re.search(rf"(?<![\wÀ-ÿ]){re.escape(n)}(?![\wÀ-ÿ])", source) and not re.search(rf"(?<![\wÀ-ÿ]){re.escape(n)}(?![\wÀ-ÿ])", texte):
            pb.append(f"perte : le nom {n} a disparu")
    a, b = len(source.split()), len(texte.split())
    if a and b < 0.75 * a:
        pb.append(f"perte : texte raccourci de {a} à {b} mots (au moins 75 % attendus) ; tu as supprimé du contenu de l'auteur")
    return pb


def lignes_utiles(texte):
    return [l for l in texte.splitlines() if l.strip()]


def normaliser_structure(source, texte):
    """Une ligne = un paragraphe (2026-11-23). Si la source n'a aucune ligne vide dans la page, une ligne vide
    ajoutée par le modèle entre deux paragraphes est retirée par le code (aucun mot touché)."""
    if texte and len(source.strip().splitlines()) == len(lignes_utiles(source)):
        return chr(10).join(lignes_utiles(texte))
    return texte


def structure_modifiee(source, texte):
    """Le nombre de paragraphes (lignes) d'une page doit rester celui de l'auteur : un modèle fusionne ou coupe parfois.
    Retourne les problèmes (liste vide si la structure est gardée). Contrôle fait par le code."""
    a, b = len(lignes_utiles(source)), len(lignes_utiles(texte))
    if a == b:
        return []
    return [f"structure : le texte de l'auteur a {a} paragraphe(s), un par ligne, ta version en a {b} ; garde exactement {a} "
            f"paragraphe(s), un par ligne, sans ligne vide, chaque paragraphe à sa place sans fusion ni coupure"]


def ordre_modifie(source, texte, noms):
    """L'ordre des informations a-t-il été changé ? Un nom propre qui apparaît bien plus tôt que chez l'auteur révèle trop
    tôt ce que l'histoire dévoile plus tard (par exemple des prénoms donnés après la description des enfants).
    Mesure : position relative de la première apparition de chaque nom ; avancée de plus de 20 % du texte = problème."""
    pb = []
    ls, lt = max(len(source), 1), max(len(texte), 1)
    for n in noms:
        a = re.search(rf"(?<![\wÀ-ÿ]){re.escape(n)}(?![\wÀ-ÿ])", source)
        b = re.search(rf"(?<![\wÀ-ÿ]){re.escape(n)}(?![\wÀ-ÿ])", texte)
        if a and b and a.start() / ls - b.start() / lt > 0.20:
            pb.append(f"ordre modifié : {n} apparaît bien plus tôt que chez l'auteur (garde l'ordre des informations de l'auteur, "
                      f"ne révèle pas plus tôt ce qu'il dévoile plus tard)")
    return pb


def reprendre_page(page, source, age, mots, noms, journal, essais=3, ratio=None, modele=None):
    """Seconde couche pour une page : {adapte, ok, problemes, essais, mesures, remplaces, disposition}.
    source : texte de la version de l'auteur (notes retirées) ; les faits sont ceux de CETTE version."""
    liste = faits(source, journal, f"reprise_faits_p{page['num']}")
    moy_max, phrase_max, _ = lisibilite.LIMITES.get(age, lisibilite.LIMITES_DEFAUT)
    tentatives, retours = [], ""
    for e in range(1, essais + 1):
        systeme = lire("agents/prompt_reprise.md").format(age=age, moy_max=moy_max, phrase_max=phrase_max, retours=retours)
        try:
            d = appeler_json(modele or MODELE_ADAPTATEUR, systeme, source, cles=("texte_adapte",), journal=journal,
                             etiquette=f"reprise_p{page['num']}_e{e}", temperature=0.3)
            texte = str(d["texte_adapte"]).strip()
            gardes = d.get("mots_gardes") if isinstance(d.get("mots_gardes"), list) else []
            pb = pertes(source, texte, noms) + controler_adaptation(texte, liste, age, mots, noms, journal, f"reprise_controle_p{page['num']}_e{e}", gardes, ratio, page["titre"])
        except Exception as x:
            texte, pb = "", [f"reprise non concluante : {x}"]
        tentatives.append({"texte": texte, "problemes": pb})
        if not pb:
            break
        retours = ("\nTon essai précédent avait ces problèmes, corrige-les :\n" + "\n".join(f"- {x}" for x in pb) + "\n")
    meilleure = min(reversed([t for t in tentatives if t["texte"]] or tentatives), key=lambda t: len(t["problemes"]))
    return {"adapte": meilleure["texte"], "ok": not meilleure["problemes"], "problemes": meilleure["problemes"],
            "essais": len(tentatives), "faits": liste,
            "mesures": {"avant": _mesures(source, noms), "apres": _mesures(meilleure["texte"], noms)},
            "remplaces": mots_remplaces(source, meilleure["texte"], noms) if meilleure["texte"] else []}


def reprendre_lot(pages, sources, age, mots, noms, journal, ratios, essais=3, modele=None):
    """Seconde couche par LOTS (décision du 2026-11-19) : un seul modèle à la fois en mémoire, donc peu de
    rechargements de la VRAM. Ordre : faits de toutes les pages (contrôleur) ; puis, à chaque tour, réécriture de toutes les
    pages encore en défaut (modèle d'écriture), puis contrôle de toutes ces pages (contrôleur) ; les pages sans défaut
    sortent du tour suivant, les autres repartent avec leurs problèmes. Retourne {num: reprise} au format de reprendre_page."""
    moy_max, phrase_max, _ = lisibilite.LIMITES.get(age, lisibilite.LIMITES_DEFAUT)
    st = {p["num"]: {"page": p, "tent": [], "retours": "", "fini": False} for p in pages}
    print(f"faits de {len(pages)} page(s) (contrôleur)...", flush=True)
    for p in pages:
        st[p["num"]]["liste"] = faits(sources[p["num"]], journal, f"reprise_faits_p{p['num']}")
    for e in range(1, essais + 1):
        actifs = [p for p in pages if not st[p["num"]]["fini"]]
        if not actifs:
            break
        print(f"tour {e} : réécriture de {len(actifs)} page(s) ({modele or MODELE_ADAPTATEUR})...", flush=True)
        ecrits = {}
        for p in actifs:
            n = p["num"]
            systeme = lire("agents/prompt_reprise.md").format(age=age, moy_max=moy_max, phrase_max=phrase_max, retours=st[n]["retours"])
            try:
                d = appeler_json(modele or MODELE_ADAPTATEUR, systeme, sources[n], cles=("texte_adapte",), journal=journal,
                                 etiquette=f"reprise_p{n}_e{e}", temperature=0.3)
                gardes = d.get("mots_gardes") if isinstance(d.get("mots_gardes"), list) else []
                ecrits[n] = (str(d["texte_adapte"]).strip(), gardes, None)
            except Exception as x:
                ecrits[n] = ("", [], f"reprise non concluante : {x}")
        print(f"tour {e} : contrôle de {len(actifs)} page(s) ({MODELE_FAITS})...", flush=True)
        for p in actifs:
            n = p["num"]
            texte, gardes, erreur = ecrits[n]
            if erreur:
                pb = [erreur]
            else:
                try:
                    pb = pertes(sources[n], texte, noms) + ordre_modifie(sources[n], texte, noms) + controler_adaptation(
                        texte, st[n]["liste"], age, mots, noms, journal, f"reprise_controle_p{n}_e{e}", gardes, ratios[n], p["titre"])
                except Exception as x:
                    pb = [f"reprise non concluante : {x}"]
            st[n]["tent"].append({"texte": texte, "problemes": pb})
            if not pb:
                st[n]["fini"] = True
            else:
                st[n]["retours"] = ("\nTon essai précédent avait ces problèmes, corrige-les :\n" + "\n".join(f"- {x}" for x in pb) + "\n")
    res = {}
    for n, x in st.items():
        tent = x["tent"]
        meilleure = min(reversed([t for t in tent if t["texte"]] or tent),
                        key=lambda t: (any(y.startswith("perte") for y in t["problemes"]), len(t["problemes"])))
        if any(y.startswith("perte") for y in meilleure["problemes"]):      # jamais une version amputée : celle de l'auteur reste
            meilleure = {"texte": sources[n], "problemes": ["version de l'auteur gardée telle quelle : toutes les reprises du modèle perdaient du contenu"]
                         + meilleure["problemes"]}
        res[n] = {"adapte": meilleure["texte"], "ok": not meilleure["problemes"], "problemes": meilleure["problemes"],
                  "essais": len(tent), "faits": x["liste"],
                  "mesures": {"avant": _mesures(sources[n], noms), "apres": _mesures(meilleure["texte"], noms)},
                  "remplaces": mots_remplaces(sources[n], meilleure["texte"], noms) if meilleure["texte"] else []}
    return res


def _etat(fichier):
    return json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}


def _sauver(fichier, etat):
    tmp = fichier.with_suffix(".tmp")
    tmp.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(fichier)


def version_courante(dossier):
    """(N, chemin) de la DERNIÈRE version de l'auteur : texte_6ans_auteur.md (N = 1) ou texte_6ans_vN_auteur.md."""
    dossier = Path(dossier)
    best = None
    if (dossier / "texte_6ans_auteur.md").exists():
        best = (1, dossier / "texte_6ans_auteur.md")
    for f in dossier.glob("texte_6ans_v*_auteur.md"):
        m = re.fullmatch(r"texte_6ans_v(\d+)_auteur\.md", f.name)
        if not m:
            continue
        modele = dossier / f"texte_6ans_v{m.group(1)}.md"
        if modele.exists() and modele.read_text(encoding="utf-8") == f.read_text(encoding="utf-8"):
            continue                       # copie que l'auteur n'a pas encore retravaillée : ce n'est pas sa version
        if best is None or int(m.group(1)) > best[0]:
            best = (int(m.group(1)), f)
    return best


def reprendre(dossier, age=6, mots=(10, 1000), modele=None, etiquette=""):
    dossier = Path(dossier)
    vc = version_courante(dossier)
    if not vc:
        raise SystemExit(f"aucune version de l'auteur dans {dossier} (texte_6ans_auteur.md attendu)")
    n, source = vc
    pages = lire_pages(source)
    pages = renumeroter(pages, source.name)
    suiv = n + 1
    suffixe = f"_{etiquette}" if etiquette else ""
    print(f"version de l'auteur lue : {source.name} -> production de texte_6ans_v{suiv}{suffixe}.md (modèle {modele or MODELE_ADAPTATEUR})", flush=True)
    origine = {p["num"]: p for p in lire_pages(dossier / "texte.md")}
    fichier = dossier / f"etat_reprise_v{suiv}{suffixe}.json"
    etat = _etat(fichier)
    journal = str(dossier / "journal_texte")
    noms = noms_propres([p["texte"] for p in origine.values()] + [p["texte"] for p in pages])
    formats = formats_images(dossier)
    a_faire, sources, ratios, cles = [], {}, {}, {}
    for p in pages:
        e = etat.setdefault(str(p["num"]), {})
        ratio = formats.get(p["num"], (mise_en_page.RATIO_IMAGE, "supposée"))[0]
        sources[p["num"]], ratios[p["num"]] = sans_notes(p["texte"]), ratio
        cles[p["num"]] = _hash(sources[p["num"]], age, mots, round(ratio, 3))
        if e.get("cle") != cles[p["num"]]:
            a_faire.append(p)
    if a_faire:
        resultats = reprendre_lot(a_faire, sources, age, mots, noms, journal, ratios, modele=modele)
        for p in a_faire:
            etat[str(p["num"])] = {"reprise": resultats[p["num"]], "cle": cles[p["num"]], "notes": NOTE.findall(p["texte"])}
        _sauver(fichier, etat)
    adaptes = {p["num"]: etat[str(p["num"])]["reprise"]["adapte"] for p in pages if etat[str(p["num"])]["reprise"]["adapte"]}
    versions = {p["num"]: sans_notes(p["texte"]) for p in pages}
    if len(adaptes) == len(pages):
        cle = _hash(sorted(adaptes.items()), sorted(versions.items()), age)
        if etat.get("_livre", {}).get("cle") != cle:
            print("cohérence du livre : relecture de l'ensemble...", flush=True)
            etat["_livre"] = {"cle": cle, "coherence": coherence_livre(versions, adaptes, age, mots, noms, journal)}
            _sauver(fichier, etat)
    ecrire_reprise(dossier, pages, etat, age, noms, source.name, suiv, suffixe)
    copie = dossier / f"texte_6ans_v{suiv}_auteur.md"
    if not etiquette and not copie.exists():
        copie.write_text((dossier / f"texte_6ans_v{suiv}.md").read_text(encoding="utf-8"), encoding="utf-8")
        print(f"à retravailler : {copie.name} (copie de la v{suiv} ; le code ne la modifiera jamais)")


def ecrire_reprise(dossier, pages, etat, age, noms, nom_source, suiv, suffixe=""):
    tete = (dossier / "texte.md").read_text(encoding="utf-8").splitlines()[0]
    v2, rap = [tete + f" (adapté à {age} ans, version {suiv} du modèle)", ""], ["# Rapport de la seconde couche", "",
              f"Part de `{nom_source}` (version de l'auteur), jamais modifié. Âge cible : {age} ans.", ""]
    for p in pages:
        e = etat.get(str(p["num"]), {})
        r = e.get("reprise")
        if not r:
            continue
        v2 += [_titre(p), "", r["adapte"], ""] + e.get("notes", []) + ([""] if e.get("notes") else [])
        av, ap = r["mesures"]["avant"], r["mesures"]["apres"]
        rap += [f"## Page {p['num']}", "",
                f"- Seconde couche : {'validée' if r['ok'] else 'DÉFAUTS PERSISTANTS'} en {r['essais']} essai(s) ; mots par phrase "
                f"{av['mots_par_phrase']} -> {ap['mots_par_phrase']}, phrase la plus longue {av['phrase_max']} -> {ap['phrase_max']}, "
                f"mots longs {av['mots_longs_pct']} % -> {ap['mots_longs_pct']} %"]
        for nom_f in mise_en_page.FORMATS:
            mise_en_page.choisir_format(nom_f)
            d = mise_en_page.disposition(r["adapte"], age, "3:2")
            rap.append(f"- Place ({nom_f}, image 3:2) : {'tient' if d['type'] != 'trop_long' else 'TROP LONG'}, {d['lignes']} lignes, "
                       f"remplissage {d['remplissage']:.0%}")
        mise_en_page.choisir_format("16x24")
        rap += [f"  - {x}" for x in r["problemes"]]
        if r["remplaces"]:
            rap.append("- Mots de ta version qui ne figurent plus (à vérifier) : " + ", ".join(r["remplaces"]))
        rap.append("")
    c = etat.get("_livre", {}).get("coherence")
    if c:
        rap += ["## Cohérence de l'ensemble", "",
                f"- Verdict : {'validée' if c['ok'] else 'NON CONCLUANT' if not c['concluant'] else 'DÉFAUTS'}",
                f"- Lisibilité de l'ensemble : {c['mesures']['mots']} mots, {c['mesures']['mots_par_phrase']} mots par phrase, "
                f"phrase la plus longue {c['mesures']['phrase_max']}, mots longs {c['mesures']['mots_longs_pct']} %"]
        for x in c["problemes"]:
            pg = f" (page{'s' if len(x['pages']) > 1 else ''} {', '.join(map(str, x['pages']))})" if x["pages"] else ""
            rap.append(f"  - [{x['source']}] {x['type']}{pg} : {x['detail']}")
        rap.append("")
    (dossier / f"texte_6ans_v{suiv}{suffixe}.md").write_text("\n".join(v2), encoding="utf-8")
    (dossier / f"rapport_reprise_v{suiv}{suffixe}.md").write_text("\n".join(rap), encoding="utf-8")
    print("\n".join(rap))


def noms_du_dossier(dossier, textes):
    """Noms propres retenus à l'étape 1 (noms_propres.json) ; à défaut, repérage par le code seul."""
    f = Path(dossier) / "noms_propres.json"
    return json.loads(f.read_text(encoding="utf-8"))["noms"] if f.exists() else noms_propres(textes)


def corriger_fichier(dossier, source_nom, sortie_nom, rapport_nom, tri=None):
    """Correction SEULE (orthographe, grammaire, ponctuation) d'un fichier de pages, avec les mêmes garde-fous que la correction
    du texte d'origine. Le fichier source n'est pas modifié. Retourne le chemin de la sortie."""
    dossier = Path(dossier)
    source = dossier / source_nom
    pages = renumeroter(lire_pages(source), source_nom)
    noms = tri["noms"] if tri else noms_propres([p["texte"] for p in pages])
    journal = str(dossier / "journal_texte")
    tete = source.read_text(encoding="utf-8").splitlines()[0]
    sortie, corr = [tete + " (corrigé)", ""], [f"# Corrections de {source_nom}", ""]
    des_noms_par_page = {p["num"]: [c for c in (tri or {}).get("corrections", []) if c["page"] == p["num"]] for p in pages}
    pages = [dict(p, texte=tri_noms.corriger_texte(p["texte"], des_noms_par_page[p["num"]])) for p in pages]   # noms mal écrits
    faites = corriger_pages(pages, noms, journal)
    for p in pages:
        des_noms, c = des_noms_par_page[p["num"]], faites[p["num"]]
        sortie += [_titre(p), "", c["corrige"], ""]
        corr += [f"## Page {p['num']}", ""] + [f"- nom propre : « {x['avant']} » devient « {x['apres']} »" for x in des_noms]             + ([f"- « {x} » devient « {y} »" for x, y in c["corrections"]] or ([] if des_noms else ["- aucune correction"])) \
            + [f"- ATTENTION : {x}" for x in c["problemes"]] + [""]
    (dossier / sortie_nom).write_text("\n".join(sortie), encoding="utf-8")
    (dossier / rapport_nom).write_text("\n".join(corr), encoding="utf-8")
    return dossier / sortie_nom


def valider(dossier):
    """L'auteur valide son texte : SEUL le correcteur passe (orthographe, grammaire), sur sa dernière version
    -> texte_6ans_final.md, corrections_finales.md, valide.json."""
    import datetime
    dossier = Path(dossier)
    vc = version_courante(dossier)
    if not vc:
        raise SystemExit(f"aucune version de l'auteur dans {dossier}")
    n, source = vc
    pages = lire_pages(source)
    pages = renumeroter(pages, source.name)
    noms = noms_propres([p["texte"] for p in pages])
    journal = str(dossier / "journal_texte")
    tete = source.read_text(encoding="utf-8").splitlines()[0]
    final, corr = [tete + " (version finale)", ""], [f"# Corrections de la passe finale (sur {source.name})", ""]
    faites = corriger_pages(pages, noms, journal)
    for p in pages:
        c = faites[p["num"]]
        final += [_titre(p), "", c["corrige"], ""]
        corr += [_titre(p), ""] + ([f"- « {x} » devient « {y} »" for x, y in c["corrections"]] or ["- aucune correction"]) \
            + [f"- ATTENTION : {x}" for x in c["problemes"]] + [""]
    (dossier / "texte_6ans_final.md").write_text("\n".join(final), encoding="utf-8")
    (dossier / "corrections_finales.md").write_text("\n".join(corr), encoding="utf-8")
    (dossier / "valide.json").write_text(json.dumps({"version_auteur": source.name, "date": datetime.date.today().isoformat(),
                                                     "pages": len(pages)}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(corr))


# --- 6. Deux étapes séparées par un contrôle humain (décision du 2026-11-19) -------------

def message_relecteur(source, texte):
    """Message du relecteur IA : les règles de l'adaptation (consigne exacte du réécrivain), le texte d'origine, le texte adapté.
    (Une formulation où la consigne est CITÉE comme document à contrôler a été testée le 2026-11-19 : aucun gain, plus de faux
    positifs et un blocage de Mistral ; abandonnée, voir journal_texte.md et bench/banc_relecteur.py, formulation B.)"""
    regles = lire("agents/prompt_reecrivain.md").split("Réponds UNIQUEMENT")[0].strip()      # la consigne exacte du réécrivain
    return f"## Règles de l'adaptation\n{regles}\n\n## Texte d'origine\n{source}\n\n## Texte adapté\n{texte}"


def verifier_fidelite(source, texte, noms, journal, etiquette, modele=None, reflexion=False):
    """ÉTAPE 1, fidélité et respect de la consigne pour une page adaptée : code (pertes, ordre des noms) + relecteur IA qui
    compare paragraphe par paragraphe au texte d'origine et vérifie, règle par règle, le respect de la consigne du réécrivain.
    Les seuils de lisibilité ne sont PAS appliqués : ils ne sont pas imposés au modèle, ce sont des mesures."""
    pb, mineurs = pertes(source, texte, noms) + ordre_modifie(source, texte, noms), []   # pb : écarts MAJEURS ; mineurs : à noter seulement
    try:
        d = appeler_json(modele or MODELE_FAITS, lire("agents/prompt_relecteur_ia.md"), message_relecteur(source, texte),
                         cles=("ecarts",), journal=journal, etiquette=etiquette, temperature=0.1,
                         max_tokens={False: 2500, "low": 9000}.get(reflexion, 12000), reflexion=reflexion)      # réflexion : plafond plus large (le raisonnement compte dans la génération)
        for x in d["ecarts"] or []:
            if isinstance(x, dict):
                ligne = f"écart ({x.get('type', '?')}) : {x.get('detail', x)}"
                (mineurs if str(x.get("gravite", "majeur")).lower().startswith("min") else pb).append(ligne)
            else:
                pb.append(f"écart : {x}")
    except Exception as x:
        pb.append(f"vérification non concluante : {x}")
    return pb, mineurs


def _ecrire_page(modele, source, journal, etiquette, retours="", precedent=None):
    """Une adaptation avec la consigne agents/prompt_reecrivain.md (la même que le banc).
    Premier essai : le texte de l'auteur seul. Essais suivants (retours + precedent) : le texte de l'auteur ET la version
    précédente du réécrivain, qu'il doit corriger UNIQUEMENT sur les points signalés, sans toucher au reste."""
    if precedent:
        message = f"## Texte de l'auteur (référence)\n{source}\n\n## Ta version précédente\n{precedent}"
    else:
        message = source
    d = appeler_json(modele, lire("agents/prompt_reecrivain.md") + retours, message, cles=("texte_adapte",), journal=journal,
                     etiquette=etiquette, temperature=0.3)
    return str(d["texte_adapte"]).strip()


def choisir_relecteur(relecteur=None, reflexion=None):
    """Relecteur IA de l'étape 1 (2026-11-28) : un autre modèle que le réécrivain, sinon ses écarts lui échappent."""
    if relecteur is None:
        relecteur = CONFIG["roles"]["relecteur"]
        if relecteur == MODELE_ADAPTATEUR:
            raise SystemExit("config.json : le relecteur ne doit pas être le modèle du réécrivain.")
        if reflexion is None:
            reflexion = CONFIG.get("reflexion_relecteur", False)
    return relecteur, reflexion or False


def adapter_fidele(dossier, age=6, essais=3, relecteur=None, reflexion=None):
    """ÉTAPE 1 : réécriture et fidélité à l'original, SANS cohérence globale. Sur <dossier>/texte.md :
    correction (rôle correcteur) ; puis, jusqu'à `essais` fois : réécriture des pages en défaut (rôle adaptateur, consigne
    ecrivain_enfants avec les écarts de l'essai précédent) puis vérification de leur fidélité à l'original et du respect de la
    consigne (rôle relecteur, un autre modèle que le réécrivain). On garde l'essai le moins défectueux ; jamais une version amputée (texte d'origine gardé).
    S'ARRÊTE ensuite : l'auteur contrôle la fidélité, puis valide (valider_fidelite) avant toute étape de cohérence.
    Sorties : texte_corrige.md, texte_adapte.md, rapport_fidelite.md, etat_fidelite.json.
    `relecteur` (modèle Ollama) et `reflexion` (False, True ou niveau nommé « low »...) choisissent le relecteur IA de la boucle
    (défaut : rôle relecteur et reflexion_relecteur de config.json ; un autre modèle demandé : sans réflexion sauf demande) ;
    ils sont consignés dans le rapport. Le relecteur par défaut ne peut pas être le modèle du réécrivain."""
    import time
    relecteur, reflexion = choisir_relecteur(relecteur, reflexion)
    dossier = Path(dossier)
    journal = str(dossier / "journal_texte")
    for nom in ("prompt_reecrivain.md", "prompt_relecteur_ia.md", "prompt_correcteur.md"):     # prompts exacts de CE passage (reproductibilité)
        (dossier / nom).write_text(lire(f"agents/{nom}"), encoding="utf-8")
    chrono = {}
    t0 = time.time()
    print(f"ÉTAPE 1 : noms propres ({MODELE_FAITS})...", flush=True)
    brutes = renumeroter(lire_pages(dossier / "texte.md"), "texte.md")
    textes = {p["num"]: p["texte"] for p in brutes}
    tri = tri_noms.identifier(textes, MODELE_FAITS, journal, noms_propres(list(textes.values())))
    (dossier / "noms_propres.json").write_text(json.dumps(tri, ensure_ascii=False, indent=1), encoding="utf-8")
    for nom in ("prompt_noms_propres.md", "prompt_variantes_noms.md"):
        (dossier / nom).write_text(lire(f"agents/{nom}"), encoding="utf-8")
    chrono["noms propres"] = time.time() - t0
    t0 = time.time()
    print(f"ÉTAPE 1 : correction ({MODELE_CORRECTEUR}), vérification ({MODELE_VERIFICATEUR})...", flush=True)
    corrige = corriger_fichier(dossier, "texte.md", "texte_corrige.md", "corrections.md", tri)
    chrono["correction"] = time.time() - t0
    pages = renumeroter(lire_pages(corrige), "texte_corrige.md")
    noms = tri["noms"]
    sources = {p["num"]: sans_notes(p["texte"]) for p in pages}
    notes = {p["num"]: NOTE.findall(p["texte"]) for p in pages}
    st = {n: {"tent": [], "retours": "", "fini": False} for n in sources}
    t0 = time.time()
    for e in range(1, essais + 1):
        actifs = [n for n in st if not st[n]["fini"]]
        if not actifs:
            break
        print(f"ÉTAPE 1, essai {e}/{essais} : réécriture de {len(actifs)} page(s) ({MODELE_ADAPTATEUR})...", flush=True)
        ecrits = {}
        for n in actifs:
            try:
                derniere = next((t["texte"] for t in reversed(st[n]["tent"]) if t["texte"]), None)     # version précédente, si elle existe
                ecrits[n] = (_ecrire_page(MODELE_ADAPTATEUR, sources[n], journal, f"fid_ecriture_p{n}_e{e}", st[n]["retours"], derniere), None)
            except Exception as x:
                ecrits[n] = ("", f"réécriture non concluante : {x}")
        print(f"ÉTAPE 1, essai {e}/{essais} : vérification de la fidélité de {len(actifs)} page(s) ({relecteur}, réflexion {reflexion or "non"})...", flush=True)
        for n in actifs:
            texte, err = ecrits[n]
            texte = normaliser_structure(sources[n], texte)
            pb, mineurs = ([err], []) if err else verifier_fidelite(sources[n], texte, noms, journal, f"fid_verif_p{n}_e{e}", relecteur, reflexion)
            if not err:
                pb = pb + structure_modifiee(sources[n], texte)
            st[n]["tent"].append({"texte": texte, "problemes": pb, "mineurs": mineurs})      # seuls les majeurs relancent le réécrivain
            if not pb:
                st[n]["fini"] = True
            else:
                st[n]["retours"] = ("\n\nVoici ta version précédente. Corrige-la UNIQUEMENT sur les points suivants, sans modifier le reste du texte. "
                                    "Réponds par le texte complet corrigé :\n" + "\n".join(f"- {x}" for x in pb) + "\n")
    chrono["réécriture et vérification"] = time.time() - t0

    final = {}
    for n, x in st.items():
        tent = x["tent"]
        m = min(reversed([t for t in tent if t["texte"]] or tent),
                key=lambda t: (any(y.startswith("perte") for y in t["problemes"]), len(t["problemes"])))
        if any(y.startswith("perte") for y in m["problemes"]):          # jamais une version amputée : le texte d'origine reste
            m = {"texte": sources[n], "problemes": ["texte d'origine gardé tel quel : toutes les réécritures perdaient du contenu"] + m["problemes"]}
        final[n] = {"texte": m["texte"], "problemes": m["problemes"], "mineurs": m.get("mineurs", []), "essais": len(tent)}

    tete = (dossier / "texte.md").read_text(encoding="utf-8").splitlines()[0]
    out = [tete + " (adapté, en attente du contrôle de fidélité par l'auteur)", ""]
    for p in pages:
        n = p["num"]
        out += [_titre(p), "", final[n]["texte"], ""] + notes[n] + ([""] if notes[n] else [])
    (dossier / "texte_adapte.md").write_text("\n".join(out), encoding="utf-8")

    R = [f"# Étape 1 : réécriture et fidélité (âge cible {age} ans)", "",
         f"Modèles : correction {MODELE_CORRECTEUR} ; réécriture {MODELE_ADAPTATEUR} ; vérification {relecteur} (réflexion : {reflexion or "non"}). Jusqu'à {essais} essais par page.", "",
         "**La cohérence globale n'est PAS faite : elle ne se lance qu'après ton contrôle de la fidélité.**",
         "Relis `texte_adapte.md` (les pages à relire en priorité sont en tête de liste), corrige dans `texte_adapte_auteur.md`, "
         "puis `python texte_auteur.py valider_fidelite <dossier>`.", "", "## Durées", ""]
    R += [f"- {k} : {v / 60:.1f} min" for k, v in chrono.items()] + [""]
    R += ["## Noms propres", "", f"- Retenus : {', '.join(noms) or 'aucun'}",
          f"- Mots à majuscule écartés : {', '.join(tri['ecartes']) or 'aucun'}"]
    R += [f"- Corrigé page {c['page']} : « {c['avant']} » devient « {c['apres']} » ({c['phrase']})" for c in tri["corrections"]]
    R += [f"- ATTENTION : {x}" for x in tri["problemes"]] + [""]
    R += ["## Pages", ""]
    for n in sorted(final, key=lambda k: (not final[k]["problemes"], k)):
        m1, m2 = _mesures(sources[n], noms), _mesures(final[n]["texte"], noms)
        R.append(f"- Page {n} : {'validée par le contrôle' if not final[n]['problemes'] else 'À RELIRE EN PRIORITÉ'} en {final[n]['essais']} essai(s) ; "
                 f"{m1['mots']} -> {m2['mots']} mots ; mots par phrase {m1['mots_par_phrase']} -> {m2['mots_par_phrase']} ; "
                 f"phrase max {m1['phrase_max']} -> {m2['phrase_max']} ; mots longs {m1['mots_longs_pct']} % -> {m2['mots_longs_pct']} %")
        R += [f"  - {x}" for x in final[n]["problemes"]]
        R += [f"  - à noter (mineur, sans réécriture) : {x}" for x in final[n]["mineurs"]]
    (dossier / "rapport_fidelite.md").write_text("\n".join(R), encoding="utf-8")
    (dossier / "etat_fidelite.json").write_text(json.dumps({str(n): st[n]["tent"] for n in st}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(R))


def _hash_fichier(f):
    return hashlib.sha1(Path(f).read_bytes()).hexdigest()


def valider_fidelite(dossier):
    """L'auteur déclare qu'il a contrôlé la fidélité : enregistre le fichier retenu (texte_adapte_auteur.md ; copie de
    texte_adapte.md s'il n'existe pas, c'est-à-dire « validé tel quel ») et son empreinte. La cohérence refuse de se lancer
    si le texte change ensuite."""
    import datetime
    dossier = Path(dossier)
    auteur = dossier / "texte_adapte_auteur.md"
    if not auteur.exists():
        modele = dossier / "texte_adapte.md"
        if not modele.exists():
            raise SystemExit("rien à valider : lancer d'abord l'étape 1 (adapter_fidele)")
        auteur.write_text(modele.read_text(encoding="utf-8"), encoding="utf-8")
        print("texte_adapte_auteur.md n'existait pas : copie de texte_adapte.md, validée telle quelle")
    (dossier / "fidelite_validee.json").write_text(json.dumps(
        {"fichier": auteur.name, "empreinte": _hash_fichier(auteur), "date": datetime.date.today().isoformat(),
         "pages": len(lire_pages(auteur))}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"fidélité validée par l'auteur : {auteur.name}")


def coherence_humaine(dossier, age=6):
    """ÉTAPE 2 : cohérence globale de l'histoire, UNIQUEMENT sur un texte dont l'auteur a validé la fidélité et qui n'a pas changé
    depuis. Le texte adapté est lu seul. Sortie : rapport_coherence.md."""
    dossier = Path(dossier)
    v = dossier / "fidelite_validee.json"
    if not v.exists():
        raise SystemExit("cohérence refusée : la fidélité n'a pas été validée par l'auteur (valider_fidelite)")
    info = json.loads(v.read_text(encoding="utf-8"))
    f = dossier / info["fichier"]
    if not f.exists() or _hash_fichier(f) != info["empreinte"]:
        raise SystemExit(f"cohérence refusée : {info['fichier']} a changé depuis la validation de la fidélité du {info['date']} "
                         "(relire puis relancer valider_fidelite)")
    pages = renumeroter(lire_pages(f), f.name)
    adaptes = {p["num"]: sans_notes(p["texte"]) for p in pages}
    corriges = {p["num"]: p["texte"] for p in renumeroter(lire_pages(dossier / "texte_corrige.md"), "texte_corrige.md")}
    noms = noms_du_dossier(dossier, list(corriges.values()) + list(adaptes.values()))
    print(f"ÉTAPE 2 : cohérence globale de l'histoire ({MODELE_FAITS}) sur {f.name}...", flush=True)
    coh = coherence_livre(corriges, adaptes, age, (10, 1000), noms, str(dossier / "journal_texte"))
    R = [f"# Étape 2 : cohérence globale (texte validé par l'auteur : `{f.name}`)", "",
         f"- Verdict : {'validée' if coh['ok'] else 'NON CONCLUANT' if not coh['concluant'] else 'DÉFAUTS'}",
         f"- Lisibilité de l'ensemble (mesure) : {coh['mesures']['mots']} mots, {coh['mesures']['mots_par_phrase']} mots par phrase, "
         f"phrase la plus longue {coh['mesures']['phrase_max']}, mots longs {coh['mesures']['mots_longs_pct']} %"]
    for x in coh["problemes"]:
        pg = f" (page{'s' if len(x['pages']) > 1 else ''} {', '.join(map(str, x['pages']))})" if x["pages"] else ""
        R.append(f"  - [{x['source']}] {x['type']}{pg} : {x['detail']}")
    (dossier / "rapport_coherence.md").write_text("\n".join(R), encoding="utf-8")
    print("\n".join(R))


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("etape", choices=("corriger", "adapter", "tout", "reprendre", "valider", "fidelite", "valider_fidelite", "coherence"))
    a.add_argument("dossier", help="dossier de l'histoire, contenant texte.md")
    a.add_argument("--age", type=int, default=6)
    a.add_argument("--mots", default="10,1000", help="nombre de mots par page adaptée : minimum,maximum (la place réelle "
                   "dans le livre est contrôlée à part par mise_en_page.py)")
    a.add_argument("--modele", help="reprendre : modèle Ollama pour la réécriture (défaut : rôle adaptateur de config.json)")
    a.add_argument("--relecteur", help="fidelite : modèle Ollama du relecteur IA de la boucle (défaut : rôle relecteur)")
    a.add_argument("--reflexion", default="", help="fidelite : réflexion du relecteur (oui, non, ou un niveau : low, medium...) ; absent = réglage de config.json")
    a.add_argument("--etiquette", default="", help="reprendre : suffixe des fichiers de sortie (comparaison de modèles), sans copie _auteur")
    x = a.parse_args()
    if x.etape == "reprendre":
        reprendre(x.dossier, x.age, tuple(int(v) for v in x.mots.split(",")), x.modele, x.etiquette)
        raise SystemExit
    if x.etape == "fidelite":
        adapter_fidele(x.dossier, x.age, relecteur=x.relecteur, reflexion={"": None, "oui": True, "non": False}.get(x.reflexion, x.reflexion))
        raise SystemExit
    if x.etape == "valider_fidelite":
        valider_fidelite(x.dossier)
        raise SystemExit
    if x.etape == "coherence":
        coherence_humaine(x.dossier, x.age)
        raise SystemExit
    if x.etape == "valider":
        valider(x.dossier)
        raise SystemExit
    executer(x.dossier, ("corriger", "adapter") if x.etape == "tout" else (x.etape,), x.age,
             tuple(int(v) for v in x.mots.split(",")))
