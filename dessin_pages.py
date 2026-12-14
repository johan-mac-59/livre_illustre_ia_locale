"""Dessin des pages d'une histoire à partir de sa mise en scène, plusieurs graines par page (2026-12-13).

    python dessin_pages.py <dossier> [--graines 11,21,31] [--texte texte_corrige.md] [--fiches fiches.json]

Pipeline de prompt MAINTENU (décision du 2026-12-13) : le style, puis la fiche de chaque sujet visible de la page (donnée telle
quelle), puis la scène du metteur en scène, en français ; Qwen-Image 2.1 en texte seul (workflow `qwen21_txt2img`, 25 pas), 1216 x 896.
Démarre ComfyUI avec --disable-dynamic-vram s'il ne tourne pas, l'arrête à la fin. Un dessin déjà écrit n'est pas refait ; un dessin en
échec est noté et la suite continue. `mise_en_scene.charger` refuse des pages avec alertes non validées par un humain.
Sorties : <dossier>/images/page<N>_g<graine>.png (+ .json : prompt, graine, durée), rapport_dessins.md et relecture.html : la page de
relecture de l'auteur (texte de la page, citation, description et trois graines côte à côte ; les dessins sont des essais SANS contrôle
automatique : l'humain choisit la graine, comme pour les planches).
"""
import argparse
import html
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import fiches_recit
import generateur_image
import mise_en_scene

RACINE = Path(__file__).resolve().parent
COMFY = Path(json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))["comfyui_dossier"]).expanduser()
STYLE = "Illustration de livre pour enfants, gouache et lavis avec un contour d'encre fin."
LARGEUR, HAUTEUR = 1216, 896


def prompt_page(fiches, page, style=None):
    par_id = {f["id"]: f for f in fiches}
    sujets = [fiches_recit.description(par_id[i]) for i in page.get("sujets", []) if i in par_id]
    corps = [style or STYLE]
    if sujets:
        corps.append("Sujets de l'image :\n" + "\n".join(f"- {s}" for s in sujets))
    corps.append("Scène : " + page["description_fr"].strip())
    return "\n\n".join(corps)


def comfy_pret():
    try:
        urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=3)
        return True
    except Exception:
        return False


def dessiner(d, graines=(11, 21, 31), fichier_texte="texte.md", fichier_fiches="fiches.json"):
    d = Path(d)
    pages = mise_en_scene.charger(d)
    fiches = fiches_recit.charger(d, fichier_fiches)
    textes = mise_en_scene.pages_du_texte((d / fichier_texte).read_text(encoding="utf-8"))
    images = d / "images"
    images.mkdir(exist_ok=True)
    comfy = None
    if not comfy_pret():
        log = open(COMFY / "comfy_out_dessin_pages.log", "w")
        comfy = subprocess.Popen([str(COMFY / ".venv" / "Scripts" / "python.exe"), "main.py", "--listen", "127.0.0.1", "--port", "8188",
                                  "--disable-dynamic-vram"], cwd=COMFY, stdout=log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while not comfy_pret() and time.time() - t0 < 300:
            time.sleep(3)
        print(f"ComfyUI {'prêt' if comfy_pret() else 'NON PRÊT après 5 min'} ({round(time.time() - t0)} s)", flush=True)
    faits = echecs = 0
    total = len(pages) * len(graines)
    try:
        for pg in pages:
            prompt = prompt_page(fiches, pg)
            for g in graines:
                chemin = images / f"page{pg['numero']}_g{g}.png"
                if chemin.exists():
                    faits += 1
                    continue
                t0 = time.time()
                try:
                    generateur_image.generer("qwen21_txt2img", prompt, seed=g, largeur=LARGEUR, hauteur=HAUTEUR, sortie=chemin, garder_modele=True)
                    chemin.with_suffix(".json").write_text(json.dumps({"prompt": prompt, "graine": g, "duree_s": round(time.time() - t0)},
                                                                      ensure_ascii=False, indent=1), encoding="utf-8")
                    faits += 1
                    print(f"page {pg['numero']} graine {g} faite ({round(time.time() - t0)} s) [{faits}/{total}]", flush=True)
                except Exception as e:
                    echecs += 1
                    print(f"page {pg['numero']} graine {g} ÉCHEC : {str(e)[:200]}", flush=True)
    finally:
        try:
            generateur_image.decharger_comfy()
        except Exception:
            pass
        if comfy:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(comfy.pid)], capture_output=True)
    e = lambda v: html.escape(str(v))
    H = ["<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'><title>Relecture</title>",
         "<style>body{font:15px/1.5 sans-serif;max-width:1500px;margin:14px auto;padding:0 10px}h2{margin-top:34px;border-bottom:2px solid #ccc}"
         ".l{display:grid;grid-template-columns:repeat(%d,1fr);gap:10px}.l img{width:100%%}.t{color:#555}.c{color:#075;font-style:italic}"
         ".d{color:#777;font-size:13px}@media(max-width:900px){.l{grid-template-columns:1fr}}</style>" % len(graines),
         "<h1>Relecture de l'histoire</h1><p class='d'>Texte, moment cité, description de la mise en scène et dessins (une colonne par graine). "
         "Aucun contrôle automatique des dessins : tu choisis.</p>"]
    for pg in pages:
        n = pg["numero"]
        H.append(f"<h2>Page {n}</h2><p>{e(textes.get(n, ''))}</p><p class='c'>Moment : {e(pg['moment'])}. Citation : « {e(pg['citation'])} »</p>"
                 f"<p class='t'>{e(pg['description_fr'])}</p><div class='l'>")
        for g in graines:
            if (images / f"page{n}_g{g}.png").exists():
                H.append(f"<div><img loading='lazy' src='images/page{n}_g{g}.png' alt='graine {g}'><div class='d'>graine {g}</div></div>")
            else:
                H.append(f"<div class='d'>graine {g} : absente</div>")
        H.append("</div>")
    (d / "relecture.html").write_text("".join(H), encoding="utf-8")
    rap = [f"# Dessins", "", f"{faits}/{total} dessins, {echecs} échec(s). Graines {list(graines)}. Page de relecture : relecture.html"]
    (d / "rapport_dessins.md").write_text("\n".join(rap) + "\n", encoding="utf-8")
    print(f"{faits}/{total} dessins, {echecs} échec(s) ; page : relecture.html", flush=True)
    if echecs:
        sys.exit(1)


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0].startswith("--"):
        raise SystemExit(__doc__)
    opt = dict(zip(args[1::2], args[2::2]))
    dessiner(Path(args[0]), tuple(int(g) for g in opt.get("--graines", "11,21,31").split(",")), opt.get("--texte", "texte.md"), opt.get("--fiches", "fiches.json"))
