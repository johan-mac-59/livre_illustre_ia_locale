"""Noms propres d'une histoire : le code relève les candidats, un modèle dit lesquels en sont (2026-11-26).

1. Le code relève tous les mots à majuscule, avec des phrases où ils apparaissent.
2. Le modèle garde ceux qui sont des noms propres. Il ne peut rien ajouter à la liste.
3. Le code cherche les occurrences qui ressemblent à un nom retenu sans être écrites comme lui (minuscule, accent, faute
   de frappe) et le modèle dit, phrase par phrase, si c'est ce nom mal écrit ; le code fait alors le remplacement.
   Entre deux noms retenus qui se ressemblent, le moins fréquent est le suspect.
Si le modèle ne répond pas à l'étape 2, tous les candidats sont gardés (contrôle prudent) et le résultat le dit.
"""
import difflib
import re
import unicodedata
from collections import Counter

from llm import appeler_json, lire

MOT = re.compile(r"(?<![\wÀ-ÿ])[^\W\d_]+(?:-[^\W\d_]+)*")
NOTE = re.compile(r"\[[^\]]*\]")


def neutre(mot):
    return "".join(c for c in unicodedata.normalize("NFD", mot.lower()) if unicodedata.category(c) != "Mn")


def _occurrences(textes):
    """[(page, début, fin, mot)] dans le texte de lecture seul (les notes entre crochets sont masquées, positions gardées)."""
    res = []
    for page, texte in textes.items():
        lu = NOTE.sub(lambda m: " " * len(m.group()), texte)
        res += [(page, m.start(), m.end(), m.group()) for m in MOT.finditer(lu)]
    return res


def _phrase(texte, debut, fin, marquer=False):
    g = max(texte.rfind(c, 0, debut) for c in ".!?…\n") + 1
    d = min([i for i in (texte.find(c, fin) for c in ".!?…\n") if i >= 0] or [len(texte)]) + 1
    if marquer:
        return (texte[g:debut] + "**" + texte[debut:fin] + "**" + texte[fin:d]).strip()
    return texte[g:d].strip()


def ressemble(mot, nom):
    """Le mot pourrait-il être ce nom mal écrit ? (au moins 3 lettres, longueurs proches, écriture différente)"""
    if mot == nom or len(mot) < 3 or abs(len(mot) - len(nom)) > 2:
        return False
    return difflib.SequenceMatcher(None, neutre(mot), neutre(nom)).ratio() >= 0.75


def identifier(textes, modele, journal, secours):
    """textes : {page: texte}. Retourne {noms, corrections, ecartes, concluant, problemes} ; corrections :
    [{page, debut, fin, avant, apres, phrase}]. secours : liste utilisée si le modèle ne répond pas."""
    occ = _occurrences(textes)
    majuscules = [o for o in occ if o[3][0].isupper() and len(o[3]) > 1]
    compte = Counter(o[3] for o in majuscules)
    problemes = []
    blocs = []
    for mot in sorted(compte):
        phrases = list(dict.fromkeys(_phrase(textes[p], a, b) for p, a, b, m in majuscules if m == mot))[:3]
        blocs.append(f"### {mot}\n" + "\n".join(f"- {x}" for x in phrases))
    concluant = True
    try:
        d = appeler_json(modele, lire("agents/prompt_noms_propres.md"), "\n\n".join(blocs), cles=("noms_propres",),
                         journal=journal, etiquette="noms_propres", temperature=0.1, max_tokens=2000)
        noms = sorted({str(n) for n in d["noms_propres"]} & set(compte))
        if compte and not noms:
            raise ValueError("aucun nom retenu")
    except Exception as x:
        concluant, noms = False, sorted(set(secours))
        problemes.append(f"tri des noms propres non concluant, tous les candidats du code sont gardés : {x}")

    cas = []
    if concluant:
        for p, a, b, mot in occ:
            proches = [n for n in noms if ressemble(mot, n) and (mot not in noms or compte[n] > compte[mot])]
            if proches:
                nom = max(proches, key=lambda n: (difflib.SequenceMatcher(None, neutre(mot), neutre(n)).ratio(), compte[n]))
                cas.append({"page": p, "debut": a, "fin": b, "avant": mot, "apres": nom,
                            "phrase": _phrase(textes[p], a, b, marquer=True)})
    corrections = []
    if cas:
        message = "## Noms propres\n" + ", ".join(noms) + "\n\n## Cas\n" + "\n".join(
            f"{k}. mot : {c['avant']} ; ressemble à : {c['apres']} ; phrase : {c['phrase']}" for k, c in enumerate(cas, 1))
        try:
            d = appeler_json(modele, lire("agents/prompt_variantes_noms.md"), message, cles=("cas",), journal=journal,
                             etiquette="variantes_noms", temperature=0.1, max_tokens=3000)
            oui = {int(x["id"]) for x in d["cas"] if isinstance(x, dict) and x.get("mal_ecrit") is True}
            corrections = [c for k, c in enumerate(cas, 1) if k in oui]
        except Exception as x:
            concluant = False
            problemes.append(f"vérification des noms mal écrits non concluante ({len(cas)} cas à relire) : {x}")
    fautifs = {c["avant"] for c in corrections}
    restants = Counter(m for p, a, b, m in occ if not any(c["page"] == p and c["debut"] == a for c in corrections))
    noms = [n for n in noms if n not in fautifs or restants[n]]          # un nom qui n'était qu'une faute disparaît
    return {"noms": noms, "corrections": corrections, "ecartes": sorted(set(compte) - set(noms) - fautifs),
            "cas_examines": cas, "concluant": concluant, "problemes": problemes}


def corriger_texte(texte, corrections):
    """Applique les remplacements d'UNE page (de la fin vers le début, pour garder les positions)."""
    for c in sorted(corrections, key=lambda c: -c["debut"]):
        if texte[c["debut"]:c["fin"]] == c["avant"]:
            texte = texte[:c["debut"]] + c["apres"] + texte[c["fin"]:]
    return texte
