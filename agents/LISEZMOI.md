# Prompts des agents : rôle et état de chacun

Un fichier par rôle, nommé `prompt_<rôle>.md`. Ce tableau est tenu à jour à chaque ajout, renommage ou abandon d'un prompt.
**Statut déduit des références dans le code (qui charge quel prompt), pas d'une exécution.** Dernière mise à jour : 2026-12-07 (relecteur et vérificateur).

## Écrivain, amont du pipeline (`ecrivain.py`)

| Prompt | Rôle | Chargé par | État |
|---|---|---|---|
| `prompt_planificateur.md` | Plan page par page depuis la commande | `ecrivain.py plan` | **actif** (Mistral 3.2) |
| `prompt_ecrivain.md` | Écrit une page à partir du plan et des pages précédentes | `ecrivain.py ecrire` | **actif** (Mistral 3.2) |
| `prompt_reviseur_plan.md` | Revoit le plan d'un bloc de pages en défaut | `ecrivain.py` (reprise) | **actif** (Mistral 3.2) |
| `prompt_controleur_recit.md` | Points obligatoires racontés, défauts du récit | `ecrivain.py ecrire` | **actif** (Qwen4 xhigh) |

## Mise en scène d'un texte écrit par un modèle (essai)

| Prompt | Rôle | Chargé par | État |
|---|---|---|---|
| `prompt_fiches_recit.md` | Fiche visuelle de tout ce qui apparaît dans le texte, avant la mise en scène : portrait fixe par rubriques, sans action ni émotion | `fiches_recit.py` ; banc `bench/essai_fiches.py` | **actif** (gemma4:31b-it-qat, choix de l'auteur le 2026-12-11) |
| `prompt_verificateur_fiches.md` | Cohérence d'une fiche avec le texte entier, un appel par fiche (contradiction, manque, sens, origine, statique, mélange) | `fiches_recit.py` | **actif** (Qwen4 high) |
| `prompt_verificateur_oublis.md` | Éléments du texte sans fiche, un appel d'ensemble | idem | **en essai** (Qwen4 xhigh) |
| `prompt_metteur_en_scene_fiches.md` | Une image par page à partir du texte et des fiches, sans redire la fiche ; forme du prompt recommandée pour Qwen-Image 2.1 (paragraphe d'observateur, places sur toute l'image, regard de chacun, lumière, composition) depuis le 2026-12-10 ; version précédente dans `bench/variantes_metteur_en_scene/V1_une_phrase_par_sujet.md` | `bench/essai_metteur_en_scene.py` | **en essai** (Mistral retenu, Qwen4 vérificateur) |
| `prompt_metteur_en_scene_fiches_v2.md` | Version simplifiée du metteur en scène (2026-12-12) : la fiche donne l'apparence, le metteur donne place, posture, action et regard ; moment le plus pertinent et représentatif du texte, facile à dessiner et à expliquer ; sans « énumère » ni « dis seulement ce qui change » | aucun (proposé, à tester) | **proposé** |
| `prompt_verificateur_mise_en_scene.md` / `_v2.md` | Contrôle d'une page de mise en scène : claire et dessinable ? (v2 : phrase en cause et quoi en faire) | `bench/banc_mise_en_scene.py`, `bench/banc_mise_en_scene_corrections.py` | **en essai** |
| `prompt_correcteur_mise_en_scene.md` / `_v2.md` | Réécriture d'une page de mise en scène selon les défauts du contrôleur (v2 : ne touche que les phrases en cause, n'allonge pas) | `bench/banc_mise_en_scene_corrections.py` | **en essai** |
| `prompt_correcteur_fiche.md` | Corrige une fiche en défaut ou en crée une pour un élément manquant | `fiches_recit.py` | **actif** (gemma4:31b-it-qat, le créateur) |
| `prompt_arbitre_existence_fiche.md` | Question fermée au vérificateur : une fiche que le correcteur veut retirer devait-elle exister selon la consigne ? (oui : désaccord à l'humain ; non : retrait) | `fiches_recit.py` (`arbitrer`) | **actif** (Qwen4, 2026-12-11) |
| `prompt_metteur_en_scene_recit.md` | Sujets récurrents et image de chaque page | `bench/essai_metteur_en_scene.py` | **en essai** (trois modèles comparés) |

## Texte adapté : chaîne actuelle (`texte_auteur.py fidelite` puis `coherence`)

| Prompt | Rôle | Chargé par | État |
|---|---|---|---|
| `prompt_noms_propres.md` | Dit lesquels des mots à majuscule relevés par le code sont des noms propres | étape 1, `noms_propres.identifier` | **actif** (gemma4:31b), depuis le 2026-11-26 |
| `prompt_variantes_noms.md` | Dit, phrase par phrase, si un mot ressemblant à un nom propre est ce nom mal écrit | étape 1, `noms_propres.identifier` | **actif** (gemma4:31b), depuis le 2026-11-26 |
| `prompt_correcteur.md` | Correcteur : page entière, phrase par phrase, orthographe, grammaire, ponctuation, nombres en lettres | `correcteur.proposer` (histoires et livre) | **actif** (gemma4:26b pour les histoires, Mistral 3.2 pour le livre) |
| `prompt_verificateur_correction.md` | Vérificateur : accepte ou refuse chaque phrase corrigée | `correcteur.verifier` | **actif** (Qwen4 low depuis le 2026-12-07, rôle `verificateur_correction`) |
| `prompt_reecrivain.md` | Réécrivain : adapte le texte pour un enfant de 6-7 ans, fidélité d'abord | étape 1, `adapter_fidele` ; banc `comparer_adaptation_brute.py` | **actif** (gemma4:31b) |
| `prompt_relecteur_ia.md` | Relecteur IA : compare l'adapté à l'original par paragraphe, vérifie le respect de la consigne, gravité majeur/mineur | étape 1, `verifier_fidelite` | **actif**, version V13 depuis le 2026-12-07 (Qwen4 en réflexion xhigh) ; versions et mesures : `bench/variantes_relecteur/`, `bench/rapport_relecteur_qwen4.md` |
| `prompt_coherence_texte.md` | Cohérence globale de l'histoire, texte adapté lu seul | étape 2 `coherence` ; aussi `coherence_livre` | **actif**, après validation humaine |

## Texte adapté : anciennes commandes, encore branchées mais remplacées dans la chaîne actuelle

| Prompt | Rôle | Chargé par | Remplacé par |
|---|---|---|---|
| `prompt_adaptateur.md` | Adaptation page par page avec seuils de lisibilité (chiffres imposés) | commandes `adapter` et `tout` | `prompt_reecrivain.md` |
| `prompt_extracteur_faits.md` | Liste les faits d'une page | `adapter`, `reprendre` | `prompt_relecteur_ia.md` (comparaison par paragraphe) |
| `prompt_controleur_faits.md` | Vérifie les faits manquants et les ajouts (beaucoup de faux positifs) | `adapter`, `reprendre` | `prompt_relecteur_ia.md` |
| `prompt_reprise.md` | Seconde passe sur la version retravaillée par l'auteur (boucle humaine, une version par tour) | commande `reprendre` | secondaire : la chaîne `fidelite` ne l'utilise pas |

## Livre illustré (`livre.py`)

| Prompt | Rôle | Chargé par | État |
|---|---|---|---|
| `prompt_scenariste_livre.md` | Écrit le texte de lecture et découpe en scènes à partir de l'histoire de l'auteur | `livre.py` | actif |
| `prompt_verificateur.md` | Vérifie le chapitre par rapport à la bible de l'auteur | `livre.py`, `orchestrateur.py`, banc | actif |

## Ancien pipeline (`orchestrateur.py`, noté « cassé : lit des fichiers de bible supprimés »)

| Prompt | Rôle | Chargé par | État |
|---|---|---|---|
| `prompt_scenariste.md` | Écrit un chapitre de 3 scènes à partir d'un souvenir brut | `orchestrateur.py`, `bench/bench.py` | **probablement obsolète** |
| `prompt_concepteur_visuel.md` | Fiches visuelles (catalogue de référence) | `fiches.py`, appelé par l'ancien orchestrateur | **probablement obsolète** : `fiches.py` reste importé pour d'autres fonctions |

## Contrôles d'images (`cadre.py`, `controles.py`, `traits.py`)

| Prompt | Rôle | Chargé par | État |
|---|---|---|---|
| `prompt_controleur_cadre.md` | Compte les personnes, repère le texte dans l'image | `cadre.py` | actif |
| `prompt_controleur_anatomie.md` | Défauts d'anatomie des personnages | `cadre.py` | actif |
| `prompt_controleur_traits.md` | Traits propres d'un personnage (questions fermées) | `traits.py` | actif |
| `prompt_controleur_scene.md` | Scène conforme à la description et aux fiches | `controles.py` | actif |
| `prompt_controleur_coherence.md` | Cohérence graphique avec des images de référence validées | `controles.py` | actif |
| `prompt_controleur_taille.md` | Taille relative de deux personnages | `controles.py` | actif |
| `prompt_controleur_mains.md` | Nombre de doigts d'une main recadrée | `controles.py` | actif |
| `prompt_localisateur_mains.md` | Repère les mains dans l'image (rectangles) | `controles.py` | actif |
| `prompt_controleur_style.md` | Style (gouache et lavis) respecté | `cadre.py`, banc LoRA | actif |
| `prompt_controleur_vetements.md` | Compare les vêtements à des images de référence | banc `rejouer_vetements.py` seulement | **expérimental, non branché au cadre** |

## Photos et LoRA

| Prompt | Rôle | Chargé par | État |
|---|---|---|---|
| `prompt_descripteur_photo.md` | Décrit une photo réelle pour vérifier la fidélité du dessin | `photos.py` | actif |
| `prompt_controleur_photo.md` | Dessin fidèle à la photo d'origine (fidélité, style) | `cadre.py` | actif |
| `prompt_controleur_coherence_photo.md` | Cohérence d'un personnage d'une image de l'histoire à l'autre (dessins tirés de photos) | `cadre.py` | actif |
| `prompt_legendeur_lora.md` | Légende des images d'entraînement d'un LoRA | `lora.py` | actif |
| `prompt_metteur_en_scene_citation_choix.md`, `prompt_metteur_en_scene_fiches_citation.md` | choix du moment et citation, puis description | `mise_en_scene.py` | actif |
| `prompt_verificateur_mise_en_scene_citation.md`, `prompt_correcteur_mise_en_scene_citation.md` | contrôle de la citation et correction avec mise en accord | `mise_en_scene.py` | actif |
| `prompt_verificateur_dessin.md` | Qwen4 en vision juge le dessin contre la demande | `bench/banc_verificateur_dessin.py` | essai, à calibrer |
