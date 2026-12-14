"""Corrections jugées une par une (2026-11-29) : le correcteur propose un texte, le CODE en extrait chaque
changement, un autre modèle (le vérificateur) l'accepte ou le refuse, et le code applique les changements acceptés sur le
texte de l'auteur. Les paragraphes et les notes de l'auteur ne sont donc jamais réécrits.
"""
import bisect
import difflib
import hashlib
import json
import re
import time
from pathlib import Path

import llm

MOT = re.compile(r"⟦NOTE\d+⟧|[\wÀ-ÿ]+(?:['’-][\wÀ-ÿ]+)*|[^\w\s]")


def changements(avant, apres):
    """Changements mot à mot : [{debut, fin, texte, ancien, nouveau}] ; avant[debut:fin] devient `texte`."""
    a, b = list(MOT.finditer(avant)), list(MOT.finditer(apres))
    res = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [m.group() for m in a], [m.group() for m in b],
                                                      autojunk=False).get_opcodes():
        if op == "equal":
            continue
        # un remplacement à cheval sur deux lignes est coupé à la fin de ligne : la ligne du bas reçoit ses derniers mots
        coupe = next((i for i in range(i1 + 1, i2) if "\n" in avant[a[i - 1].end():a[i].start()]), None)
        parties = [(i1, i2, j1, j2)]
        if op == "replace" and coupe:
            milieu = max(j1, j2 - (i2 - coupe))
            parties = [(i1, coupe, j1, milieu), (coupe, i2, milieu, j2)]
        for p in parties:
            _ajouter(res, avant, apres, a, b, op if len(parties) == 1 or p[3] > p[2] else "delete", *p)
    return res


def _ajouter(res, avant, apres, a, b, op, i1, i2, j1, j2):
    ancien, nouveau = " ".join(m.group() for m in a[i1:i2]), " ".join(m.group() for m in b[j1:j2])
    if "⟦" in ancien + nouveau:                      # un repère de note n'est jamais modifié
        return
    if op == "replace":
        debut, fin, texte = a[i1].start(), a[i2 - 1].end(), apres[b[j1].start():b[j2 - 1].end()]
    elif op == "insert":
        debut = fin = a[i1 - 1].end() if i1 else 0
        texte = apres[b[j1 - 1].end() if j1 else 0:b[j2 - 1].end()]
    else:
        debut, fin, texte = a[i1 - 1].end() if i1 else 0, a[i2 - 1].end(), ""
    if "\n" in avant[debut:fin]:                     # jamais de retour à la ligne perdu : le texte de l'auteur reste
        return
    texte = texte.replace("\n", " ")
    res.append({"debut": debut, "fin": fin, "texte": texte, "ancien": ancien, "nouveau": nouveau})


def appliquer(texte, liste):
    """Applique des changements (issus d'un même texte) de la fin vers le début ; espace gardée autour des guillemets."""
    for c in sorted(liste, key=lambda c: (c["debut"], c["fin"]), reverse=True):
        avant, apres, nouveau = texte[:c["debut"]], texte[c["fin"]:], c["texte"]
        if nouveau.startswith("»") and avant and not avant[-1].isspace():
            nouveau = " " + nouveau
        if nouveau.endswith("«") and apres and not apres[0].isspace():
            nouveau += " "
        texte = avant + nouveau + apres
    return texte


def paragraphe(texte, c):
    """(paragraphe d'origine, le même avec ce seul changement)."""
    debut = texte.rfind("\n", 0, c["debut"]) + 1
    fin = texte.find("\n", c["fin"])
    fin = len(texte) if fin < 0 else fin
    local = dict(c, debut=c["debut"] - debut, fin=c["fin"] - debut)
    return texte[debut:fin], appliquer(texte[debut:fin], [local])


def texte_coupe(journal, etiquette):
    """Texte corrigé d'une réponse inutilisable parce que coupée au plafond (sa liste de corrections, dont le code n'a pas
    besoin, tourne en boucle) : le texte vient avant la liste, il est complet. None s'il est lui-même coupé."""
    if not journal:
        return None
    for f in sorted(Path(journal).glob(f"*_{etiquette}.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        m = re.search(r'"texte_corrige"\s*:\s*("(?:[^"\\]|\\.)*")', json.loads(f.read_text(encoding="utf-8"))["reponse"])
        if m:
            return json.loads(m.group(1))
    return None


def forme_apostrophe(avant, c):
    """Vrai si le changement ne porte que sur la forme de l'apostrophe, que la mise en page règle partout."""
    return avant[c["debut"]:c["fin"]].replace("\u2019", "'") == c["texte"].replace("\u2019", "'")


def proposer(texte, modele, journal, etiquette):
    """Changements proposés par le correcteur, en UN appel. Seul le texte qu'il rend compte, mot à mot : un paragraphe
    fusionné ou un repère de note oublié ne coûte plus de second essai, puisque le code applique sur le texte de l'auteur.
    Retourne (changements, problème ou None)."""
    masque, notes = texte, []
    for k, n in enumerate(re.findall(r"\[[^\]]*\]", texte), 1):
        masque, notes = masque.replace(n, f"⟦NOTE{k}⟧", 1), notes + [n]
    try:
        d = llm.appeler_json(modele, llm.lire("agents/prompt_correcteur.md"), masque, cles=("texte_corrige",), journal=journal,
                             etiquette=etiquette, temperature=0.1, max_tokens=4000)
        corrige = str(d["texte_corrige"])
    except Exception as x:
        corrige = texte_coupe(journal, etiquette)
        if corrige is None:
            return [], f"correction non concluante : {x}"
    # apostrophes ramenées à la forme de l'auteur : un changement d'apostrophe seule disparaît ainsi
    corrige = corrige.replace("\u2019", "'") if "\u2019" not in masque else corrige
    liste = [c for c in changements(masque, corrige.strip()) if not forme_apostrophe(masque, c)]
    for k, n in enumerate(notes, 1):                    # positions ramenées sur le texte avec ses notes
        repere = f"⟦NOTE{k}⟧"
        pos, ecart = masque.index(repere), len(n) - len(repere)
        for c in liste:
            if c["debut"] >= pos + len(repere):
                c["debut"], c["fin"] = c["debut"] + ecart, c["fin"] + ecart
        masque = masque.replace(repere, n, 1)
    return liste, None


PASSAGES = {"histoire": 1, "livre": 2}      # l'auteur, 2026-11-29 : une première lecture, deux pour le livre entier


def corriger_lot(textes, correcteur_modele, verificateur_modele, journal, usage="histoire", reflexion="low", suivi=None,
                 sauver=None):
    """Chaîne complète pour des pages {clé: texte} : proposer, vérifier chaque changement, appliquer les acceptés sur le
    texte de l'auteur. Un seul modèle à la fois en mémoire : toutes les propositions, puis toutes les vérifications.
    Pour le livre entier, la seconde lecture porte sur le texte déjà corrigé par la première : une entrée différente, pour
    que le correcteur ne répète pas simplement sa réponse. Un changement déjà refusé n'est pas resoumis.
    Retourne {clé: {corrige, acceptes, refuses, non_concluants, problemes}}. Sans verdict, le texte de l'auteur est gardé."""
    res = {k: {"corrige": t, "acceptes": [], "refuses": [], "non_concluants": [], "problemes": []} for k, t in textes.items()}
    dire = suivi or (lambda *_: None)
    for n in range(1, PASSAGES[usage] + 1):
        listes = {}
        for i, k in enumerate(res, 1):
            courant, t0 = res[k]["corrige"], time.time()
            liste, probleme = proposer(courant, correcteur_modele, journal, f"correction_{k}_l{n}")
            if probleme:
                res[k]["problemes"].append(f"lecture {n} : {probleme}")
            deja = {(c["ancien"], c["nouveau"], paragraphe(c["sur"], c)[0]) for c in res[k]["refuses"]}
            liste = grouper(courant, liste)
            listes[k] = [c for c in liste if (c["ancien"], c["nouveau"], paragraphe(courant, c)[0]) not in deja]
            dire(f"lecture {n}, correction {i}/{len(res)} {k} : {time.time() - t0:.1f} s, {len(listes[k])} changement(s)")
        for i, k in enumerate(res, 1):
            courant, t0 = res[k]["corrige"], time.time()
            avis = verifier(courant, listes[k], verificateur_modele, journal, f"verification_{k}_l{n}", reflexion)
            juges = [dict(c, lecture=n, sur=courant, **a) for c, a in zip(listes[k], avis)]
            for cle, verdict in (("acceptes", True), ("refuses", False), ("non_concluants", None)):
                res[k][cle] += [c for c in juges if c["accepte"] is verdict]
            res[k]["corrige"] = appliquer(courant, [c for c in juges if c["accepte"] is True])
            dire(f"lecture {n}, vérification {i}/{len(res)} {k} : {time.time() - t0:.1f} s, "
                 f"{sum(c['accepte'] is True for c in juges)}/{len(juges)} accepté(s), "
                 f"{sum(c['accepte'] is None for c in juges)} non concluant(s)")
            if sauver:
                sauver(res)
    return res


def corriger(texte, correcteur_modele, verificateur_modele, journal, etiquette, usage="histoire", reflexion="low"):
    """La même chaîne pour une seule page."""
    return corriger_lot({etiquette: texte}, correcteur_modele, verificateur_modele, journal, usage, reflexion)[etiquette]


PROMPT_VERIFICATEUR = "agents/prompt_verificateur_correction.md"


def debuts_de_phrases(texte):
    """Positions où commence une phrase : début de ligne, ou après . ! ? … hors guillemets. Une réplique entre guillemets
    reste entière avec la phrase qui la porte."""
    res, ouvert, fin = [0], False, False
    for i, car in enumerate(texte):
        if car == "\n":
            res.append(i + 1)
            ouvert, fin = False, False
        elif car in "«“" or (car == '"' and not ouvert):
            ouvert = True
        elif car in '»”"':
            ouvert = False
            fin = texte[:i].rstrip()[-1:] in tuple(".!?…") and texte[i + 1:].lstrip()[:1].isupper()
        elif car in ".!?…" and not ouvert:
            fin = True
        elif fin and not car.isspace():
            res.append(i)
            fin = False
    return res


def grouper(texte, liste):
    """Les changements d'une même phrase forment UNE correction (2026-11-29) : jugé seul, un changement laisse la
    phrase fausse et le vérificateur le refuse."""
    debuts, phrases = debuts_de_phrases(texte), {}
    for c in liste:
        phrases.setdefault(bisect.bisect_right(debuts, c["debut"]), []).append(c)
    res = []
    for groupe in phrases.values():
        if len(groupe) == 1:
            res.append(groupe[0])
            continue
        groupe = sorted(groupe, key=lambda c: (c["debut"], c["fin"]))
        debut, fin = groupe[0]["debut"], max(c["fin"] for c in groupe)
        local = [dict(c, debut=c["debut"] - debut, fin=c["fin"] - debut) for c in groupe]
        res.append({"debut": debut, "fin": fin, "texte": appliquer(texte[debut:fin], local),
                    "ancien": " … ".join(c["ancien"] for c in groupe), "nouveau": " … ".join(c["nouveau"] for c in groupe),
                    "parties": len(groupe)})
    return sorted(res, key=lambda c: c["debut"])


def phrase(texte, c):
    """(phrase d'origine, la même avec ce seul changement)."""
    debuts = debuts_de_phrases(texte)
    i = bisect.bisect_right(debuts, c["debut"])
    debut, fin = debuts[i - 1], max(debuts[i] if i < len(debuts) else len(texte), c["fin"])
    segment = texte[debut:fin].rstrip()
    fin = debut + max(len(segment), c["fin"] - debut)
    segment = texte[debut:fin]
    return segment, appliquer(segment, [dict(c, debut=c["debut"] - debut, fin=c["fin"] - debut)])


def sans_reperes(texte):
    return re.sub(r"⟦NOTE\d+⟧|\[[^\]]*\]", "", texte).strip()


def reste_de_page(texte, c):
    """La page entière, le paragraphe jugé remplacé par un repère."""
    debut = texte.rfind("\n", 0, c["debut"]) + 1
    fin = texte.find("\n", c["fin"])
    fin = len(texte) if fin < 0 else fin
    return re.sub(r"⟦NOTE\d+⟧|\[[^\]]*\]", "", texte[:debut] + "(paragraphe jugé)" + texte[fin:]).strip()


def verifier(texte, liste, modele, journal, etiquette, reflexion=False, prompt=PROMPT_VERIFICATEUR):
    """Verdict du vérificateur pour chaque correction : [{accepte: True | False | None, raison}]. Un appel par page ;
    contrôle interrompu ou verdict absent = None, « non concluant », et le texte de l'auteur est gardé.
    Un prompt dont le nom finit par `_ab.md` compare deux versions sans dire laquelle est l'originale (ordre tiré du texte
    lui-même) : la correction n'est acceptée que si la version corrigée est jugée la seule correcte."""
    if not liste:
        return []
    ab = prompt.endswith("_ab.md")
    blocs, cles = [], []
    for k, c in enumerate(liste, 1):
        if ab:
            origine, corrige = paragraphe(texte, c)
            contexte = f"Reste de la page :\n{reste_de_page(texte, c)}\n"
            lettre = "AB"[hashlib.sha1((origine + corrige).encode()).digest()[0] % 2]       # place de la version corrigée
            a, b = (corrige, origine) if lettre == "A" else (origine, corrige)
            cles.append(lettre)
            blocs.append(f"## Comparaison {k}\n{contexte}Version A : {a}\nVersion B : {b}")
        else:
            origine, corrige = phrase(texte, c)
            blocs.append(f"## Correction {k}\nPhrase d'origine : {origine}\nPhrase corrigée : {corrige}")
    if not ab:
        blocs.insert(0, f"## Page entière d'origine\n{sans_reperes(texte)}")
    res = [{"accepte": None, "raison": "non concluant"} for _ in liste]
    try:
        d = llm.appeler_json(modele, llm.lire(prompt), "\n\n".join(blocs), cles=("avis",), journal=journal, etiquette=etiquette,
                             temperature=0.1, max_tokens=12000 if reflexion else 4000, reflexion=reflexion)
        for x in d["avis"] or []:
            k = int(x.get("numero", 0)) - 1
            if not 0 <= k < len(res):
                continue
            if ab:
                v = str(x.get("correcte", "")).strip().lower()
                accepte = v == cles[k].lower() if v in ("a", "b", "les deux", "aucune") else None
            else:
                v = str(x.get("verdict", "")).strip().lower()
                accepte = True if v.startswith("accept") else False if v.startswith("refus") else None
            res[k] = {"accepte": accepte, "raison": str(x.get("raison", ""))}
    except Exception as x:
        res = [{"accepte": None, "raison": f"non concluant : {x}"} for _ in liste]
    return res
