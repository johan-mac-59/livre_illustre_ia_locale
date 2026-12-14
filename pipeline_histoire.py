"""Pipeline complet d'une histoire pour enfants, de la rédaction aux dessins (2026-12-13).

    python pipeline_histoire.py <dossier> [--plan-valide] [--depuis ETAPE] [--jusqu-a ETAPE] [--detacher]

<dossier> contient commande.json (âge, pages, mots par page, personnages, points, genre, ton). Étapes, dans l'ordre :
  plan           ecrivain.py plan         commande.json -> plan.json ; ARRÊT pour validation du plan (décision du 2026-12-07),
                                          sauf si --plan-valide (l'auteur a relu ou corrigé plan.json et veut la suite)
  ecriture       ecrivain.py ecrire       plan.json -> texte.md (Mistral Small 3.2, contrôle du récit par Qwen4)
  correction     texte_auteur.py corriger texte.md -> texte_corrige.md, corrections.md (correcteur + vérificateur, rien de réécrit)
  fiches         fiches_recit.py          texte_corrige.md -> fiches.json (gemma4:31b crée, Qwen4 vérifie, mode livre enfant « légère »)
  mise_en_scene  mise_en_scene.py         un moment cité mot pour mot par page, description, contrôle, corrections (variante « citation »)
  dessins        dessin_pages.py          trois graines par page (11, 21, 31) -> images/ et relecture.html

Le pipeline vit dans ce script (2026-12-10 : Claude ne dirige pas le pipeline) : chaque étape est un programme du projet lancé
dans un processus à part, sans durée maximale (chaque appel de modèle a son plafond de génération). Une étape déjà faite est sautée
(reprise), `--depuis` en force une. Une étape qui s'arrête sur alerte (code 2) ou qui attend un humain (code 3) arrête le pipeline :
l'humain intervient (`fiches_recit.py valider`, `mise_en_scene.py valider`, relecture du plan), puis relance la même commande.
Énergie GPU et CPU mesurée (mesure_energie.py), journal pipeline.log, état pipeline.json, rapport rapport_pipeline.md.
Relecture finale par l'humain : relecture.html (texte, moment cité, description, dessins). Aucun contrôle automatique des dessins.
"""
import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent
# le Python du projet (.venv : reportlab et les autres dépendances), pas celui qui lance l'orchestrateur ; découvert par l'essai du 2026-12-13
PY = str(RACINE / ".venv" / "Scripts" / "python.exe") if (RACINE / ".venv" / "Scripts" / "python.exe").exists() else sys.executable
ETAPES = ["plan", "ecriture", "correction", "fiches", "mise_en_scene", "dessins"]


def commande(etape, d):
    return {
        "plan": [PY, "ecrivain.py", "plan", str(d)],
        "ecriture": [PY, "ecrivain.py", "ecrire", str(d)],
        "correction": [PY, "texte_auteur.py", "corriger", str(d)],
        "fiches": [PY, "fiches_recit.py", str(d), "--rigueur", "legere", "--texte", "texte_corrige.md"],
        "mise_en_scene": [PY, "mise_en_scene.py", str(d), "--texte", "texte_corrige.md"],
        "dessins": [PY, "dessin_pages.py", str(d), "--graines", "11,21,31", "--texte", "texte_corrige.md"],
    }[etape]


def fait(etape, d):
    """Une étape est faite si sa sortie existe et, pour fiches et mise en scène, si ses alertes sont levées."""
    sys.path.insert(0, str(RACINE))
    try:
        if etape == "plan":
            return (d / "plan.json").exists()
        if etape == "ecriture":
            return (d / "texte.md").exists()
        if etape == "correction":
            return (d / "texte_corrige.md").exists()
        if etape == "fiches":
            import fiches_recit
            fiches_recit.charger(d)
            return True
        if etape == "mise_en_scene":
            import mise_en_scene
            mise_en_scene.charger(d)
            return True
        if etape == "dessins":
            import mise_en_scene
            n = len(mise_en_scene.charger(d)) * 3
            return len(list((d / "images").glob("page*_g*.png"))) >= n and (d / "relecture.html").exists()
    except (SystemExit, FileNotFoundError, KeyError, json.JSONDecodeError):
        return False
    return False


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("dossier")
    a.add_argument("--plan-valide", action="store_true", help="le plan a été relu : ne pas s'arrêter après l'étape plan")
    a.add_argument("--depuis", choices=ETAPES, help="refaire à partir de cette étape")
    a.add_argument("--jusqu-a", choices=ETAPES, dest="jusqu_a", help="s'arrêter après cette étape")
    a.add_argument("--detacher", action="store_true")
    x = a.parse_args()
    if x.detacher:
        args = [v for v in sys.argv if v != "--detacher"]
        p = subprocess.Popen([PY] + args, cwd=RACINE, creationflags=0x00000008 | 0x00000200, close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"pipeline lancé, détaché (processus {p.pid})")
        return
    d = Path(x.dossier).resolve()
    if not (d / "commande.json").exists():
        raise SystemExit(f"{d} : commande.json absent")
    journal = d / "pipeline.log"
    etat_f = d / "pipeline.json"
    etat = json.loads(etat_f.read_text(encoding="utf-8")) if etat_f.exists() else {}
    energie = RACINE / "sorties" / "energie" / f"pipeline_{d.name}.csv"
    energie.parent.mkdir(parents=True, exist_ok=True)

    def noter(t):
        with open(journal, "a", encoding="utf-8") as j:
            j.write(f"[{datetime.now():%H:%M:%S}] {t}\n")

    noter(f"=== pipeline {d.name} : début ; plan validé {x.plan_valide} ; depuis {x.depuis} ; jusqu'à {x.jusqu_a}")
    mesure = subprocess.Popen([PY, "mesure_energie.py", "echantillonner", str(energie)], cwd=RACINE,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    arret = None
    try:
        forcer = False
        for etape in ETAPES:
            if x.depuis == etape:
                forcer = True
            if not forcer and fait(etape, d):
                noter(f"=== {etape} : déjà faite, sautée")
            else:
                debut = datetime.now()
                noter(f"=== {etape} début {debut:%H:%M:%S}")
                with open(d / f"sortie_{etape}.log", "a", encoding="utf-8") as sortie:
                    code = subprocess.call(commande(etape, d), cwd=RACINE, stdout=sortie, stderr=subprocess.STDOUT,
                                           env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
                fin = datetime.now()
                etat[etape] = {"debut": f"{debut:%H:%M:%S}", "fin": f"{fin:%H:%M:%S}", "code": code, "duree_s": round((fin - debut).total_seconds())}
                etat_f.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")
                noter(f"=== {etape} fin {fin:%H:%M:%S} code {code} ({etat[etape]['duree_s']} s)")
                if code == 2:
                    arret = (etape, "alerte restante : un humain doit intervenir avant l'étape suivante (voir sortie_%s.log et la commande valider)" % etape)
                    break
                if code != 0:
                    arret = (etape, f"l'étape a échoué (code {code}), voir sortie_{etape}.log")
                    break
            if etape == "plan" and not x.plan_valide and not (x.depuis and ETAPES.index(x.depuis) > 0):
                arret = ("plan", f"plan à valider : relire ou corriger {d / 'plan.md'} et plan.json, puis relancer avec --plan-valide")
                break
            if x.jusqu_a == etape:
                arret = (etape, "arrêt demandé (--jusqu-a)")
                break
    finally:
        mesure.terminate()
    # rapport
    L = [f"# Pipeline de l'histoire {d.name}", "", "| Étape | Début | Fin | Code | Durée |", "|---|---|---|---|---|"]
    for e in ETAPES:
        if e in etat:
            s = etat[e]
            L.append(f"| {e} | {s['debut']} | {s['fin']} | {s['code']} | {s['duree_s']} s |")
    try:
        import mesure_energie
        t0 = min((s["debut"] for s in etat.values()), default=None)
        t1 = max((s["fin"] for s in etat.values()), default=None)
        if t0 and t1:
            _, g, c = mesure_energie.calculer(energie, t0, t1)
            L += ["", f"Énergie du dernier passage : GPU {g:.1f} Wh (mesuré), CPU {c:.1f} Wh (estimé), total {g + c:.1f} Wh."]
    except Exception:
        pass
    L.append("")
    if arret:
        L.append(f"**Arrêt à l'étape {arret[0]}** : {arret[1]}")
    else:
        L.append("**Pipeline terminé.** Relecture : relecture.html (texte, moment cité, description, trois dessins par page).")
    (d / "rapport_pipeline.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    noter("=== " + (f"ARRÊT à {arret[0]} : {arret[1]}" if arret else "FIN : pipeline terminé"))
    sys.exit(0 if not arret or arret[1] == "arrêt demandé (--jusqu-a)" else (3 if arret[0] == "plan" else 2))


if __name__ == "__main__":
    main()
