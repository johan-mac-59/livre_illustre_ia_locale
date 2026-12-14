"""Mise en page du livre imprimé (Coollibri, 16 x 24 cm) : la place du texte et de l'image, mesurée par le code.

Disposition retenue (2026-11-19) : FACE_A_FACE. Chaque page de l'histoire est une double page en vis-à-vis :
le texte seul sur la page de gauche (paire), l'image sur la page de droite (impaire) avec, sous l'image, une légende
facultative (une phrase courte, écrite par l'auteur). Si le texte ne tient pas sur la page de gauche, il est trop long.
L'ancienne règle (FACE_A_FACE = False) :
Règle de l'auteur : une page de l'histoire tient sur UNE page du livre (image puis texte). Si le texte est trop long, elle
s'étale sur une DOUBLE page en vis-à-vis (paire à gauche, impaire à droite) : le texte sur la page de gauche, la suite
du texte avec l'image sur la page de droite. Au-delà, le texte est trop long et doit être raccourci.

La mesure utilise reportlab (la même que pour le PDF) : coupure réelle des lignes avec la police et la taille choisies.
Les réglages (marges, police par âge, rapport largeur/hauteur des dessins) sont des valeurs de départ, modifiables.
"""
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph
import re
from xml.sax.saxutils import escape

FORMAT = (160 * mm, 240 * mm)                          # largeur, hauteur (Coollibri, choix de l'auteur du 2026-11-16)
# Coollibri (FAQ, consultée le 2026-11-16) : « 2 cm de marges tout autour du document », zone de sécurité où rien
# d'important ne doit se trouver ; 3 mm de fond perdu tout autour pour un élément qui touche le bord (aucun ici : les
# dessins s'effacent en fondu vers le blanc, à l'intérieur des marges) ; images à 300 ppp au minimum.
MARGES = {"haut": 20 * mm, "bas": 20 * mm, "exterieur": 20 * mm, "interieur": 20 * mm}
FOND_PERDU = 3 * mm
ECART_IMAGE = 5 * mm                                   # entre l'image et le texte
RATIO_IMAGE = 4 / 3                                    # format supposé quand celui de l'image n'est pas connu
DPI = 300
NOM_FORMAT = f"{FORMAT[0] / mm / 10:g} x {FORMAT[1] / mm / 10:g} cm"

# Polices candidates pour les lecteurs débutants : lettres proches du script appris en CP (« a » et « g » simples,
# « I » et « l » distincts), larges et ouvertes. Fichiers TTF de Windows ; une police absente est ignorée.
POLICES = {
    "Century Gothic": "C:/Windows/Fonts/GOTHIC.TTF",       # « a » et « g » à une boucle, très ronde
    "Verdana": "C:/Windows/Fonts/verdana.ttf",             # très lisible en petit, « I » et « l » distincts
    "Comic Sans": "C:/Windows/Fonts/comic.ttf",            # écriture manuscrite simple, « a » à une boucle
    "Trebuchet": "C:/Windows/Fonts/trebuc.ttf",
    "Segoe Print": "C:/Windows/Fonts/segoepr.ttf",         # écriture manuscrite, préface seulement
    "Andika": "polices/Andika-Regular.ttf",                # conçue pour l'apprentissage de la lecture (SIL, licence libre OFL)
    "Trebuchet gras": "C:/Windows/Fonts/trebucbd.ttf",
    "Century Gothic gras": "C:/Windows/Fonts/GOTHICB.TTF",
    "Verdana gras": "C:/Windows/Fonts/verdanab.ttf",
    "Comic Sans gras": "C:/Windows/Fonts/comicbd.ttf",
}
# Titres : (police, corps, interligne) en points. Le titre principal ouvre l'histoire sur sa page de titre (impaire) ;
# un titre secondaire (titre d'une page de l'histoire, « ## Page 3 : la rencontre ») se place en haut de sa page,
# au-dessus de l'image. Échantillons : python mise_en_page.py titres.
TITRES = {"principal": ("Trebuchet gras", 32, 37), "secondaire": ("Trebuchet gras", 20, 25)}   # choix de l'auteur, 2026-11-16
ECART_TITRE = 6 * mm                                   # sous un titre secondaire
ECART_TITRE_IMAGE = 12 * mm                            # page de titre : entre le titre principal et son image
# âge -> (police, corps, interligne) en points. 6 ans : Trebuchet 16 pt, choisi par l'auteur sur échantillons (2026-11-16) ;
# les autres âges sont des valeurs de départ.
POLICE_PAR_AGE = {5: ("Century Gothic", 18, 26), 6: ("Trebuchet", 15, 21.5), 7: ("Century Gothic", 15, 22),
                  8: ("Verdana", 13, 19)}
# préface (2026-11-30) : écriture à la main, pour distinguer ce qu'il écrit à son fils des histoires
POLICE_PREFACE = ("Segoe Print", 14.5, 21)
POLICE_DEFAUT = ("Verdana", 12, 17)

LARGEUR = FORMAT[0] - MARGES["exterieur"] - MARGES["interieur"]
HAUTEUR = FORMAT[1] - MARGES["haut"] - MARGES["bas"]
CORPS_NUMERO = 10                                      # numéro de page (2026-11-30), posé sur la limite basse
RESERVE_NUMERO = CORPS_NUMERO * 0.75 + 2 * mm          # sa hauteur et 2 mm d'air : pris sur la place du TEXTE seulement
HAUTEUR_TEXTE = HAUTEUR - RESERVE_NUMERO               # une image peut descendre jusqu'en bas, le numéro passe sur son fondu
FACE_A_FACE = True                                     # texte à gauche, image + légende à droite (2026-11-19)
LEGENDE = ("Trebuchet", 13, 18)                        # police, corps, interligne de la légende sous l'image (à juger sur échantillon)
ECART_LEGENDE = 4 * mm                                 # entre l'image et sa légende
HAUTEUR_IMAGE_MAX = 0.55 * HAUTEUR                     # 11 cm : une image en portrait laisse de la place au texte


FORMATS = {"16x24": (160 * mm, 240 * mm), "A5paysage": (210 * mm, 148 * mm)}   # formats comparés (2026-11-19)


def choisir_format(nom):
    """Change le format du livre (nom de FORMATS) : recalcule le bloc utile. Les marges restent à 2 cm (confirmées par le gabarit Coollibri A5 paysage)."""
    global FORMAT, LARGEUR, HAUTEUR, HAUTEUR_TEXTE, HAUTEUR_IMAGE_MAX, NOM_FORMAT
    FORMAT = FORMATS[nom]
    LARGEUR = FORMAT[0] - MARGES["exterieur"] - MARGES["interieur"]
    HAUTEUR = FORMAT[1] - MARGES["haut"] - MARGES["bas"]
    HAUTEUR_TEXTE = HAUTEUR - RESERVE_NUMERO
    HAUTEUR_IMAGE_MAX = 0.55 * HAUTEUR
    NOM_FORMAT = f"{FORMAT[0] / mm / 10:g} x {FORMAT[1] / mm / 10:g} cm"


def typo(texte):
    """Typographie française : espace insécable avant « ! ? : ; » » et après « «  », pour qu'une ponctuation ne se retrouve jamais
    seule en début de ligne, séparée du mot qui la précède. L'apostrophe droite devient l'apostrophe courbe des livres
    (2026-11-29) : les fichiers de texte, eux, ne changent pas."""
    texte = texte.replace("'", "’")
    espace = chr(0xA0)                                   # espace insécable
    texte = re.sub(r"[ 	]+([!?:;»])", lambda m: espace + m.group(1), texte)
    return re.sub(r"(«)[ 	]+", lambda m: m.group(1) + espace, texte)


def esc(texte):
    """Texte prêt pour un paragraphe reportlab : typographie française, puis échappement XML."""
    return escape(typo(texte))


def police(nom):
    """Enregistre la police auprès de reportlab (une fois) ; retourne son nom, ou Helvetica si le fichier manque."""
    from pathlib import Path
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if nom in pdfmetrics.getRegisteredFontNames():
        return nom
    chemin = Path(POLICES.get(nom, ""))
    if not chemin.is_absolute():
        chemin = Path(__file__).resolve().parent / chemin
    if not chemin.is_file():
        return "Helvetica"
    pdfmetrics.registerFont(TTFont(nom, str(chemin)))
    return nom


def style_titre(niveau, choix=None):
    """Style d'un titre : niveau « principal » ou « secondaire » (ou choix explicite (police, corps, interligne))."""
    nom, corps, interligne = choix or TITRES[niveau]
    return ParagraphStyle(f"titre_{niveau}", fontName=police(nom), fontSize=corps, leading=interligne,
                          alignment=1 if niveau == "principal" else 2)     # principal centré, titre de page à droite


def hauteur_titre(titre, niveau="secondaire", choix=None):
    """Hauteur occupée par un titre (lignes réelles) ; 0 sans titre. Le titre secondaire compte son écart dessous."""
    if not titre:
        return 0
    p = Paragraph(esc(titre), style_titre(niveau, choix))
    _, h = p.wrap(LARGEUR, 10_000)
    return h + (ECART_TITRE if niveau == "secondaire" else 0)


def style(age, choix=None):
    """Style du texte de lecture pour l'âge (ou pour un choix explicite (police, corps, interligne))."""
    nom, corps, interligne = choix or POLICE_PAR_AGE.get(age, POLICE_DEFAUT)
    return ParagraphStyle("lecture", fontName=police(nom), fontSize=corps, leading=interligne,
                          spaceAfter=interligne * 0.5)


def lire_ratio(x):
    """Rapport largeur / hauteur d'une image : nombre, texte « 4:3 » ou « 3/4 », ou chemin d'une image (lue par Pillow)."""
    from pathlib import Path
    if x is None:
        return RATIO_IMAGE
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip()
    import re
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*[:/x]\s*(\d+(?:[.,]\d+)?)", s)
    if m:
        return float(m.group(1).replace(",", ".")) / float(m.group(2).replace(",", "."))
    if Path(s).is_file():
        from PIL import Image
        with Image.open(s) as im:
            return im.width / im.height
    raise ValueError(f"format d'image non compris : {x!r} (attendu : 4:3, 3:4, 1.5 ou un chemin d'image)")


def cadre_image(ratio=RATIO_IMAGE):
    """(largeur, hauteur) de l'image dans la page : la plus grande qui tient dans la largeur du bloc de texte sans dépasser
    HAUTEUR_IMAGE_MAX (sinon une image en portrait mangerait la page). Centrée en largeur si elle est plus étroite."""
    l = LARGEUR
    h = l / ratio
    if h > HAUTEUR_IMAGE_MAX:
        h = HAUTEUR_IMAGE_MAX
        l = h * ratio
    return l, h


def hauteur_image(ratio=RATIO_IMAGE):
    return cadre_image(ratio)[1]


def taille_image_px(ratio=RATIO_IMAGE):
    """Taille de l'image en pixels pour une impression à 300 dpi, selon son format."""
    l, h = cadre_image(ratio)
    return round(l / mm / 25.4 * DPI), round(h / mm / 25.4 * DPI)


def _lignes(texte, age, choix=None):
    """Lignes de texte (par paragraphe) et hauteur d'une ligne, avec la coupure réelle de reportlab."""
    st = style(age, choix)
    lignes = []
    for para in [p for p in texte.split("\n\n") if p.strip()]:
        p = Paragraph(esc(" ".join(para.split())), st)
        p.wrap(LARGEUR, 10_000)
        lignes.append(len(p.blPara.lines))
    return lignes, st.leading, st.spaceAfter


def _hauteur(lignes, interligne, apres):
    return sum(n * interligne for n in lignes) + apres * max(len(lignes) - 1, 0)


def style_legende():
    nom, corps, interligne = LEGENDE
    return ParagraphStyle("legende", fontName=police(nom), fontSize=corps, leading=interligne, alignment=1)


def hauteur_legende(legende):
    """Hauteur de la légende sous l'image (lignes réelles) ; 0 sans légende. Comprend l'écart avec l'image."""
    if not legende:
        return 0
    p = Paragraph(esc(legende), style_legende())
    _, h = p.wrap(LARGEUR, 10_000)
    return h + ECART_LEGENDE


def cadre_image_droite(ratio=RATIO_IMAGE, legende=None):
    """(largeur, hauteur) de l'image sur la page de droite : la plus grande qui tient dans le bloc utile, légende comprise."""
    ratio = lire_ratio(ratio)
    h_max = HAUTEUR - hauteur_legende(legende)
    l = LARGEUR
    h = l / ratio
    if h > h_max:
        h = h_max
        l = h * ratio
    return l, h


def disposition(texte, age, ratio=RATIO_IMAGE, choix=None, titre=None):
    """Où va le texte d'une page de l'histoire ? {type, remplissage, ...}

    type « page » : image + texte sur une page ; « double » : double page paire + impaire ; « trop_long » : ne tient
    pas même sur une double page (lignes_en_trop dit de combien). remplissage : part de la place disponible utilisée.
    """
    ratio = lire_ratio(ratio)
    lignes, interligne, apres = _lignes(texte, age, choix)
    h = _hauteur(lignes, interligne, apres) + hauteur_titre(titre)       # titre secondaire en haut de la page
    if FACE_A_FACE:                                       # texte seul sur la page de gauche, l'image est de l'autre côté
        if h <= HAUTEUR_TEXTE:
            return {"type": "double", "remplissage": round(h / HAUTEUR_TEXTE, 2), "lignes": sum(lignes)}
        return {"type": "trop_long", "remplissage": round(h / HAUTEUR_TEXTE, 2), "lignes": sum(lignes),
                "lignes_en_trop": int((h - HAUTEUR_TEXTE) // interligne) + 1}
    sous_image = HAUTEUR - hauteur_image(ratio) - ECART_IMAGE
    if h <= sous_image:
        return {"type": "page", "remplissage": round(h / sous_image, 2), "lignes": sum(lignes)}
    double = HAUTEUR + sous_image
    if h <= double:
        return {"type": "double", "remplissage": round(h / double, 2), "lignes": sum(lignes)}
    return {"type": "trop_long", "remplissage": round(h / double, 2), "lignes": sum(lignes),
            "lignes_en_trop": int((h - double) // interligne) + 1}


def probleme(texte, age, ratio=RATIO_IMAGE, titre=None):
    """Problème de place à renvoyer au rédacteur (chaîne vide si le texte tient)."""
    d = disposition(texte, age, ratio, titre=titre)
    if d["type"] != "trop_long":
        return ""
    return (f"texte trop long pour {'la page de gauche' if FACE_A_FACE else 'une double page'} du livre ({NOM_FORMAT}) : environ {d['lignes_en_trop']} ligne(s) "
            f"en trop, raccourcis en gardant tous les faits")


def plan_pages(types, premiere=1):
    """Pages du livre pour UNE histoire (règles de l'auteur).

    - L'histoire s'ouvre sur sa page de titre (titre principal + image en lien), toujours sur une page IMPAIRE.
    - Une page de l'histoire tient sur une page du livre, ou sur une double page en vis-à-vis : une page PAIRE et
      l'impaire qui la suit. Une image n'est jamais séparée de son texte.
    - Si une double page tomberait sur une page impaire, la page simple qui la précède devient elle-même une double
      page (même texte, plus d'air, image plus grande) : la parité est rétablie sans page blanche.
    - L'histoire suivante doit repartir sur une impaire : si la dernière page est impaire, une page de fin (paire) est
      ajoutée, à remplir (illustration, page pour écrire...).

    types : disposition de chaque page de l'histoire dans l'ordre (« page » ou « double » ; « trop_long » refusé).
    premiere : numéro de la page de titre (impair). Retourne {"pages": [...], "suivante": prochaine page libre (impaire),
    "promotions": [indices des pages simples passées en double], "page_de_fin": bool}.
    """
    if premiere % 2 == 0:
        raise ValueError(f"la page de titre doit être impaire (reçu {premiere})")
    if "trop_long" in types:
        raise ValueError("une page est trop longue pour une double page : à raccourcir avant le montage")
    plan = [{"element": "titre", "pages": [premiere]}]
    cour, promotions = premiere + 1, []
    for k, t in enumerate(types):
        if t == "double" and cour % 2 == 1:            # tomberait sur une impaire : la page simple précédente s'étale
            prec = plan[-1]
            prec["pages"].append(cour)
            prec["promue"] = True
            promotions.append(prec["page_histoire"])
            cour += 1
        n = 2 if t == "double" else 1
        plan.append({"element": "page", "page_histoire": k + 1, "type": t, "pages": list(range(cour, cour + n))})
        cour += n
    fin = cour % 2 == 0                                 # prochaine page libre paire : il faut une page de fin
    if fin:
        plan.append({"element": "page_de_fin", "pages": [cour]})
        cour += 1
    return {"pages": plan, "suivante": cour, "promotions": promotions, "page_de_fin": fin}


TEXTE_ECHANTILLON = ("Ce matin, Léon et Mila jouent dans le jardin. Soudain, ils entendent un petit bruit sous la haie. "
                     "C'est un chat roux, tout maigre. Il a l'air perdu. Mila lui apporte un bol de lait.\n\n"
                     "« Il a faim ! » dit Léon. Le chat boit le lait, puis il ronronne. Il ne veut plus partir.")


def capacite(age, choix=None, ratio=RATIO_IMAGE):
    """Nombre de mots qui tiennent environ sur une page avec l'image, et sur une double page."""
    phrase = "Le petit chat roux boit son lait dans le jardin. "
    res = {}
    for type_ in ("page", "double"):
        n = 1
        while disposition(phrase * (n + 1), age, ratio, choix)["type"] in (("page",) if type_ == "page" else ("page", "double")):
            n += 1
        res[type_] = len((phrase * n).split())
    return res


def echantillons(sortie, choix):
    """PDF au vrai format 16 x 24 cm : une page par choix (police, corps, interligne), image figurée et texte simple,
    à imprimer à 100 % pour juger la lecture d'un enfant de 6 ans."""
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(sortie), pagesize=FORMAT)
    for nom, corps, interligne in choix:
        reel = police(nom)
        x, haut = MARGES["exterieur"], FORMAT[1] - MARGES["haut"]
        c.setFillGray(0.85)
        c.roundRect(x, haut - hauteur_image(), LARGEUR, hauteur_image(), 4 * mm, stroke=0, fill=1)
        c.setFillGray(0.4)
        c.setFont("Helvetica", 9)
        c.drawCentredString(x + LARGEUR / 2, haut - hauteur_image() / 2, f"image ({LARGEUR / mm / 10:.1f} x {hauteur_image() / mm / 10:.1f} cm)".replace(".", ","))
        c.setFillGray(0)
        st = style(6, (nom, corps, interligne))
        y = haut - hauteur_image() - ECART_IMAGE
        for para in TEXTE_ECHANTILLON.split("\n\n"):
            p = Paragraph(esc(para), st)
            _, h = p.wrap(LARGEUR, 10_000)
            p.drawOn(c, x, y - h)
            y -= h + st.spaceAfter
        cap = capacite(6, (nom, corps, interligne))
        c.setFont("Helvetica", 7)
        c.drawString(x, 6 * mm, f"{nom if reel == nom else nom + ' (absente : Helvetica)'} {corps} pt, interligne "
                                f"{interligne} pt ; environ {cap['page']} mots sur une page avec l'image, "
                                f"{cap['double']} sur une double page")
        c.showPage()
    c.save()
    return sortie


def page_de_titre(titre, ratio=RATIO_IMAGE, choix=None, couleur=None):
    """Positions de la page de titre (règle de l'auteur) : titre principal centré sur la largeur ; l'ensemble titre + image
    centré sur la hauteur du bloc utile. Retourne {x_titre, y_haut_titre, h_titre, x_image, y_bas_image, l_image,
    h_image} en points, origine en bas à gauche de la page (repère reportlab)."""
    st = style_titre("principal", choix)
    p = Paragraph(f'<font color="{couleur}">{esc(titre)}</font>' if couleur else esc(titre), st)
    _, h_titre = p.wrap(LARGEUR, 10_000)
    l_img, h_img = cadre_image(lire_ratio(ratio))
    total = h_titre + ECART_TITRE_IMAGE + h_img
    y_haut = MARGES["bas"] + (HAUTEUR + total) / 2           # haut de l'ensemble, centré verticalement
    return {"x_titre": MARGES["exterieur"], "y_haut_titre": y_haut, "h_titre": h_titre, "paragraphe": p,
            "x_image": MARGES["exterieur"] + (LARGEUR - l_img) / 2, "y_bas_image": y_haut - total,
            "l_image": l_img, "h_image": h_img}


def echantillons_titres(sortie, titre, sous_titre, variantes):
    """PDF au vrai format : pour chaque variante (police, corps principal, corps secondaire), une page de titre (titre
    principal + image) puis une page avec un titre secondaire, l'image et le texte de lecture (police de 6 ans)."""
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(sortie), pagesize=FORMAT)
    x, haut = MARGES["exterieur"], FORMAT[1] - MARGES["haut"]

    def image(y, legende):
        l, h = cadre_image()
        c.setFillGray(0.85)
        c.roundRect(x + (LARGEUR - l) / 2, y - h, l, h, 4 * mm, stroke=0, fill=1)
        c.setFillGray(0.4)
        c.setFont("Helvetica", 9)
        c.drawCentredString(x + LARGEUR / 2, y - h / 2, legende)
        c.setFillGray(0)
        return y - h

    def bloc(texte, st, y):
        p = Paragraph(esc(texte), st)
        _, h = p.wrap(LARGEUR, 10_000)
        p.drawOn(c, x, y - h)
        return y - h

    for nom, principal, secondaire in variantes:
        etiquette = nom if police(nom) == nom else nom + " (absente : Helvetica)"
        pt = page_de_titre(titre, choix=(nom, principal, round(principal * 1.17)))
        pt["paragraphe"].drawOn(c, pt["x_titre"], pt["y_haut_titre"] - pt["h_titre"])
        image(pt["y_bas_image"] + pt["h_image"], "image du titre")
        c.setFont("Helvetica", 7)
        c.drawString(x, 6 * mm, f"Titre principal : {etiquette} {principal} pt")
        c.showPage()
        y = bloc(sous_titre, style_titre("secondaire", (nom, secondaire, round(secondaire * 1.25))), haut)
        y = image(y - ECART_TITRE, "image de la page") - ECART_IMAGE
        st = style(6)
        for para in TEXTE_ECHANTILLON.split("\n\n"):
            y = bloc(para, st, y) - st.spaceAfter
        c.setFont("Helvetica", 7)
        c.drawString(x, 6 * mm, f"Titre secondaire : {etiquette} {secondaire} pt ; texte : police de 6 ans")
        c.showPage()
    c.save()
    return sortie


def double_page(c, texte, age, ratio, legende=None, titre=None, nom_image="image"):
    """Dessine une double page sur le canevas c (2 pages : gauche = texte, droite = image + légende)."""
    x, haut = MARGES["exterieur"], FORMAT[1] - MARGES["haut"]
    y = haut
    if titre:
        p = Paragraph(esc(titre), style_titre("secondaire"))
        _, h = p.wrap(LARGEUR, 10_000)
        p.drawOn(c, x, y - h)
        y -= h + ECART_TITRE
    st = style(age)
    for para in [q for q in texte.split("\n\n") if q.strip()]:
        p = Paragraph(esc(" ".join(para.split())), st)
        _, h = p.wrap(LARGEUR, 10_000)
        p.drawOn(c, x, y - h)
        y -= h + st.spaceAfter
    c.showPage()
    l, h = cadre_image_droite(ratio, legende)
    c.setFillGray(0.85)
    c.roundRect(x + (LARGEUR - l) / 2, haut - h, l, h, 4 * mm, stroke=0, fill=1)
    c.setFillGray(0.4)
    c.setFont("Helvetica", 9)
    c.drawCentredString(x + LARGEUR / 2, haut - h / 2, f"{nom_image} ({l / mm / 10:.1f} x {h / mm / 10:.1f} cm)".replace(".", ","))
    c.setFillGray(0)
    if legende:
        p = Paragraph(esc(legende), style_legende())
        _, hl = p.wrap(LARGEUR, 10_000)
        p.drawOn(c, x, haut - h - ECART_LEGENDE - hl)
    c.showPage()


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["face_a_face"]:
        # python mise_en_page.py face_a_face <texte.md> [age] : double pages d'essai dans chaque format de FORMATS,
        # images figurées par des aplats gris (3:2), légende factice
        from pathlib import Path
        from reportlab.pdfgen.canvas import Canvas
        import re
        src = Path(sys.argv[2])
        age = int(sys.argv[3]) if len(sys.argv) > 3 else 6
        pages = [re.sub(r"\[[^\]]*\]", "", t).strip()
        for t in re.split(r"^## Page.*$", src.read_text(encoding="utf-8"), flags=re.M | re.I)[1:]]
        for nom_format in FORMATS:
            choisir_format(nom_format)
            sortie = Path(__file__).resolve().parent / "sorties" / "mise_en_page" / f"face_a_face_{nom_format}.pdf"
            sortie.parent.mkdir(parents=True, exist_ok=True)
            c = Canvas(str(sortie), pagesize=FORMAT)
            c.showPage()                                  # page 1 : page de titre (non figurée ici)
            print(f"== {nom_format} ({NOM_FORMAT}), bloc {LARGEUR / mm:.0f} x {HAUTEUR / mm:.0f} mm")
            for k, t in enumerate(pages, 1):
                d = disposition(t, age, "3:2")
                print(f"page {k} : {d['type']}, {d['lignes']} lignes, remplissage {d['remplissage']:.0%}")
                double_page(c, t, age, "3:2", legende="Légende : une phrase courte sous l'image.")
            c.save()
            print(sortie)
        raise SystemExit
    if sys.argv[1:2] == ["titres"]:
        from pathlib import Path
        sortie = Path(__file__).resolve().parent / "sorties" / "mise_en_page" / f"titres_{FORMAT[0] / mm:.0f}x{FORMAT[1] / mm:.0f}_v3.pdf"
        sortie.parent.mkdir(parents=True, exist_ok=True)
        variantes = [(n, p, s) for n in ("Trebuchet gras", "Century Gothic gras", "Comic Sans gras", "Verdana gras")
                     for p, s in ((30, 18), (36, 20), (42, 24))]
        print(echantillons_titres(sortie, "Le chat de Léon", "La découverte", variantes))
        raise SystemExit
    if sys.argv[1:2] == ["echantillons"]:
        from pathlib import Path
        sortie = Path(__file__).resolve().parent / "sorties" / "mise_en_page" / f"polices_6ans_{FORMAT[0] / mm:.0f}x{FORMAT[1] / mm:.0f}_marges{MARGES['haut'] / mm:.0f}mm.pdf"
        sortie.parent.mkdir(parents=True, exist_ok=True)
        presentes = [n for n in POLICES if police(n) == n]
        print("Polices absentes, ignorées :", ", ".join(n for n in POLICES if n not in presentes) or "aucune")
        choix = [(n, c, i) for n in presentes for c, i in ((16, 23), (17, 25), (18, 26))]
        print(echantillons(sortie, choix))
        for n, c, i in choix:
            print(f"{n:15} {c} pt : {capacite(6, (n, c, i))}")
        raise SystemExit
    age = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    nom, corps, interligne = POLICE_PAR_AGE.get(age, POLICE_DEFAUT)
    print(f"Format {NOM_FORMAT}, bloc de texte {LARGEUR / mm:.0f} x {HAUTEUR / mm:.0f} mm, {nom} {corps} pt "
          f"(interligne {interligne} pt) pour {age} ans ; capacité {capacite(age)}")
    for r in ("16:9", "3:2", "4:3", "1:1", "3:4", "2:3"):
        l, h = cadre_image(lire_ratio(r))
        print(f"Image {r:>4} : {l / mm:.0f} x {h / mm:.0f} mm, {'x'.join(map(str, taille_image_px(lire_ratio(r))))} px "
              f"à {DPI} dpi ; capacité {capacite(age, ratio=lire_ratio(r))}")
