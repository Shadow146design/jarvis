try:
    import pyautogui
except ImportError:
    pyautogui = None
import time
import pyperclip
import asyncio
import subprocess
import os
import re
import webbrowser
try:
    import requests
except ImportError:
    requests = None

# DEEZER
# ==========================================

_DOSSIER_ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
_IMG_BOUTON_PLAY_DEEZER = os.path.join(_DOSSIER_ASSETS, "deezer_play_button.png")
_IMG_RECHERCHE_PLAYLIST = os.path.join(_DOSSIER_ASSETS, "deezer_recherche_playlist.png")
_IMG_SHUFFLE_DEEZER = os.path.join(_DOSSIER_ASSETS, "deezer_shuffle.png")

def _trouver_fenetre_deezer():
    """Retourne le hwnd de la fenêtre de l'application Deezer, ou None si introuvable.

    On filtre par nom du processus propriétaire (Deezer.exe) et pas par un
    simple sous-texte "Deezer" dans le titre : un terminal ou un navigateur
    dont le titre mentionne "Deezer" (par ex. l'onglet de cette conversation)
    matchait aussi l'ancienne recherche par titre, ce qui pouvait faire
    focus/cliquer sur la mauvaise fenêtre — probablement la cause d'une
    partie des échecs précédents.
    """
    import win32gui, win32process
    try:
        import psutil
    except ImportError:
        psutil = None

    candidats = []
    def _cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if psutil is not None:
                if psutil.Process(pid).name().lower() == "deezer.exe":
                    candidats.append(hwnd)
            elif "Deezer" in win32gui.GetWindowText(hwnd):
                # Repli si psutil n'est pas installé (pip install psutil recommandé)
                candidats.append(hwnd)
        except Exception:
            pass
    win32gui.EnumWindows(_cb, None)
    if not candidats:
        return None
    if len(candidats) == 1:
        return candidats[0]

    # L'app Deezer (Electron) a plusieurs fenêtres/processus Deezer.exe (une
    # visible principale, et parfois des fenêtres annexes minuscules) :
    # prendre le premier trouvé au hasard pouvait renvoyer une fenêtre trop
    # petite, ce qui faisait échouer toute recherche d'image dessus
    # ("needle dimension(s) exceed the haystack ...", constaté en conditions
    # réelles). On prend donc la plus grande par surface, qui correspond à
    # la fenêtre principale.
    def _aire(hwnd):
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            return max(0, right - left) * max(0, bottom - top)
        except Exception:
            return 0
    return max(candidats, key=_aire)

def _rect_fenetre_deezer():
    """Retourne (left, top, right, bottom) de la fenêtre Deezer, ou None si introuvable."""
    import win32gui
    hwnd = _trouver_fenetre_deezer()
    if not hwnd:
        return None
    try:
        return win32gui.GetWindowRect(hwnd)
    except Exception:
        return None

def _focus_deezer():
    """Met la fenêtre Deezer au premier plan. Retourne True si trouvé."""
    import win32gui, win32con
    hwnd = _trouver_fenetre_deezer()
    if not hwnd:
        return False
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
        time.sleep(0.4)
        return True
    except Exception:
        return False

def _minimiser_deezer():
    """Réduit la fenêtre Deezer dans la barre des tâches, sans arrêter la lecture."""
    import win32gui, win32con
    hwnd = _trouver_fenetre_deezer()
    if hwnd:
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        except Exception:
            pass


def _clic(position_ou_x, y=None):
    """Déplace la souris puis clique, avec une courte pause entre les deux.

    Un clic instantané (moveTo+click en une frame) ne déclenche pas
    toujours l'action réelle dans l'interface Deezer (constaté en
    conditions réelles sur une pochette de résultat de recherche : le clic
    "atterrissait" visuellement mais ne lançait rien). Laisser le temps à
    l'état de survol de s'appliquer avant de cliquer résout le problème.
    """
    if y is None:
        x, y = position_ou_x
    else:
        x = position_ou_x
    pyautogui.moveTo(x, y)
    time.sleep(0.3)
    pyautogui.click()


def _clic_centre_deezer():
    """Clique au centre de la fenêtre Deezer pour lui donner le focus clavier actif.

    SetForegroundWindow ne suffit pas toujours : la fenêtre passe au premier
    plan mais ne reçoit pas réellement le focus clavier tant qu'un clic
    utilisateur n'a pas eu lieu dedans. Résultat, les touches s/space
    envoyées ensuite partent "dans le vide".
    """
    rect = _rect_fenetre_deezer()
    if not rect:
        return False
    try:
        left, top, right, bottom = rect
        _clic((left + right) // 2, (top + bottom) // 2)
        return True
    except Exception:
        return False

async def deezer_ouvrir():
    """Lance Deezer s'il n'est pas déjà ouvert."""
    try:
        if _focus_deezer():
            return "Deezer est déjà ouvert, Kylian, je l'ai mis au premier plan."
        
        # Le protocole Windows de base pour Deezer
        subprocess.Popen(["explorer", "deezer:"], shell=False)
        time.sleep(4)
        _focus_deezer()
        return "Deezer lancé, Kylian."
    except Exception as e:
        return f"Je n'ai pas réussi à ouvrir Deezer : {e}"

async def deezer_lecture_pause():
    """Basculer lecture / pause via la touche média globale."""
    pyautogui.press('playpause')
    return "Lecture/Pause, Kylian."

async def deezer_suivant():
    """Piste suivante via la touche média globale."""
    pyautogui.press('nexttrack')
    return "Piste suivante sur Deezer, Kylian."

async def deezer_precedent():
    """Piste précédente via la touche média globale."""
    pyautogui.press('prevtrack')
    return "Piste précédente sur Deezer, Kylian."

async def deezer_stop():
    """Met en pause."""
    _focus_deezer()
    time.sleep(0.2)
    pyautogui.press('playpause')
    return "Musique mise en pause sur Deezer, Kylian."

async def deezer_fermer():
    """Ferme complètement l'application Deezer (tous ses processus).

    Fermer juste la fenêtre (clic sur la croix / WM_CLOSE) ne suffit pas :
    Deezer se réduit dans la barre système au lieu de quitter réellement
    (constaté en conditions réelles, plusieurs process Deezer.exe restent
    actifs). On termine donc directement tous les process Deezer.exe.
    """
    try:
        import psutil
    except ImportError:
        return "Le module psutil n'est pas installé, je ne peux pas fermer Deezer, Kylian."

    processus = [p for p in psutil.process_iter(['name']) if (p.info['name'] or '').lower() == "deezer.exe"]
    if not processus:
        return "Deezer n'était pas ouvert, Kylian."

    for p in processus:
        try:
            p.terminate()
        except Exception:
            pass
    time.sleep(1.5)
    for p in processus:
        try:
            if p.is_running():
                p.kill()
        except Exception:
            pass

    return "Deezer est fermé, Kylian."

async def deezer_volume(direction, paliers=4):
    """Monte ou baisse le volume général du PC puisque Deezer n'a pas de raccourci volume universel simple."""
    time.sleep(0.2)
    for _ in range(int(paliers)):
        if direction in ("monter", "up", "augmenter", "plus"):
            pyautogui.press('volumeup')
        else:
            pyautogui.press('volumedown')
        time.sleep(0.05)
    msg = "Volume monté" if direction in ("monter", "up", "augmenter", "plus") else "Volume baissé"
    return f"{msg}, Kylian."

async def deezer_rechercher(recherche):
    """Ouvre la recherche Deezer, tape la requête et valide."""
    if not _focus_deezer():
        await deezer_ouvrir()
        time.sleep(3)
        _focus_deezer()
    time.sleep(0.5)

    # Ctrl+F est le raccourci classique de recherche sur beaucoup d'apps
    pyautogui.hotkey('ctrl', 'f')
    time.sleep(0.5)

    pyautogui.hotkey('ctrl', 'a')
    time.sleep(0.1)
    pyperclip.copy(recherche)
    pyautogui.hotkey('ctrl', 'v')
    time.sleep(0.2)
    pyautogui.press('enter')
    
    time.sleep(2.0)
    
    # Valider le premier resultat
    pyautogui.press('enter')
    time.sleep(0.5)
    
    # Essayer d'appuyer sur la barre espace pour jouer s'il est focus, 
    # sinon les touches media reprennent le relais
    pyautogui.press('enter')

    return f"C'est fait Kylian, je cherche '{recherche}' sur Deezer."


def deezer_lien_vers_uri_app(lien_web: str) -> str:
    """
    Convertit un lien web Deezer (y compris un lien court link.deezer.com)
    en URI native de l'application Deezer desktop (deezer://...).
    Retourne "" si la conversion échoue (lien non-Deezer ou ID introuvable).
    """
    if not lien_web:
        return ""
    if lien_web.startswith("deezer://"):
        return lien_web
    if "deezer.com" not in lien_web or requests is None:
        return ""

    url = lien_web
    if "link.deezer.com" in url:
        # Les liens de partage courts redirigent vers l'URL canonique
        try:
            r = requests.get(url, allow_redirects=True, timeout=6)
            url = r.url
        except Exception as e:
            print(f"[DEEZER] Impossible de résoudre le lien court : {e}")
            return ""

    m = re.search(r"deezer\.com/(?:[a-z]{2}/)?(playlist|album|track|artist)/(\d+)", url)
    if not m:
        return ""
    return f"deezer://www.deezer.com/{m.group(1)}/{m.group(2)}"


def _localiser_image(chemin_image, rect, confidence):
    """Localise une image de référence à l'écran, limité à la fenêtre Deezer (rect)."""
    if not os.path.isfile(chemin_image):
        return None
    try:
        region = None
        if rect:
            left, top, right, bottom = rect
            # GetWindowRect peut renvoyer un left/top négatif (bordure
            # invisible ajoutée par Windows aux fenêtres sans cadre, ex.
            # left=-134 constaté en conditions réelles). Une région avec une
            # coordonnée négative fait planter locateCenterOnScreen en
            # interne ("needle dimension(s) exceed the haystack..."), même
            # si la capture d'écran brute fonctionne. On borne donc à 0.
            left, top = max(0, left), max(0, top)
            region = (left, top, right - left, bottom - top)
        return pyautogui.locateCenterOnScreen(chemin_image, region=region, confidence=confidence)
    except Exception as e:
        print(f"[DEEZER] Localisation de {os.path.basename(chemin_image)} échouée : {e}")
        return None


def _localiser_image_avec_attente(chemin_image, rect, confidence, timeout=15, intervalle=1.0):
    """Comme _localiser_image, mais réessaie pendant `timeout` secondes.

    Une publicité vidéo Deezer (compte gratuit) peut masquer entièrement
    l'interface — bouton Play, barre de lecture et son icône shuffle — juste
    après l'ouverture d'une playlist ou un changement de morceau, pendant
    plusieurs secondes. Sans nouvelle tentative, le clic partait dans le
    vide sur l'écran de pub (constaté en conditions réelles).
    """
    fin = time.time() + timeout
    while True:
        position = _localiser_image(chemin_image, rect, confidence)
        if position or time.time() >= fin:
            return position
        time.sleep(intervalle)


def _slug_deezer(texte: str) -> str:
    return re.sub(r'[^a-z0-9]+', '_', texte.lower()).strip('_')


def _lancer_morceau_dans_playlist(rect, morceau: str) -> bool:
    """
    Cherche "morceau" dans la barre de recherche du sous-header d'une
    playlist Deezer déjà ouverte, et clique sur le résultat filtré pour le
    lancer précisément (plutôt que le premier morceau de la playlist).

    La position verticale de cette barre de recherche dépend de la hauteur
    du bandeau publicitaire parfois affiché au-dessus de l'en-tête (pas
    toujours présent) : elle est donc localisée par reconnaissance d'image
    (assets/deezer_recherche_playlist.png) plutôt que par coordonnées
    fixes.

    Pour cliquer sur ce résultat, trois méthodes sont tentées dans l'ordre :
    1. Sa pochette (assets/deezer_pochette_<morceau_normalisé>.png), qui
       reste visible en permanence — contrairement à son icône Play, qui ne
       s'affiche qu'au survol de la souris et est donc invisible tant
       qu'on ne l'a pas déjà repérée (problème d'œuf et de poule qui rend
       la recherche par image inutilisable pour la détecter directement).
    2. À défaut, l'icône Play générique, qui ne fonctionne que si le
       résultat est déjà visible sans scroll.
    3. En dernier repli, un décalage vertical fixe mesuré sous la barre de
       recherche : vérifié fiable en conditions réelles, bandeau
       publicitaire présent ou non, la barre de recherche elle-même étant
       déjà localisée par image (ce qui absorbe la variation de hauteur du
       bandeau).
    """
    if not rect:
        return False
    left, top, right, bottom = rect

    _focus_deezer()
    position_recherche = _localiser_image(_IMG_RECHERCHE_PLAYLIST, rect, confidence=0.75)
    if not position_recherche:
        # Repli : même ligne que le bouton Play du sous-header
        position_recherche = (left + int((right - left) * 0.80), top + int((bottom - top) * 0.47))

    _clic(position_recherche)
    time.sleep(0.4)
    pyautogui.hotkey('ctrl', 'a')
    pyperclip.copy(morceau)
    pyautogui.hotkey('ctrl', 'v')
    time.sleep(1.2)

    # Le résultat filtré apparaît, sans scroll nécessaire, à un décalage
    # vertical fixe sous la barre de recherche (vérifié en conditions
    # réelles, bandeau publicitaire présent ou non — la barre de recherche
    # elle-même est déjà localisée par image, ce qui absorbe la variation).
    # Le scroll pour repérer la pochette a été essayé mais dépasse souvent
    # la cible ; on tente d'abord la pochette sans scroll (précis si
    # trouvée), puis ce décalage fixe en repli fiable.
    chemin_pochette = os.path.join(_DOSSIER_ASSETS, f"deezer_pochette_{_slug_deezer(morceau)}.png")
    position_resultat = _localiser_image(chemin_pochette, rect, confidence=0.8) if os.path.isfile(chemin_pochette) else None

    if not position_resultat:
        region_resultats = (left, position_recherche[1] + 20, right - left, bottom - position_recherche[1] - 20)
        try:
            position_resultat = pyautogui.locateCenterOnScreen(
                _IMG_BOUTON_PLAY_DEEZER, region=region_resultats, confidence=0.7
            )
        except Exception:
            position_resultat = None

    if position_resultat:
        _clic(position_resultat)
    else:
        # Repli fiable : décalage fixe mesuré sous la barre de recherche
        rx = left + int((right - left) * 0.26)
        ry = position_recherche[1] + 188
        _clic(rx, ry)
    # Pas de playpause après coup ici non plus : bascule qui remettrait en
    # pause un clic ayant réussi (cf. deezer_lancer_playlist).
    return True


def _activer_mode_aleatoire(rect) -> bool:
    """Active le mode aléatoire via l'icône shuffle de la barre de lecture (bas de la fenêtre)."""
    if not rect:
        return False
    left, top, right, bottom = rect

    _focus_deezer()
    position = _localiser_image_avec_attente(_IMG_SHUFFLE_DEEZER, rect, confidence=0.75)
    if not position:
        # Repli : icône ancrée en bas de la fenêtre, indépendante du contenu affiché au-dessus
        position = (left + int((right - left) * 0.428), bottom - 52)

    _clic(position)
    return True


async def deezer_lancer_playlist(uri_app: str, morceau: str = None, mode_aleatoire: bool = False,
                                  minimiser_apres: bool = False) -> str:
    """
    Ouvre une playlist/album/piste Deezer via son URI native (deezer://...)
    directement dans l'application desktop (pas le navigateur), puis lance
    la lecture par clic réel (les raccourcis clavier ne sont pas reçus de
    façon fiable par l'application desktop, même avec le focus forcé) :

    - Si morceau est fourni, cherche ce titre dans la barre de recherche du
      sous-header de la playlist et lance précisément ce résultat (voir
      _lancer_morceau_dans_playlist).
    - Sinon, localise le gros bouton Play violet du sous-header par
      reconnaissance d'image (assets/deezer_play_button.png) et clique
      dessus, avec un repli par coordonnées proportionnelles si l'image ne
      matche pas.

    Si mode_aleatoire est True, active ensuite le mode aléatoire (icône
    shuffle de la barre de lecture) pour que les morceaux suivants soient
    tirés au hasard dans la playlist.

    Vérifié en conditions réelles : localisation + clics déclenchent bien
    la lecture du morceau demandé et l'activation du mode aléatoire.
    """
    try:
        subprocess.Popen(["explorer", uri_app], shell=False)
        time.sleep(4)
        _focus_deezer()
        time.sleep(3)
        _focus_deezer()

        rect = _rect_fenetre_deezer()

        if morceau:
            _lancer_morceau_dans_playlist(rect, morceau)
        else:
            position_bouton = _localiser_image_avec_attente(_IMG_BOUTON_PLAY_DEEZER, rect, confidence=0.8)
            if position_bouton:
                _clic(position_bouton)
            elif rect:
                # Coordonnées proportionnelles mesurées sur le vrai bouton
                # Play via capture d'écran (à ~9%/54% de la fenêtre, juste à
                # droite de la barre latérale) — l'ancienne estimation
                # (26%/73%) tombait entre deux lignes de titres et ne
                # cliquait rien.
                left, top, right, bottom = rect
                x = left + int((right - left) * 0.089)
                y = top + int((bottom - top) * 0.542)
                _clic(x, y)
            # Pas de filet de sécurité playpause ici : le clic sur le bon
            # emplacement démarre bien la lecture tout seul (vérifié en
            # conditions réelles avec une capture d'écran). playpause étant
            # une bascule, l'appeler inconditionnellement après un clic
            # réussi remet aussitôt la musique en pause.

        if mode_aleatoire:
            time.sleep(0.8)
            _activer_mode_aleatoire(rect)

        if minimiser_apres:
            time.sleep(0.5)
            _minimiser_deezer()

        return "C'est parti Kylian, je lance votre playlist sur l'application Deezer."
    except Exception as e:
        return f"Je n'ai pas réussi à lancer la playlist sur Deezer : {e}"


async def deezer_lancer_playlist_web(lien_web: str) -> str:
    """
    Ouvre une playlist/album/piste Deezer dans le navigateur par défaut, via
    son lien web (pas l'application desktop), puis envoie la touche "x" :
    sur la version web de Deezer, c'est le raccourci qui active directement
    le mode aléatoire (Shuffle) et démarre la lecture, en un seul appui.

    L'application desktop Deezer ne reçoit ni les clics ni les touches
    simulées par pyautogui (constaté même après SetForegroundWindow et un
    clic au centre de sa fenêtre) — signe probable d'une isolation
    d'entrée Windows (UIPI) entre le processus JARVIS et celui de Deezer.
    Une fenêtre de navigateur classique n'a pas ce problème : elle reçoit
    normalement le focus et les entrées simulées, ce qui rend cette approche
    beaucoup plus fiable.
    """
    try:
        webbrowser.open(lien_web, new=2)
        time.sleep(5)

        pyautogui.press('x')

        return "C'est parti Kylian, je lance votre playlist sur Deezer en mode aléatoire."
    except Exception as e:
        return f"Je n'ai pas réussi à lancer la playlist sur Deezer : {e}"
