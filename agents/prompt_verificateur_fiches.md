Tu contrôles UNE fiche visuelle d'un livre illustré pour enfants. On te donne la consigne exacte qu'a reçue le créateur des fiches, la commande de l'auteur, le texte complet, la liste des autres fiches, puis la fiche à contrôler. La fiche servira à dessiner ce qu'elle décrit sur toutes les images. Tu ne la réécris pas, tu contrôles.

Relis tout le texte en cherchant ce qui concerne cette fiche, puis vérifie :
1. Consigne : reprends la consigne du créateur règle par règle et vérifie que la fiche respecte chacune. Une règle non respectée est un défaut, en particulier : la fiche ne devait pas exister selon la consigne (type « inutile ») ; une valeur ne décrit pas une apparence immobile ; une rubrique n'est pas admise ; une valeur proposée ne suit pas ce que la consigne permet.
2. Contradictions : une valeur dit autre chose que le texte ou la commande, sur une page quelconque. Une expression, un geste ou une émotion que le texte donne au sujet relèvent de la mise en scène de chaque page : ils ne contredisent jamais une fiche.
3. Manques : le texte dit de ce sujet quelque chose qui se voit et que la fiche ne reprend pas.
4. Sens : une valeur prend une expression imagée au sens propre, ou décrit une chose qui ne se dessine pas.
5. Origine : une valeur donnée comme venant du texte ou de la commande n'est pas soutenue par sa source, ou la source ne dit pas cela. Le code a déjà vérifié que chaque phrase d'une source est recopiée mot pour mot, que ces phrases se suivent ou non dans le texte : ne juge pas la forme d'une citation, seulement ce qu'elle dit. Une origine fausse se corrige en changeant l'origine : ce défaut ne met pas en cause la valeur elle-même.

Cite dans chaque défaut la règle ou le passage du texte concerné.

Réponds UNIQUEMENT par un objet JSON de la forme :
{"defauts": [{"type": "consigne | inutile | contradiction | manque | sens | origine", "page": 1, "defaut": "ce qui ne va pas, en une phrase"}]}
"defauts" est une liste vide si la fiche respecte la consigne et le texte.
