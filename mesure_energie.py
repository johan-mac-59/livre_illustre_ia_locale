"""Échantillonneur de puissance pour mesurer le coût énergétique local (2026-11-24).

    python mesure_energie.py echantillonner sorties/energie/<nom>.csv [--pas 2]   (tourne jusqu'à Ctrl+C ou arrêt du processus)
    python mesure_energie.py bilan sorties/energie/<nom>.csv [--debut "HH:MM:SS"] [--fin "HH:MM:SS"]

Colonnes : heure, puissance GPU en W (nvidia-smi, mesure réelle), utilisation GPU %, utilisation CPU % (PC entier).
Le CPU n'a PAS de compteur de puissance sous Windows ici (pas d'Energy Meter) : la puissance CPU n'est donc qu'une
ESTIMATION (veille + utilisation x (plafond - veille), réglages ci-dessous), à remplacer par une vraie mesure (HWiNFO
ou wattmètre de prise, qui donnerait aussi le PC entier). Le bilan donne les Wh GPU (mesurés) et les Wh CPU (estimés).
"""
import argparse
import csv
import subprocess
import time
from datetime import datetime
from pathlib import Path

CPU_VEILLE_W = 15      # estimation, Core Ultra 7 265K au repos (à mesurer)
CPU_PLEIN_W = 125      # estimation, charge soutenue (à mesurer)


_PREC = [None]


def cpu_pct():
    """Utilisation du CPU (%) depuis le dernier appel, par GetSystemTimes (Windows, sans paquet à installer)."""
    import ctypes
    from ctypes import wintypes
    v = [wintypes.FILETIME() for _ in range(3)]
    ctypes.windll.kernel32.GetSystemTimes(*[ctypes.byref(x) for x in v])
    inact, noyau, user = [(x.dwHighDateTime << 32) | x.dwLowDateTime for x in v]
    total, actif = noyau + user, noyau + user - inact          # le temps noyau compte déjà l'inactivité
    prec, _PREC[0] = _PREC[0], (total, actif)
    if prec is None or total == prec[0]:
        return 0.0
    return round(100 * (actif - prec[1]) / (total - prec[0]), 1)


def echantillonner(sortie, pas):
    Path(sortie).parent.mkdir(parents=True, exist_ok=True)
    cpu_pct()
    with open(sortie, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if f.tell() == 0:
            w.writerow(["heure", "gpu_w", "gpu_pct", "cpu_pct"])
        while True:
            try:
                o = subprocess.run(["nvidia-smi", "--query-gpu=power.draw,utilization.gpu", "--format=csv,noheader,nounits"],
                                   capture_output=True, text=True, timeout=10).stdout.strip().split(",")
                gw, gp = float(o[0]), float(o[1])
            except Exception:
                gw = gp = ""
            w.writerow([datetime.now().strftime("%H:%M:%S"), gw, gp, cpu_pct()])
            f.flush()
            time.sleep(pas)


def calculer(fichier, debut=None, fin=None):
    """(durée s, Wh GPU mesurés, Wh CPU estimés) entre deux heures « HH:MM:SS » du fichier d'échantillons."""
    lignes = list(csv.DictReader(open(fichier, encoding="utf-8")))
    if debut:
        lignes = [l for l in lignes if l["heure"] >= debut]
    if fin:
        lignes = [l for l in lignes if l["heure"] <= fin]
    def t(l):
        h, m, s = map(int, l["heure"].split(":"))
        return h * 3600 + m * 60 + s
    gpu = cpu = 0.0
    duree = 0
    for a, b in zip(lignes, lignes[1:]):
        dt = t(b) - t(a)
        if dt <= 0 or dt > 60 or a["gpu_w"] == "":
            continue
        duree += dt
        gpu += float(a["gpu_w"]) * dt
        cpu += (CPU_VEILLE_W + float(a["cpu_pct"]) / 100 * (CPU_PLEIN_W - CPU_VEILLE_W)) * dt
    return duree, gpu / 3600, cpu / 3600


def bilan(fichier, debut=None, fin=None):
    duree, g, c = calculer(fichier, debut, fin)
    print(f"durée {duree/60:.1f} min ; GPU {g:.1f} Wh (mesuré, moyenne {g*3600/max(duree,1):.0f} W) ; "
          f"CPU {c:.1f} Wh (ESTIMÉ, moyenne {c*3600/max(duree,1):.0f} W) ; total {g+c:.1f} Wh")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("action", choices=("echantillonner", "bilan"))
    a.add_argument("fichier")
    a.add_argument("--pas", type=float, default=2)
    a.add_argument("--debut")
    a.add_argument("--fin")
    x = a.parse_args()
    echantillonner(x.fichier, x.pas) if x.action == "echantillonner" else bilan(x.fichier, x.debut, x.fin)
