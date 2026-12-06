"""
J.A.R.V.I.S — Navigateur de fichiers intégré au kiosque.

Remplace l'ouverture d'un Explorateur Windows natif (file_manager.ouvrir_dossier,
subprocess.Popen(['explorer', ...])) par un listing diffusé au frontend et
affiché dans l'overlay déjà construit pour les sites générés
(#site-genere-overlay, cf. generateur_site_gemini.py) : jamais de fenêtre
Windows visible par-dessus le kiosque.

Navigation limitée aux racines de dossiers utilisateur connues (bureau,
documents, téléchargements, images, vidéos, musique) — jamais le disque
entier — avec vérification anti-traversée de chemin à chaque déplacement.
"""

import os
from datetime import datetime

from file_manager import resoudre_chemin

# ATTENTION SÉCURITÉ : file_manager.resoudre_chemin() n'est PAS limité aux
# raccourcis connus -- si la chaîne passée ne correspond à aucun raccourci,
# elle est retournée telle quelle dès qu'elle existe sur le disque (ex.
# "C:/Windows" est un chemin valide et existant). Ouvrir une NOUVELLE racine
# de navigation doit donc être strictement limité à ces mots-clés ; la
# navigation en profondeur ensuite ne se fait elle que par nom d'entrée déjà
# listée (bornée sous la racine par _est_sous_racine), jamais par chemin libre.
RACINES_CONNUES = {
    "bureau", "desktop",
    "document", "documents",
    "téléchargement", "téléchargements", "telechargement", "telechargements", "downloads",
    "image", "images", "photo", "photos",
    "vidéo", "vidéos", "video", "videos",
    "musique", "music",
}

EXT_IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
EXT_TEXTE = {".txt", ".md", ".json", ".csv", ".log", ".py", ".js", ".ts",
             ".html", ".css", ".ini", ".yaml", ".yml", ".xml"}
TAILLE_MAX_APERCU_TEXTE = 200 * 1024  # 200 Ko

# État de la session de navigation en cours (un seul kiosque, un seul écran :
# pas besoin d'un état par client WebSocket).
_etat = {
    "racine": None,   # chemin absolu de la racine autorisée courante
    "relatif": "",    # sous-chemin courant relatif à la racine ("" = racine)
    "entrees": [],    # dernier listing diffusé (pour résoudre noms parlés/cliqués)
}


def session_ouverte() -> bool:
    return _etat["racine"] is not None


def _est_sous_racine(chemin_abs: str, racine_abs: str) -> bool:
    try:
        chemin_reel = os.path.realpath(chemin_abs)
        racine_reelle = os.path.realpath(racine_abs)
    except Exception:
        return False
    return chemin_reel == racine_reelle or chemin_reel.startswith(racine_reelle + os.sep)


def _formater_taille(octets: float) -> str:
    for unite in ["o", "Ko", "Mo", "Go"]:
        if octets < 1024:
            return f"{octets:.0f} {unite}" if unite == "o" else f"{octets:.1f} {unite}"
        octets /= 1024
    return f"{octets:.1f} To"


def _type_apercu(nom_fichier: str, taille: int):
    ext = os.path.splitext(nom_fichier)[1].lower()
    if ext in EXT_IMAGE:
        return "image"
    if ext in EXT_TEXTE and taille <= TAILLE_MAX_APERCU_TEXTE:
        return "texte"
    return None


def _lister(chemin_abs: str):
    entrees = []
    try:
        with os.scandir(chemin_abs) as it:
            for item in it:
                try:
                    stat = item.stat()
                except Exception:
                    continue
                maj = datetime.fromtimestamp(stat.st_mtime).strftime("%d/%m/%Y %H:%M")
                if item.is_dir():
                    entrees.append({
                        "nom": item.name, "type": "dossier", "ext": "",
                        "taille": "", "maj": maj, "apercu": None,
                    })
                else:
                    entrees.append({
                        "nom": item.name, "type": "fichier",
                        "ext": os.path.splitext(item.name)[1].lower(),
                        "taille": _formater_taille(stat.st_size),
                        "maj": maj,
                        "apercu": _type_apercu(item.name, stat.st_size),
                    })
    except Exception as e:
        print(f"[FICHIERS] Erreur listage {chemin_abs} : {e}")
    entrees.sort(key=lambda e: (e["type"] != "dossier", e["nom"].lower()))
    return entrees


def _diffuser_liste():
    import builtins
    diffuser = getattr(builtins, "send_web_broadcast_sync", None)
    if diffuser is None:
        return
    diffuser({
        "action": "fichiers_liste",
        "chemin_affiche": _etat["relatif"].replace(os.sep, "/") or "/",
        "peut_remonter": bool(_etat["relatif"]),
        "entrees": _etat["entrees"],
    })
    # Overlay de contenu affiché par-dessus l'écran principal : débloque la
    # souris du kiosque pour permettre de cliquer/scroller dans la liste.
    debloquer_souris = getattr(builtins, "debloquer_souris_kiosque", None)
    if debloquer_souris is not None:
        debloquer_souris()


def naviguer(nom_ou_chemin: str):
    """Ouvre une racine connue (bureau/documents/...) ou navigue vers un
    sous-dossier du listing courant (appels suivants, session déjà ouverte).
    Retourne (True, message) ou (False, message d'erreur pour la voix)."""
    nom_ou_chemin = (nom_ou_chemin or "").strip().strip('"').strip("'")
    if not nom_ou_chemin:
        return False, "Je n'ai pas compris quel dossier ouvrir, Kylian."

    cible_abs = None
    nouveau_relatif = None

    # 1. Session déjà ouverte : essayer un sous-dossier du listing courant.
    if _etat["racine"]:
        for entree in _etat["entrees"]:
            if entree["type"] == "dossier" and entree["nom"].lower() == nom_ou_chemin.lower():
                nouveau_relatif = os.path.join(_etat["relatif"], entree["nom"]) if _etat["relatif"] else entree["nom"]
                cible_abs = os.path.join(_etat["racine"], nouveau_relatif)
                break

    # 2. Sinon, résoudre comme une nouvelle racine -- strictement limité aux
    #    mots-clés connus (cf. avertissement sécurité en tête de fichier).
    if cible_abs is None:
        if nom_ou_chemin.strip().lower() not in RACINES_CONNUES:
            return False, f"Je ne peux ouvrir que vos dossiers personnels connus (documents, bureau, images...), pas {nom_ou_chemin}, Kylian."
        racine_abs = resoudre_chemin(nom_ou_chemin)
        if not racine_abs or not os.path.isdir(racine_abs):
            return False, f"Je ne trouve pas le dossier {nom_ou_chemin}, Kylian."
        _etat["racine"] = racine_abs
        nouveau_relatif = ""
        cible_abs = racine_abs

    # 3. Protection anti-traversée de chemin.
    if not _est_sous_racine(cible_abs, _etat["racine"]):
        return False, "Je ne peux pas ouvrir ce chemin, Kylian."

    _etat["relatif"] = nouveau_relatif
    _etat["entrees"] = _lister(cible_abs)
    _diffuser_liste()
    return True, "Je l'affiche à l'écran, Kylian."


def remonter():
    if not _etat["racine"] or not _etat["relatif"]:
        return False, "Vous êtes déjà à la racine du dossier, Kylian."
    parent = os.path.dirname(_etat["relatif"])
    cible_abs = os.path.join(_etat["racine"], parent) if parent else _etat["racine"]
    if not _est_sous_racine(cible_abs, _etat["racine"]):
        return False, "Je ne peux pas remonter plus haut, Kylian."
    _etat["relatif"] = parent
    _etat["entrees"] = _lister(cible_abs)
    _diffuser_liste()
    return True, "Je remonte d'un niveau, Kylian."


def ouvrir_element(nom: str):
    """Ouvre un élément du listing courant par son nom : navigue si dossier,
    diffuse un aperçu si fichier prévisualisable (image/texte)."""
    nom = (nom or "").strip()
    if not _etat["racine"]:
        return False, "Aucun dossier n'est ouvert, Kylian."

    entree = next((e for e in _etat["entrees"] if e["nom"].lower() == nom.lower()), None)
    if entree is None:
        entree = next((e for e in _etat["entrees"] if nom.lower() in e["nom"].lower()), None)
    if entree is None:
        return False, f"Je ne trouve pas {nom} dans ce dossier, Kylian."

    if entree["type"] == "dossier":
        return naviguer(entree["nom"])

    if entree["apercu"] is None:
        return False, f"Je ne peux pas prévisualiser {entree['nom']} depuis le kiosque, Kylian."

    chemin_abs = os.path.join(_etat["racine"], _etat["relatif"], entree["nom"]) \
        if _etat["relatif"] else os.path.join(_etat["racine"], entree["nom"])
    if not _est_sous_racine(chemin_abs, _etat["racine"]):
        return False, "Je ne peux pas ouvrir ce fichier, Kylian."

    import builtins
    diffuser = getattr(builtins, "send_web_broadcast_sync", None)
    if diffuser is None:
        return False, "Aperçu indisponible, Kylian."

    if entree["apercu"] == "image":
        from generateur_site_gemini import url_apercu_fichier
        url = url_apercu_fichier(_etat["racine"], _etat["relatif"], entree["nom"])
        if not url:
            return False, f"Je ne peux pas afficher {entree['nom']}, Kylian."
        diffuser({"action": "fichier_apercu", "nom": entree["nom"], "type": "image", "url": url})
    else:
        try:
            with open(chemin_abs, "r", encoding="utf-8", errors="replace") as f:
                contenu = f.read(TAILLE_MAX_APERCU_TEXTE)
        except Exception as e:
            print(f"[FICHIERS] Erreur lecture {chemin_abs} : {e}")
            return False, f"Je n'ai pas pu lire {entree['nom']}, Kylian."
        diffuser({"action": "fichier_apercu", "nom": entree["nom"], "type": "texte", "contenu": contenu})

    return True, f"Voici {entree['nom']}, Kylian."


def fermer():
    import builtins
    diffuser = getattr(builtins, "send_web_broadcast_sync", None)
    if diffuser is not None:
        diffuser({"action": "fichiers_fermer"})
    _etat["racine"] = None
    _etat["relatif"] = ""
    _etat["entrees"] = []
    # Retour à l'écran principal (orbe) : rebloque la souris du kiosque.
    rebloquer_souris = getattr(builtins, "rebloquer_souris_kiosque", None)
    if rebloquer_souris is not None:
        rebloquer_souris()
