"""
J.A.R.V.I.S — Génération autonome de sites web via Gemini.
Génère un site complet (un seul fichier HTML autonome, CSS/JS inline,
responsive) à partir d'une description en langage naturel, le sauvegarde
dans Documents/JarvisSites/ et l'affiche en overlay DANS la fenêtre webview
du kiosque (jamais dans une fenêtre de navigateur externe, qui casserait
l'exclusivité du kiosque et exposerait le bureau Windows) : le fichier est
servi par un mini serveur HTTP local (127.0.0.1 uniquement) et le frontend
est notifié par WebSocket pour l'afficher dans un iframe sandbox.
"""

import http.server
import json
import mimetypes
import os
import threading
import time
import urllib.parse
from datetime import datetime

SITES_DIR = os.path.join(os.path.expanduser("~"), "Documents", "JarvisSites")

# Dernier site genere -- permet de le "rejouer" vers un client WebSocket qui
# se (re)connecte juste apres coup, si la diffusion initiale a ete perdue
# (aucun client connecte au moment precis de l'appel a send_web_broadcast_sync).
_dernier_site_lock = threading.Lock()
_dernier_site_genere = None


def dernier_site_genere(max_age_s: float = 60.0):
    """Retourne le dernier site genere ({"url", "nom_fichier"}) s'il a moins de
    max_age_s secondes, sinon None."""
    with _dernier_site_lock:
        site = _dernier_site_genere
    if not site:
        return None
    if time.time() - site["ts"] > max_age_s:
        return None
    return {"url": site["url"], "nom_fichier": site["nom_fichier"]}


# Etat "overlay actuellement affiche a l'ecran" -- distinct de dernier_site_genere
# (qui expire au bout de max_age_s et sert a rejouer vers un client reconnecte).
# Permet a resoudre_commandes_locales() de savoir si "ferme le site"/"ferme ca"
# doit reellement fermer quelque chose, plutot que de partir vers l'IA generale.
_site_overlay_ouvert = False


def site_overlay_est_ouvert() -> bool:
    return _site_overlay_ouvert


def fermer_site_genere() -> None:
    """Ferme l'overlay de site genere cote frontend (bouton de fermeture
    equivalent, mais declenche depuis le backend -- ex. commande vocale
    "ferme le site") et rebloque la souris du kiosque en consequence."""
    global _site_overlay_ouvert
    _site_overlay_ouvert = False
    import builtins
    diffuser = getattr(builtins, "send_web_broadcast_sync", None)
    if diffuser is not None:
        diffuser({"action": "fermer_site_overlay"})
    rebloquer_souris = getattr(builtins, "rebloquer_souris_kiosque", None)
    if rebloquer_souris is not None:
        rebloquer_souris()

# ── Historique des tailles de sites generes -- sert a estimer le nombre de
# tokens attendu d'une nouvelle generation, pour calculer un pourcentage
# d'avancement pendant le streaming (cf. _estimation_tokens_cible). ─────────
HISTORIQUE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site_gen_historique.json")
MAX_HISTORIQUE = 20
# Estimation de depart avant tout historique (~9000 caracteres / 4 ~ 2250 tokens),
# coherente avec la taille typique des sites produits par SYSTEM_INSTRUCTION.
DEFAUT_TOKENS_CIBLE = 2200


def _charger_historique():
    try:
        with open(HISTORIQUE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [int(x) for x in data if isinstance(x, (int, float)) and x > 0]
    except Exception:
        pass
    return []


def _enregistrer_historique(taille_caracteres: int):
    historique = _charger_historique()
    historique.append(int(taille_caracteres))
    historique = historique[-MAX_HISTORIQUE:]
    try:
        with open(HISTORIQUE_PATH, "w", encoding="utf-8") as f:
            json.dump(historique, f)
    except Exception as e:
        print(f"[SITE_GEN] Erreur sauvegarde historique : {e}")


def _estimation_tokens_cible() -> int:
    """Longueur moyenne (en tokens estimes) des generations precedentes,
    utilisee comme denominateur du pourcentage d'avancement."""
    historique = _charger_historique()
    if not historique:
        return DEFAUT_TOKENS_CIBLE
    moyenne_caracteres = sum(historique) / len(historique)
    return max(500, int(moyenne_caracteres // 4))


# ── Etat de la generation en cours (un seul kiosque, une seule generation a
# la fois) -- interroge par la commande vocale "ou en est mon site". ────────
_generation_lock = threading.Lock()
_generation_etat = None


def etat_generation():
    """Retourne {"description", "pourcentage", "eta_s", "ecoule_s"} si une
    generation est en cours, sinon None (aucune fausse valeur renvoyee)."""
    with _generation_lock:
        etat = dict(_generation_etat) if _generation_etat else None
    if not etat or etat["termine"]:
        return None
    ecoule = max(0.001, time.time() - etat["debut"])
    tokens_recus = etat["tokens_estimes"]
    tokens_cible = etat["tokens_cible"] or DEFAUT_TOKENS_CIBLE
    # Plafonne a 95% : on n'annonce jamais 100% avant l'ecriture reelle du
    # fichier (cf. _generer_site_web_stream, qui met "termine" a True apres coup).
    pourcentage = min(95, int(100 * tokens_recus / tokens_cible))
    debit = tokens_recus / ecoule  # tokens/s
    tokens_restants = max(0, tokens_cible - tokens_recus)
    eta_s = (tokens_restants / debit) if debit > 0.01 else None
    return {
        "description": etat["description"],
        "pourcentage": pourcentage,
        "eta_s": eta_s,
        "ecoule_s": ecoule,
    }


# Port dedie au mini serveur de sites generes -- distinct du WebSocket
# principal (8765), du serveur mobile (8080) et du serveur video IPTV (8766).
SITES_HTTP_PORT = 8767

_sites_server_lock = threading.Lock()
_sites_server_started = False


def _racines_apercu_autorisees():
    """Racines de dossiers utilisateur que le navigateur de fichiers du
    kiosque (file_browser_overlay.py) a le droit de servir en apercu --
    jamais le disque entier, meme si le serveur n'ecoute que sur 127.0.0.1."""
    from file_manager import resoudre_chemin
    racines = []
    for cle in ["bureau", "documents", "téléchargements", "images", "vidéos", "musique"]:
        chemin = resoudre_chemin(cle)
        if chemin and os.path.isdir(chemin):
            racines.append(os.path.realpath(chemin))
    return racines


def _chemin_apercu_valide(chemin_abs):
    try:
        reel = os.path.realpath(chemin_abs)
    except Exception:
        return False
    return any(reel == r or reel.startswith(r + os.sep) for r in _racines_apercu_autorisees())


def url_apercu_fichier(racine, relatif, nom):
    """Construit l'URL locale d'apercu d'un fichier deja valide comme etant
    sous une racine autorisee (verification refaite ici par securite)."""
    chemin_abs = os.path.join(racine, relatif, nom) if relatif else os.path.join(racine, nom)
    if not _chemin_apercu_valide(chemin_abs):
        return ""
    _demarrer_serveur_sites()
    return f"http://127.0.0.1:{SITES_HTTP_PORT}/apercu?chemin={urllib.parse.quote(chemin_abs)}"


def _demarrer_serveur_sites():
    """Demarre paresseusement (une seule fois) un serveur HTTP minimal qui
    sert Documents/JarvisSites/ sur 127.0.0.1 uniquement (jamais 0.0.0.0 --
    ces fichiers HTML peuvent contenir du JS genere par l'IA, inutile de les
    exposer au reseau local). Permet au frontend de charger le site genere
    dans un iframe via http:// plutot que file:// (plus fiable, pas de
    restrictions CSP/sandbox liees au protocole file://).

    Sert aussi les apercus du navigateur de fichiers du kiosque (route
    /apercu?chemin=..., validee contre _racines_apercu_autorisees) -- meme
    port, pas de serveur/listener supplementaire."""
    global _sites_server_started
    with _sites_server_lock:
        if _sites_server_started:
            return
        os.makedirs(SITES_DIR, exist_ok=True)

        class _Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=SITES_DIR, **kwargs)

            def log_message(self, format, *args):
                pass  # Silencieux

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path == "/apercu":
                    self._servir_apercu(parsed.query)
                    return
                super().do_GET()

            def _servir_apercu(self, query):
                chemin_abs = (urllib.parse.parse_qs(query).get("chemin") or [""])[0]
                if not chemin_abs or not _chemin_apercu_valide(chemin_abs) or not os.path.isfile(chemin_abs):
                    self.send_error(403)
                    return
                try:
                    type_mime = mimetypes.guess_type(chemin_abs)[0] or "application/octet-stream"
                    with open(chemin_abs, "rb") as f:
                        contenu = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", type_mime)
                    self.send_header("Content-Length", str(len(contenu)))
                    self.end_headers()
                    self.wfile.write(contenu)
                except Exception as e:
                    print(f"[FICHIERS] Erreur apercu {chemin_abs} : {e}")
                    self.send_error(500)

        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", SITES_HTTP_PORT), _Handler)
        except OSError as e:
            print(f"[SITE_GEN] Serveur de sites generes deja actif ou port {SITES_HTTP_PORT} indisponible : {e}")
            _sites_server_started = True
            return
        threading.Thread(target=server.serve_forever, daemon=True).start()
        _sites_server_started = True
        print(f"[SITE_GEN] Serveur de sites generes demarre sur http://127.0.0.1:{SITES_HTTP_PORT}/")

# Liste de modèles de génération, essayés dans l'ordre (fallback en cascade) —
# dédiée plutôt que dépendante de builtins.CHOSEN_MODEL, pour qu'un futur
# changement du modèle de chat général (main2.py) n'affecte pas silencieusement
# la génération de sites. Même liste que MODELS_LIST dans main2.py, pour que
# la génération de site survive aux mêmes 503/surcharges ponctuelles que le
# reste de JARVIS au lieu d'abandonner après un seul essai.
GENERATION_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-flash-latest", "gemini-3.1-pro-preview"]

SYSTEM_INSTRUCTION = (
    "Tu es un outil de génération de sites web. On te donne un sujet ; tu produis "
    "un site web complet, autonome, dans UN SEUL fichier HTML, entièrement consacré à CE SUJET.\n\n"
    "RÈGLES CRITIQUES :\n"
    "1. Renvoie UNIQUEMENT du code HTML pur. Aucune balise markdown (pas de ```html, pas de ```). "
    "Aucun texte explicatif avant ou après le code.\n"
    "2. Le CSS et le JavaScript doivent être intégrés directement dans le fichier "
    "(balises <style> et <script>), sans dépendance externe (pas de CDN, pas de fichier séparé), "
    "sauf éventuellement des polices Google Fonts ou des icônes via un CDN public si cela améliore réellement le rendu.\n"
    "3. Le site doit être responsive (mobile, tablette, desktop) et avoir un design moderne et soigné : "
    "mise en page cohérente, typographie lisible, palette de couleurs harmonieuse, espacements corrects.\n"
    "4. Le document doit commencer par <!DOCTYPE html> et être un HTML5 valide et complet.\n"
    "5. Le contenu (textes, sections, images, thème visuel) doit correspondre EXCLUSIVEMENT au sujet "
    "fourni par l'utilisateur. Ne dévie jamais vers un autre sujet, et ne mentionne ni ne mets en scène "
    "JARVIS, un assistant vocal, un tableau de bord domotique/sécurité ou un système d'IA, sauf si "
    "l'utilisateur le demande explicitement dans son sujet.\n"
    "6. Reste raisonnable en longueur : 4 à 6 sections suffisent pour un site convaincant. Pas de CSS "
    "répété ou de sections redondantes, pas de commentaires inutiles dans le code — chaque ligne doit "
    "servir le rendu final, pour que la génération reste rapide."
)


def _get_client():
    """Réutilise le client Gemini déjà initialisé par main2.py si le module
    tourne dans ce contexte (même clé API, pas de client ni de quota dupliqués).
    Sinon (module utilisé de façon autonome), initialise son propre client à
    partir de la clé API du .env du projet."""
    import builtins
    client = getattr(builtins, "client", None)
    if client is not None:
        return client

    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        return None

    import google.genai as genai
    return genai.Client(api_key=api_key)


def _nettoyer_html(texte: str) -> str:
    """Retire d'éventuelles balises markdown résiduelles autour du code HTML."""
    texte = (texte or "").strip()
    if texte.startswith("```"):
        lignes = texte.split("\n")
        if lignes[0].startswith("```"):
            lignes = lignes[1:]
        if lignes and lignes[-1].startswith("```"):
            lignes = lignes[:-1]
        texte = "\n".join(lignes).strip()
    return texte


def _parler_sync(message: str):
    """Fait parler JARVIS depuis ce thread de fond (pas une coroutine) --
    passe par builtins.parler_sync, expose par main2.py, qui programme la
    coroutine parler() sur la boucle asyncio principale. Silencieux si le
    module tourne hors du contexte main2.py (pas de crash)."""
    import builtins
    diffuser_parole = getattr(builtins, "parler_sync", None)
    if diffuser_parole is not None:
        try:
            diffuser_parole(message)
        except Exception as e:
            print(f"[SITE_GEN] Erreur parler_sync : {e}")


def lancer_generation_site_async(description: str) -> str:
    """Lance la génération d'un site en tâche de fond (thread daemon) et
    retourne IMMÉDIATEMENT un message d'accusé de réception -- ne bloque
    jamais JARVIS, qui reste disponible pour d'autres commandes (y compris
    "où en est mon site") pendant que ça tourne. Le message de fin
    (succès/échec) est énoncé plus tard par le thread lui-même."""
    description = (description or "").strip()
    if not description:
        return "Désolé Kylian, je n'ai pas compris ce que le site devait contenir."

    global _generation_etat
    with _generation_lock:
        if _generation_etat and not _generation_etat["termine"]:
            return ("Une génération de site est déjà en cours, Kylian — "
                    "patientez qu'elle se termine avant d'en lancer une nouvelle.")
        _generation_etat = {
            "description": description,
            "debut": time.time(),
            "tokens_estimes": 0,
            "tokens_cible": _estimation_tokens_cible(),
            "termine": False,
            "erreur": None,
        }

    threading.Thread(target=_generer_site_web_stream, args=(description,), daemon=True).start()
    return ("D'accord Kylian, je m'y mets — vous pouvez continuer à me parler pendant "
            "ce temps, demandez-moi où ça en est si vous voulez savoir.")


def _generer_site_web_stream(description: str):
    """Travail de fond (thread) : génère le site en streaming (mise à jour de
    _generation_etat token par token pour le suivi de progression), l'écrit
    sur disque, notifie le frontend, puis énonce le résultat à voix haute."""
    def _terminer(erreur=None):
        with _generation_lock:
            if _generation_etat:
                _generation_etat["termine"] = True
                _generation_etat["erreur"] = erreur

    client = _get_client()
    if client is None:
        _terminer("clé API manquante")
        _parler_sync("Désolé Kylian, la génération de site est indisponible : la clé API Gemini n'est pas configurée.")
        return

    prompt = (
        f"Sujet du site (à respecter strictement, sans en dévier) : {description}\n\n"
        "Génère le code HTML complet en respectant toutes les règles de structure."
    )

    from google.genai import types as _gtypes
    html = None
    derniere_erreur = None
    for _model in GENERATION_MODELS:
        morceaux = []
        with _generation_lock:
            if _generation_etat:
                _generation_etat["tokens_estimes"] = 0
        try:
            print(f"[SITE_GEN] Essai modèle : {_model}")
            flux = client.models.generate_content_stream(
                model=_model,
                contents=prompt,
                config=_gtypes.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.6,
                ),
            )
            for morceau in flux:
                texte = getattr(morceau, "text", None)
                if not texte:
                    continue
                morceaux.append(texte)
                longueur = sum(len(m) for m in morceaux)
                with _generation_lock:
                    if _generation_etat:
                        _generation_etat["tokens_estimes"] = longueur // 4
            html_candidat = _nettoyer_html("".join(morceaux))
            if html_candidat:
                html = html_candidat
                break
            derniere_erreur = "réponse vide"
            print(f"[SITE_GEN] Modèle {_model} : réponse vide — essai du modèle suivant.")
        except Exception as e:
            derniere_erreur = str(e)
            print(f"[SITE_GEN] Échec modèle {_model} : {e} — essai du modèle suivant.")
            continue

    if not html:
        _terminer(derniere_erreur or "réponse vide")
        _parler_sync(f"Désolé Kylian, la génération du site a échoué sur tous les modèles disponibles. Détail de la dernière erreur : {derniere_erreur}")
        return

    try:
        os.makedirs(SITES_DIR, exist_ok=True)
        horodatage = datetime.now().strftime("%Y%m%d_%H%M%S")
        nom_fichier = f"site_{horodatage}.html"
        chemin = os.path.join(SITES_DIR, nom_fichier)
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(html)
    except Exception as e:
        print(f"[SITE_GEN] Erreur sauvegarde fichier : {e}")
        _terminer(str(e))
        _parler_sync(f"Désolé Kylian, le site a été généré mais je n'ai pas pu l'enregistrer. Détail : {e}")
        return

    # Alimente l'historique de tailles AVANT de marquer "termine" -- affine
    # l'estimation des prochaines generations avec cette nouvelle donnee.
    _enregistrer_historique(len(html))

    _demarrer_serveur_sites()
    url = f"http://127.0.0.1:{SITES_HTTP_PORT}/{nom_fichier}"

    global _dernier_site_genere
    with _dernier_site_lock:
        _dernier_site_genere = {"url": url, "nom_fichier": nom_fichier, "ts": time.time()}

    try:
        import builtins
        diffuser = getattr(builtins, "send_web_broadcast_sync", None)
        if diffuser is not None:
            global _site_overlay_ouvert
            _site_overlay_ouvert = True
            diffuser({"action": "site_genere", "url": url, "nom_fichier": nom_fichier})
            # Overlay de contenu affiché par-dessus l'écran principal : débloque
            # la souris du kiosque pour permettre de cliquer/scroller dans le site.
            debloquer_souris = getattr(builtins, "debloquer_souris_kiosque", None)
            if debloquer_souris is not None:
                debloquer_souris()
        else:
            print("[SITE_GEN] send_web_broadcast_sync indisponible — impossible de notifier le frontend "
                  "(module utilisé hors du contexte main2.py).")
    except Exception as e:
        print(f"[SITE_GEN] Erreur notification frontend : {e}")

    print(f"[SITE_GEN] Site généré : {chemin} — servi sur {url}")
    # "termine" mis a True seulement maintenant, APRES ecriture reelle du
    # fichier -- jamais de 100% (ou de fin de generation) annonce en avance.
    _terminer(None)
    _parler_sync(f"C'est fait Kylian, votre site a été généré et enregistré sous le nom "
                 f"{nom_fichier}. Je l'affiche à l'écran.")
