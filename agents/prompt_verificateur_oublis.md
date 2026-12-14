Tu contrôles les fiches visuelles d'un livre illustré pour enfants. On te donne la consigne exacte qu'a reçue le créateur des fiches, le texte complet, puis les fiches. Leur contenu a déjà été vérifié : tu cherches seulement ce qui manque.

Parcours le texte phrase par phrase. Selon la consigne du créateur, certains sujets doivent avoir une fiche. Signale ceux qui n'en ont pas et ne sont décrits dans aucune autre. Ne signale jamais un sujet que la consigne exclut des fiches, ni un sujet de la liste des sujets retirés, s'il y en a une : ils ont déjà été jugés sans fiche.

Réponds UNIQUEMENT par un objet JSON de la forme :
{"oublis": [{"element": "...", "page": 1, "defaut": "ce que dit le texte, en une phrase"}]}
"oublis" est une liste vide si rien ne manque.
