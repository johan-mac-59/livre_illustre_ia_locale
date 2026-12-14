# Livre illustré IA locale

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.13">
  <img src="https://img.shields.io/badge/Ollama-000000?style=for-the-badge&logo=ollama&logoColor=white" alt="Ollama">
  <img src="https://img.shields.io/badge/ComfyUI-1F2937?style=for-the-badge" alt="ComfyUI">
  <img src="https://img.shields.io/badge/ReportLab-PDF-E34F26?style=for-the-badge" alt="ReportLab">
  <img src="https://img.shields.io/badge/Pillow-3776AB?style=for-the-badge" alt="Pillow">
  <img src="https://img.shields.io/badge/uv-DE5FE9?style=for-the-badge&logo=uv&logoColor=white" alt="uv">
</p>

**Générateur de livres illustrés pour enfants, tournant entièrement en local sur une carte graphique grand public (12 Go de VRAM).** Texte écrit ou adapté par des modèles de langage locaux, dessins par des modèles d'image locaux, contrôles automatiques de chaque image, mise en page d'un livre imprimable. Le projet part de souvenirs de famille réels : c'est la raison du « local », car ni les photos, ni les textes, ni les visages appris ne quittent la machine.

**Nouveau : [un pipeline qui va d'une commande de quelques lignes aux dessins](#-de-la-commande-aux-dessins)** · 📊 **[Bilan énergie : local contre cloud](bilan_energie/)**

---

## 📌 Présentation

### 🎯 Le défi
Faire un livre pour chaque enfant d'une famille, avec leurs vraies histoires et leurs vrais visages dessinés, sans envoyer une seule photo à un service en ligne, en automatisant le plus d'étapes possible.

### 🛠️ La solution
Une chaîne de modèles locaux où chaque rôle a sa consigne (scénariste, correcteur, réécrivain, relecteur, concepteur visuel, contrôleurs d'images). Un **cadre de contrôle auto-régulé** peut vérifier les dessins : génération, contrôles automatiques (détails du personnage, mains, texte, taille relative), nouvelle graine si un contrôle échoue, rapport honnête des défauts persistants. Pour ces deux premiers livres, l'humain est resté aux commandes : relecture et validation des textes, choix des illustrations. L'objectif à terme est un livre produit de bout en bout et validé seulement à la fin.

### 💡 Ce qui la distingue
- **Local d'abord** : aucun texte ni aucune image personnelle ne passe par le cloud.
- **Robuste sans surveillance** : essais bornés, un contrôle interrompu est « non concluant », jamais « validé ».
- **Mesuré** : l'énergie, le coût et le CO2 du travail sont comparés au même travail dans le cloud.

---

## 🧩 De la commande aux dessins

On décrit l'histoire voulue dans un fichier (âge, nombre de pages, personnages, points obligatoires, genre, ton), puis une commande enchaîne les étapes. Chaque création est suivie d'une vérification, par le code pour ce qui se compte et par un autre modèle pour ce qui se juge.

| Étape | Créateur | Vérification |
|---|---|---|
| Plan page par page | Mistral Small 3.2 | **arrêt : un humain valide le plan** |
| Écriture | Mistral Small 3.2 | code (longueur, lisibilité) et Qwen4 (récit) |
| Correction | gemma4:26b | Qwen4 juge chaque correction, le code vérifie que rien n'est réécrit |
| Fiches des personnages, objets et décors | gemma4:31b | code et Qwen4 |
| Mise en scène (un moment cité mot pour mot par page) | gemma4:31b | code (la citation) et Qwen4 |
| Dessins, trois graines par page | Qwen-Image 2.1 | aucune pour l'instant : un humain choisit |

Une alerte qui subsiste après les corrections automatiques arrête le pipeline : un humain intervient avant l'étape suivante.

```
python pipeline_histoire.py exemples/renard
python pipeline_histoire.py exemples/renard --plan-valide
```

### Exemple : une histoire inventée de 3 pages

Commande, plan et texte sont dans [exemples/renard/](exemples/renard/). Ci-dessous, une page par ligne et une graine par colonne, sans retouche ni tri. Tout n'est pas juste : en bas au milieu, il y a deux renards.

**La commande de départ** ([commande.json](exemples/renard/commande.json))

| | |
|---|---|
| Âge du lecteur | 6 ans |
| Longueur | 3 pages d'environ 50 mots |
| Personnages | une petite fille de six ans, aux cheveux roux et aux grandes lunettes rondes ; un renard roux, son ami |
| Points obligatoires | La petite fille trouve une lanterne au bord d'un étang ; Un renard l'aide à allumer la lanterne ; Des lucioles viennent danser autour d'eux |
| Genre | conte poétique pour un enfant de 6 ans |
| Ton | doux |

#### La Petite Fille et la Lanterne Magique

Le texte tel que sorti de la chaîne, avec un dessin par page choisi parmi les trois ([version PDF](exemples/renard/histoire.pdf)).

**Page 1**

<img src="exemples/renard/page1.jpg" width="600" alt="Page 1">

Une petite fille se promène près d'un étang. Elle a les cheveux roux et de grandes lunettes rondes. Le soleil se couche. Les étoiles apparaissent. Soudain, elle voit un éclat dans l'herbe. Elle s'approche. C'est une lanterne en laiton. « Oh ! » dit-elle. « Une belle lanterne ! » Elle la ramasse. La lanterne est froide. Elle est lisse. La petite fille la regarde. Elle se demande comment elle est arrivée là.

**Page 2**

<img src="exemples/renard/page2.jpg" width="600" alt="Page 2">

La petite fille entend un bruit. Elle se retourne. Un renard roux est là. « Bonjour ! » dit le renard. « Tu veux allumer ta lanterne ? » La petite fille hoche la tête. Le renard frotte une allumette. La flamme s'allume. Il approche la flamme de la lanterne. La mèche prend feu. « Regarde ! » dit le renard. La flamme danse doucement. La petite fille sourit. « C'est beau ! » dit-elle.

**Page 3**

<img src="exemples/renard/page3.jpg" width="600" alt="Page 3">

La petite fille et le renard regardent la lanterne. Des points lumineux apparaissent. « Des lucioles ! » s'exclame la petite fille. Les lucioles dansent autour d'eux. Elles font comme de petites étoiles. « C'est magique ! » dit le renard. La petite fille rit. Elle est très contente. Le renard aussi. Ils sont heureux ensemble.

#### Tous les dessins

![Les neuf dessins de l'essai](exemples/renard/dessins.jpg)

**Limites** : un essai de 3 pages (environ 40 minutes de calcul), pas encore un livre entier produit par cette chaîne ; les dessins ne sont pas contrôlés automatiquement. Le principal défi est de garder les personnages et les objets stables d'un plan à l'autre : la fiche seule n'y suffit pas toujours (la lanterne change de forme d'un dessin à l'autre).

---

## 🚀 Contenu du dépôt

| Dossier ou fichier | Contenu |
|---|---|
| **[bilan_energie/](bilan_energie/)** | Comparatif mesuré de l'énergie, du coût et du CO2 du travail local contre le cloud : rapport (PDF et Markdown), carrousel, données agrégées, méthode pour le refaire |
| `pipeline_histoire.py` | Enchaîne les étapes, mesure l'énergie, s'arrête sur alerte |
| `ecrivain.py`, `texte_auteur.py`, `correcteur.py` | Plan, écriture et correction du texte |
| `fiches_recit.py`, `mise_en_scene.py`, `dessin_pages.py` | Fiches visuelles, mise en scène, dessins |
| **[exemples/](exemples/)** | Une commande d'histoire inventée et ce qu'elle a produit |
| **[agents/](agents/)** | Les consignes de chaque modèle, avec un fichier qui dit le rôle et l'état de chacune |
| **[workflows/](workflows/)** | Les workflows ComfyUI (format API) des dessinateurs utilisés |
| `llm.py` | Appels aux modèles de texte et de vision locaux (Ollama), avec journal d'appels |
| `cadre.py`, `controles.py` | Cadre de contrôle des images auto-régulé et contrôles |
| `generateur_image.py` | Pilotage de ComfyUI par son API |
| `lisibilite.py` | Lisibilité d'un texte selon l'âge de l'enfant |
| `montage.py` | Montage d'un PDF de livre illustré |

---

## 📊 Résultat du bilan énergie

Le même travail (4 modèles de visages entraînés, 1 656 images, 7 112 appels de modèles de texte, deux livres de six histoires chacun) fait en local puis chiffré dans le cloud :

| | Local | Cloud |
|---|---|---|
| Coût TTC | **42 €** (4,61 € d'électricité + 37 € d'amortissement de la machine ; 14 € d'amortissement avec des durées de vie plus ambitieuses) | **98 €** en API, **64 à 112 €** en GPU loué |
| Énergie | 23,0 kWh | 11,1 à 21,2 kWh |
| CO2 | 1,20 kg (réseau français) | 4,3 à 8,1 kg (réseau américain supposé) |

Ces chiffres reposent sur des hypothèses explicites, détaillées avec leurs sources et leurs limites dans [le rapport](bilan_energie/).

---

## 🔒 Ce qui n'est pas publié

Les photos, les textes des histoires, les planches de personnages, les visages appris (LoRA) et les livres produits restent privés. Les modules qui contiennent encore des éléments propres aux personnages réels (entraînement de LoRA, planches, photos en dessins) seront généralisés puis ajoutés. Les consignes de `agents/` peuvent donc citer des modules absents de ce dépôt.

---

## 🖥️ Matériel et modèles

Testé sur une RTX 5070 (12 Go de VRAM), un Core Ultra 7 265K et 64 Go de RAM. Les modèles ne sont pas fournis : leurs licences sont celles de leurs auteurs, et certaines interdisent l'usage commercial.

Les réglages (modèle de chaque rôle, dossier de ComfyUI) sont dans `config.json`. Qwen-Image 2.1 est sous licence de recherche : usage commercial exclu sans licence à part.

**Prérequis** : Python 3.13, [Ollama](https://ollama.com), [ComfyUI](https://github.com/comfyanonymous/ComfyUI), `pip install -r requirements.txt`.

---

## 📄 Licences

- Code, consignes (`agents/`) et workflows : [MIT](LICENSE).
- Rapport et données de `bilan_energie/` : [CC BY 4.0](bilan_energie/LICENSE.md).
