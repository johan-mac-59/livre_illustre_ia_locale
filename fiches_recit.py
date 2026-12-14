"""Fiches visuelles d'un texte : création, vérification, corrections. `python fiches_recit.py <dossier> [--createur <modèle>] [--nom <nom>]`.

Lit commande.json et texte.md. Écrit fiches.json et rapport_fiches.md. Une fiche est un portrait du sujet immobile (l'auteur,
2026-12-09) : des rubriques (valeur, origine, source recopiée), sans action, émotion ni histoire ; `description(fiche)` donne le
texte transmis au metteur en scène et au dessinateur, les sources restent pour le contrôle. Si fiches.json existe déjà, il n'est pas recréé : on le
vérifie. Créateur (rôle `createur_fiches`) et vérificateur (rôle `verificateur_fiches`) sont deux modèles différents.
Vérification : un appel par fiche contre le texte entier, puis un passage d'ensemble pour les oublis. Au moins deux passages
d'ensemble (2026-12-08) : celui qui suit des corrections, ou à défaut un second forcé.

Alerte restante = arrêt (2026-12-10) : si une alerte subsiste après les corrections (fiche non conforme, oubli,
vérification non concluante), fiches.json la liste dans `a_revoir` et le programme s'arrête (code 2). Aucune étape suivante ne
lit ces fiches (`charger` refuse) tant qu'un humain n'est pas intervenu : il corrige fiches.json s'il le faut, puis
`python fiches_recit.py valider <dossier>` enregistre sa décision avec l'empreinte des fiches (toute modification ultérieure
la rend caduque).
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import ecrivain
from llm import CONFIG, appeler_json, lire

TOURS = 5      # tours de correction au plus
ORIGINES = ("texte", "commande", "proposé")
MOTS_MAX = 30  # mots au plus dans une valeur de rubrique
ABSENCES = {"aucun", "aucune", "néant", "rien", "sans", "pas de signe distinctif", "aucun signe distinctif", "non précisé",
            "inconnu", "inconnue", "sans objet"}   # valeurs qui disent une absence (2026-12-10 : rubrique omise)
RUBRIQUES = {   # mêmes listes que les consignes de création et de correction des fiches (espèce et genre ajoutés par l'auteur, 2026-12-10)
    "personnage": ["espèce", "genre", "âge apparent", "corpulence", "visage", "cheveux", "vêtements", "signe distinctif", "taille"],
    "animal": ["espèce", "taille", "peau ou pelage", "couleurs", "traits marquants"],
    "objet": ["forme", "dimension", "matière", "couleurs", "éléments visibles"],
    "décor": ["nature du lieu", "dimension", "éléments", "matières"],
}


def appartient(fiche, fiches):
    """Vrai si le nom de la fiche dit une appartenance à un autre sujet fiché (« X de Y », Y ayant sa fiche) : règle du
    10 décembre 2026, un objet ou décor qui appartient à quelqu'un a droit à une fiche, donc jamais retiré en silence."""
    nom = " " + _norme(str(fiche.get("nom", ""))) + " "
    for g in fiches.values():
        autre = _norme(str(g.get("nom", "")))
        if g is not fiche and autre and re.search(r"\b(de|du|des|d') ?(la |le |les |l')?" + re.escape(autre) + r"\b", nom):
            return True
    return False


def empreinte(fiches):
    """Empreinte du contenu des fiches, alertes exclues."""
    net = [{k: v for k, v in f.items() if k != "alerte"} for f in fiches]
    return hashlib.sha256(json.dumps(net, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def a_revoir(data):
    """Alertes restantes d'un fiches.json (anciens fichiers sans `a_revoir` compris)."""
    if "a_revoir" in data:
        return data["a_revoir"]
    return ([f"fiche {f['id']} : {' ; '.join(f['alerte'])}" for f in data["fiches"] if f.get("alerte")]
            + [f"oubli : {o.get('element', o)}" for o in data.get("oublis", [])] + list(data.get("non_concluants", [])))


def charger(d, fichier="fiches.json"):
    """Fiches d'un dossier, pour l'étape suivante. Refuse tant qu'une alerte reste sans intervention humaine."""
    chemin = Path(d) / fichier
    data = json.loads(chemin.read_text(encoding="utf-8"))
    restes = a_revoir(data)
    levee = data.get("validation_humaine", {})
    if restes and levee.get("empreinte") != empreinte(data["fiches"]):
        raise SystemExit(f"ARRÊT : {chemin} garde {len(restes)} alerte(s), à revoir par un humain avant l'étape suivante :\n"
                         + "\n".join(f"- {x}" for x in restes)
                         + f"\nCorriger le fichier s'il le faut, puis : python fiches_recit.py valider {d}"
                         + (f" --fichier {fichier}" if fichier != "fiches.json" else ""))
    return data["fiches"]


def valider(d, fichier="fiches.json"):
    """Enregistre l'intervention humaine sur les fiches telles qu'elles sont maintenant."""
    import datetime
    chemin = Path(d) / fichier
    data = json.loads(chemin.read_text(encoding="utf-8"))
    restes = a_revoir(data)
    data["validation_humaine"] = {"date": datetime.datetime.now().isoformat(timespec="seconds"),
                                  "empreinte": empreinte(data["fiches"]), "alertes_vues": restes}
    chemin.write_text(js(data), encoding="utf-8")
    print(f"{chemin} : intervention humaine enregistrée ({len(restes)} alerte(s) vues).")


def valeurs(f):
    """Les rubriques d'une fiche en un texte : « rubrique : valeur ; ... », sans origine ni source."""
    return " ; ".join(f"{r.get('rubrique')} : {str(r.get('valeur', '')).strip().rstrip('.')}" for r in f.get("rubriques") or [])


def description(f):
    """Ce qui est transmis au metteur en scène et au dessinateur : le nom et les valeurs, rien d'autre."""
    return f"{f['nom']} : {valeurs(f)}."


def _norme(x):
    x = x.lower().replace("’", "'").replace("«", " ").replace("»", " ").replace(" ", " ")
    return re.sub(r"[^\w']+", " ", x).strip()


def fusionner_doublons(f):
    """Même rubrique plusieurs fois dans une fiche : le code la fusionne (valeurs jointes, aucun mot changé ; l'auteur, 2026-12-10).
    Rend la liste des rubriques fusionnées."""
    vues, sortie, fusion = {}, [], []
    for r in f.get("rubriques") or []:
        nom = r.get("rubrique")
        if nom in vues:
            a = vues[nom]
            a["valeur"] = f"{str(a.get('valeur', '')).rstrip('. ')}, {r.get('valeur', '')}"
            if r.get("source") and r.get("source") not in str(a.get("source", "")):
                a["source"] = (f"{a.get('source', '')} … {r['source']}").strip(" …")
            if a.get("origine") == "proposé" and r.get("origine") in ("texte", "commande"):
                a["origine"] = r["origine"]
            fusion.append(nom)
        else:
            vues[nom] = dict(r)
            sortie.append(vues[nom])
    f["rubriques"] = sortie
    return fusion


def noms_en_double(fiches):
    """Fiches qui portent le même nom qu'une fiche précédente (chaque fiche a un nom unique) ; la première garde son nom."""
    par_nom = {}
    for i, f in fiches.items():
        par_nom.setdefault(_norme(str(f.get("nom", ""))), []).append(i)
    return {i: [ids[0]] for ids in par_nom.values() if len(ids) > 1 for i in ids[1:]}


def controle_code(f, texte, commande, legere=False):
    """Ce que le code vérifie seul : forme des rubriques, sources recopiées mot pour mot, valeurs courtes sans dialogue."""
    pb = []
    if not f.get("rubriques"):
        return ["aucune rubrique"]
    t, c = _norme(texte), _norme(commande)
    admises = RUBRIQUES.get("animal" if f.get("type") in ("animal", "créature", "animal ou créature") else f.get("type"))
    if admises is None:
        pb.append(f"type « {f.get('type')} » inconnu (personnage, animal, objet ou décor)")
    for r in f["rubriques"]:
        if _norme(str(r.get("valeur", ""))) == _norme(str(r.get("rubrique", ""))):    # filet : la consigne le dit déjà
            pb.append(f"rubrique {r.get('rubrique')} : la valeur est égale au nom de la rubrique ; elle doit dire ce qui se dessine")
        if _norme(str(r.get("valeur", ""))) in ABSENCES:
            pb.append(f"rubrique {r.get('rubrique')} : la valeur dit une absence ; une rubrique sans rien à dire est omise")
        if r.get("rubrique") == "signe distinctif" and r.get("origine") == "proposé":
            pb.append("rubrique signe distinctif : proposée ; elle vient seulement du texte ou de la commande, sinon elle est omise")
        if admises is not None and r.get("rubrique") not in admises:
            pb.append(f"rubrique « {r.get('rubrique')} » non admise pour un {f.get('type')} : seules {', '.join(admises)}")
        nom, v, o, src = r.get("rubrique", "?"), str(r.get("valeur", "")), r.get("origine"), str(r.get("source", "")).strip()
        if o not in ORIGINES:
            pb.append(f"rubrique {nom} : origine « {o} » inconnue")
        if not v.strip():
            pb.append(f"rubrique {nom} : valeur vide")
        if len(v.split()) > MOTS_MAX or "«" in v or "»" in v or "?" in v:
            pb.append(f"rubrique {nom} : valeur trop longue ou avec un dialogue")
        if legere:
            continue                                  # livre léger : aucune source à fournir ni à contrôler (2026-12-11)
        if o in ("texte", "commande"):
            base = t if o == "texte" else c
            # chaque phrase citée doit se trouver mot pour mot dans le texte ; qu'elles s'y suivent ou non ne change rien à la preuve
            # (2026-12-10 : vérificateur assoupli, « … » reste accepté entre deux passages)
            morceaux = [m for m in re.split(r"\.\.\.|…|(?<=[.!?»])\s+", src) if _norme(m)]
            if not morceaux:
                pb.append(f"rubrique {nom} : origine {o} sans source")
            for m in morceaux:
                if _norme(m) not in base:
                    pb.append(f"rubrique {nom} : la source « {m.strip()} » ne se trouve pas dans {'le texte' if o == 'texte' else 'la commande'}")
        elif src:
            pb.append(f"rubrique {nom} : une rubrique proposée n'a pas de source")
    return pb


def js(x):
    return json.dumps(x, ensure_ascii=False, indent=1)


def fiches_recit(d, createur=None, nom="fiches", reflexion_createur=None, rigueur=None, verificateur=None, reflexion_verificateur=None, fichier_texte="texte.md"):
    """nom : fichiers <nom>.json, rapport_<nom>.md et journal_<nom> (banc de créateurs : un nom par créateur).
    reflexion_createur : mode réflexion du créateur et du correcteur (défaut : `reflexion_createur_fiches` de config.json, sinon coupé)."""
    createur, verificateur = createur or CONFIG["roles"]["createur_fiches"], verificateur or CONFIG["roles"]["verificateur_fiches"]
    if reflexion_verificateur is None:      # essai d'un autre vérificateur que celui de config.json (2026-12-12) : réflexion à préciser
        reflexion_verificateur = CONFIG.get("reflexion_verificateur_fiches", "low")
    if rigueur is None:
        rigueur = ecrivain.commande(d).get("rigueur", "stricte")
    legere = rigueur in ("légère", "legere")        # livre jeunesse léger : consignes allégées, aucune source à fournir (2026-12-11)
    suffixe = "_jeunesse" if legere else ""
    P_CREATEUR, P_VERIFICATEUR, P_CORRECTEUR = (f"agents/prompt_fiches_recit{suffixe}.md", f"agents/prompt_verificateur_fiches{suffixe}.md",
                                                f"agents/prompt_correcteur_fiche{suffixe}.md")
    if reflexion_createur is None:
        reflexion_createur = CONFIG.get("reflexion_createur_fiches", False)
    if createur == verificateur:
        raise SystemExit("le vérificateur des fiches ne peut pas être leur créateur")
    texte = re.sub(r"^# .*\n", "", (d / fichier_texte).read_text(encoding="utf-8")).strip()
    base = f"{ecrivain.en_texte(ecrivain.commande(d))}\n\n## Texte\n{texte}"
    # l'auteur, 2026-12-10 : chaque vérificateur (et le correcteur) reçoit la consigne exacte du créateur, sans son format de
    # réponse ; une règle n'existe qu'à un seul endroit, la consigne du créateur.
    consigne = "## Consigne du créateur des fiches\n" + lire(P_CREATEUR).split("Réponds UNIQUEMENT")[0].strip()
    journal = str(d / f"journal_{nom}")

    def appel(modele, prompt, entree, cle, etiquette, **reglages):
        plafond = 16000
        if modele.startswith("magistral") and reglages.get("reflexion"):
            # réglages recommandés par Mistral pour son mode réflexion (fiche du modèle) ; les nôtres le faisaient dérailler
            reglages.update(temperature=0.7, top_p=0.95, num_ctx=40000)
            plafond = 40960
        return appeler_json(modele, lire(prompt), entree, cles=(cle,), journal=journal, etiquette=etiquette,
                            max_tokens=plafond, **reglages)[cle]

    def juger(prompt, entree, cle, etiquette):
        try:
            return appel(verificateur, prompt, entree, cle, etiquette, temperature=0.1, reflexion=reflexion_verificateur)
        except Exception as x:
            non_concluants.append(f"{etiquette} : {str(x)[:200]}")      # jamais validé ni planté
            return []

    def arbitrer(i):
        """Le correcteur veut retirer une fiche que le vérificateur n'a pas étiquetée « inutile » (2026-12-11) : le fond
        peut être juste (le défaut dit que la fiche n'a pas lieu d'être, sous une autre étiquette). Question fermée au
        vérificateur : cette fiche devait-elle exister ? Non : retrait ; oui ou réponse inexploitable : désaccord à l'humain."""
        autres = [{"nom": g["nom"], "type": g.get("type"), "pages": g.get("pages")} for j, g in fiches.items() if j != i]
        try:
            r = appeler_json(verificateur, lire("agents/prompt_arbitre_existence_fiche.md"),
                             f"{consigne}\n\n{base}\n\n## Autres fiches\n{js(autres)}\n\n## Fiche\n{js(fiches[i])}",
                             cles=("doit_exister",), journal=journal, etiquette=f"arbitrage_{i}", max_tokens=16000,
                             temperature=0.1, reflexion=reflexion_verificateur)
        except Exception as x:
            non_concluants.append(f"arbitrage {i} : {str(x)[:200]}")
            return False
        historique.append(f"arbitrage de la fiche {i} : doit exister = {r.get('doit_exister')} ({r.get('raison', '')})")
        print(historique[-1], flush=True)
        return r.get("doit_exister") is False

    sortie = d / f"{nom}.json"
    if sortie.exists():
        fiches = json.loads(sortie.read_text(encoding="utf-8"))["fiches"]
    else:
        fiches = appel(createur, P_CREATEUR, base, "fiches", "creation", temperature=0.4, reflexion=reflexion_createur, num_ctx=32768 if reflexion_createur else 16384)
    fiches = {f["id"]: {k: v for k, v in f.items() if k not in ("alerte", "description_en")} for f in fiches}     # une alerte se rejuge ; anglais : étape à part
    a_verifier, tour, passages, historique, non_concluants = list(fiches), 0, 0, [], []
    retires = {}          # sujets jugés sans fiche : id -> nom ; jamais réclamés ni recréés ensuite (2026-12-10)
    inutiles = set()      # fiches que le vérificateur a jugées inutiles : seules elles peuvent être retirées
    desaccords = {}       # oubli réclamé que le correcteur refuse de créer, ou retrait sans jugement « inutile » : à l'humain
    ensemble_change = False

    def liste_retires():
        return ("\n\n## Sujets retirés (jugés sans fiche)\n" + "\n".join(f"- {n}" for n in retires.values())) if retires else ""

    def deja_retire(element):
        e = _norme(str(element))
        return any(e and (_norme(n) in e or e in _norme(n) or _norme(i) in e) for i, n in retires.items())

    def oublis():
        nonlocal passages
        passages += 1
        resume = [{"id": f["id"], "nom": f["nom"], "type": f.get("type"), "pages": f.get("pages"), "rubriques": valeurs(f)}
                  for f in fiches.values()]
        r = juger("agents/prompt_verificateur_oublis.md",
                  f"{consigne}\n\n## Texte\n{texte}\n\n## Fiches\n{js(resume)}{liste_retires()}", "oublis", f"oublis_{passages}")
        ignores = [o for o in r if deja_retire(o.get("element")) or _norme(str(o.get("element"))) in desaccords]
        r = [o for o in r if o not in ignores]
        if ignores:
            historique.append("oublis ignorés (sujets déjà retirés ou en désaccord, à l'humain) : " + " ; ".join(str(o.get("element")) for o in ignores))
        historique.append(f"passage d'ensemble {passages} : " + (" ; ".join(f"{o.get('element')} (page {o.get('page')})"
                                                                            for o in r) or "rien"))
        print(historique[-1], flush=True)
        return r

    commande_txt = ecrivain.en_texte(ecrivain.commande(d))
    justification = set()     # défauts de justification (source mal citée, contenu juste), distingués du contenu dans l'arrêt
    while True:
        defauts = {}
        doubles = noms_en_double(fiches)
        a_verifier = list(dict.fromkeys(a_verifier + list(doubles)))
        for i in a_verifier:
            fusion = fusionner_doublons(fiches[i])
            if fusion:
                historique.append(f"fiche {i} : rubrique(s) en double fusionnée(s) par le code ({', '.join(fusion)})")
            code = controle_code(fiches[i], texte, commande_txt, legere)      # ce qui se compte : le code (2026-12-08)
            if i in doubles:
                code.append(f"le nom « {fiches[i].get('nom')} » est aussi celui de la fiche {', '.join(doubles[i])} : chaque fiche a un nom unique")
            if code:
                defauts[i] = list(code)
                justification.update(x for x in code if "source" in x)
            autres = [{"nom": g["nom"], "type": g.get("type"), "pages": g.get("pages")} for j, g in fiches.items() if j != i]
            r = juger(P_VERIFICATEUR,      # les autres fiches : pour juger un lien à un personnage, un doublon
                      f"{consigne}\n\n{base}\n\n## Autres fiches\n{js(autres)}\n\n## Fiche à contrôler\n{js(fiches[i])}", "defauts", f"fiche_{i}")
            if r:
                defauts[i] = defauts.get(i, []) + [x.get("defaut", "") for x in r]
                justification.update(x.get("defaut", "") for x in r if x.get("type") == "origine")
                if any(x.get("type") == "inutile" for x in r):
                    inutiles.add(i)
            historique.append(f"fiche {i} (après {tour} correction(s)) : " + (" ; ".join(defauts.get(i, [])) or "rien"))
            print(historique[-1], flush=True)
        # contrôle des oublis : au premier tour et chaque fois qu'une fiche apparaît ou disparaît ; au moins deux passages
        # (2026-12-08). Une valeur corrigée ne peut pas faire apparaître un oubli.
        manques = oublis() if (tour == 0 or ensemble_change) else []
        if not defauts and not manques and passages < 2:
            manques = oublis()                                         # second passage forcé
        if not (defauts or manques) or tour == TOURS:
            break
        tour += 1
        ensemble_change = False
        demandes = [(i, f"## Fiche en défaut\n{js(fiches[i])}\n## Défauts\n" + "\n".join(f"- {x}" for x in pb))
                    for i, pb in defauts.items()]
        demandes += [(None, f"## Élément manquant\n{o.get('element')} (page {o.get('page')}) : {o.get('defaut')}") for o in manques]
        a_verifier = []
        for i, demande in demandes:
            if i:                                                      # la fiche a pu être complétée juste avant
                demande = demande.replace(demande.split("\n## Défauts")[0], f"## Fiche en défaut\n{js(fiches[i])}")
            existantes = [{"id": f["id"], "nom": f["nom"], "rubriques": valeurs(f)} for f in fiches.values()]
            try:
                f = appel(createur, P_CORRECTEUR,
                          f"{consigne}\n\n{base}\n\n## Fiches existantes\n{js(existantes)}{liste_retires()}\n\n{demande}",
                          "fiche", f"correction{tour}", temperature=0.3, reflexion=reflexion_createur, num_ctx=32768 if reflexion_createur else 16384)
                if f is None and i and i not in inutiles and arbitrer(i):
                    inutiles.add(i)                                    # le vérificateur confirme, par question fermée, que la fiche n'avait pas lieu d'être
                if f is None and i and i in inutiles and appartient(fiches[i], fiches):
                    inutiles.discard(i)                                # appartenance à un sujet fiché : le retrait va à l'humain (2026-12-12)
                if f is None and i and i in inutiles:                  # jugée inutile par le vérificateur, retirée par le correcteur
                    retires[i] = fiches[i].get("nom", i)
                    fiches.pop(i, None)
                    defauts.pop(i, None)
                    ensemble_change = True
                    historique.append(f"tour {tour} : fiche {i} retirée (sujet sans fiche)")
                    print(historique[-1], flush=True)
                    continue
                if f is None:      # désaccord entre deux modèles : jamais tranché en silence (2026-12-10)
                    sujet = fiches[i].get("nom", i) if i else demande.split("\n")[1].split(" (page")[0]
                    desaccords[_norme(sujet)] = (f"désaccord sur « {sujet} » : le correcteur veut retirer cette fiche, que le vérificateur n'a pas jugée inutile ou qui appartient à un autre sujet fiché"
                                                 if i else f"désaccord sur « {sujet} » : le contrôle des oublis réclame une fiche, le correcteur refuse de la créer")
                    historique.append(f"tour {tour} : {desaccords[_norme(sujet)]}")
                    print(historique[-1], flush=True)
                    continue
                if not i and (f.get("id") in retires or deja_retire(f.get("nom"))):
                    historique.append(f"tour {tour} : {f.get('nom')} non recréé (sujet déjà retiré)")
                    continue
                ensemble_change = ensemble_change or (f.get("id") not in fiches)
                f["id"] = i or f["id"]
                if not i:      # fiche créée sur un oubli : un désaccord antérieur sur ce sujet est levé (le correcteur a fini par la faire)
                    nf = _norme(str(f.get("nom", "")))
                    for cle in [c for c in desaccords if c and nf and (c in nf or nf in c)]:
                        desaccords.pop(cle)
                        historique.append(f"tour {tour} : désaccord sur « {cle} » levé (fiche {f['id']} créée)")
                fiches[f["id"]] = f
                a_verifier += [f["id"]] if f["id"] not in a_verifier else []
                print(f"tour {tour} : fiche {f['id']} écrite", flush=True)
            except Exception as x:
                non_concluants.append(f"correction {i or 'manque'} : {str(x)[:200]}")

    for i, f in fiches.items():      # non conforme : laissée telle quelle, avec une alerte
        alerte = defauts.get(i, []) + [x for x in non_concluants if x.startswith((f"fiche_{i} :", f"correction {i} :"))]
        if alerte:
            f["alerte"] = alerte
    restants = ([f"fiche {i} [{'justification' if x in justification else 'contenu'}] : {x}" for i, pb in defauts.items() for x in pb]
                + [f"oubli [contenu] : {o.get('element')}" for o in manques if _norme(str(o.get('element'))) not in desaccords]
                + [f"[contenu] {x}" for x in desaccords.values()])
    sortie.write_text(js({"fiches": list(fiches.values()), "oublis": manques, "non_concluants": non_concluants,
                          "a_revoir": restants + non_concluants}), encoding="utf-8")
    L = ["# Fiches visuelles", "", f"Créateur : {createur} ; vérificateur : {verificateur}.",
         f"{len(fiches)} fiches, {tour} tour(s) de correction, {passages} passages d'ensemble.", "", "## ALERTES : ARRÊT, intervention humaine nécessaire avant l'étape suivante" if restants + non_concluants else "## ALERTES"]
    L += [f"- {x}" for x in restants + non_concluants] or ["rien"]
    L += ["", "## Sujets retirés (jugés sans fiche)"] + ([f"- {n}" for n in retires.values()] or ["aucun"])
    L += ["", "## Historique"] + [f"- {x}" for x in historique]
    (d / f"rapport_{nom}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"-> {sortie} ({len(fiches)} fiches) ; ALERTES : {restants + non_concluants or 'aucune'}")
    if restants + non_concluants:
        nj = sum("[justification]" in x for x in restants)
        print(f"{nj} anomalie(s) de justification (source mal citée, contenu juste : correction rapide), "
              f"{len(restants) - nj} de contenu (décision à prendre), {len(non_concluants)} vérification(s) non concluante(s)")
        print(f"ARRÊT : intervention humaine nécessaire (corriger {sortie} s'il le faut, puis python fiches_recit.py valider {d}"
              + (f" --fichier {sortie.name}" if nom != "fiches" else "") + ")")
        sys.exit(2)


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] == "valider":
        valider(Path(args[1]), args[3] if len(args) == 4 and args[2] == "--fichier" else "fiches.json")
    elif args and not args[0].startswith("--") and args[0] != "valider":
        opt = dict(zip(args[1::2], args[2::2]))
        rig = opt.get("--rigueur")
        r = opt.get("--reflexion-createur")              # oui, non, ou un niveau nommé (low, medium, high)
        r = None if r is None else (True if r == "oui" else (False if r == "non" else r))
        rv = opt.get("--reflexion-verificateur")
        rv = None if rv is None else (True if rv == "oui" else (False if rv == "non" else rv))
        fiches_recit(Path(args[0]), opt.get("--createur"), opt.get("--nom", "fiches"), r, rig, opt.get("--verificateur"), rv, opt.get("--texte", "texte.md"))
    else:
        raise SystemExit(__doc__)
