"""
J.A.R.V.I.S — Mode kiosque
Verrouille l'ecran en plein ecran (SOURIS bloquee uniquement — le clavier
reste 100% fonctionnel en permanence), affiche un ecran de boot puis bascule
sur l'interface JARVIS existante, et maintient la liaison serie avec le
reacteur Arc physique (RP2040).

Un combo de secours ramene immediatement a la normale (souris debloquee,
fenetre fermee) : Ctrl+Alt+Shift+F12. En usage normal, le kiosque reste
ouvert INDEFINIMENT (pas de limite de temps) jusqu'a ce combo, ou jusqu'a
l'arret du process par jarvis_watcher.py (reacteur debranche). Un filet de
securite independant (minuteur) n'est arme qu'en cas de VRAI probleme
empechant le fonctionnement normal (ex : hook clavier de secours qui n'a
pas pu s'installer au demarrage, rendant le combo manuel inutilisable) --
il ne s'agit pas d'une limite de temps qui s'applique dans tous les cas.

Lance par jarvis_watcher.py des que le reacteur est detecte en USB.
Peut aussi etre lance manuellement : python jarvis_kiosk.py [--port COM5]

Mode test sans matériel : python jarvis_kiosk.py --simuler-reacteur
(ou variable d'environnement JARVIS_KIOSK_SIMULATION=1). Lance le kiosque
(boot, plein ecran, blocage souris, combo de secours) sans liaison serie reelle.
A UTILISER UNIQUEMENT POUR TESTER — ne pas laisser actif en usage reel.
"""

import os
import sys
import time
import socket
import ctypes
import threading
from ctypes import wintypes

# Alias sys.modules AVANT tout import de main2, pour que "import jarvis_kiosk"
# fait depuis main2.py retombe sur CETTE instance (celle qui possede la
# vraie connexion serie), au lieu de recharger le fichier a neuf.
sys.modules.setdefault("jarvis_kiosk", sys.modules[__name__])

APP_DIR = os.path.dirname(os.path.abspath(__file__))

FRONTEND_URL = "http://localhost:5173"
FRONTEND_URL_FALLBACK = "http://localhost:8080"
BOOT_HTML = os.path.join(APP_DIR, "boot_sequence.html")

REACTOR_BAUDRATE = 115200

try:
    import serial
    _SERIAL_OK = True
except ImportError:
    serial = None
    _SERIAL_OK = False

try:
    import webview
    _WEBVIEW_OK = True
except ImportError:
    webview = None
    _WEBVIEW_OK = False


_serial_conn = None
_serial_lock = threading.Lock()
_window = None
_fermeture_autorisee = False


# ==================== LIAISON SERIE AVEC LE REACTEUR ====================

def _detecter_port_reacteur():
    """Cherche un port serie correspondant au reacteur (VID/PID)."""
    if not _SERIAL_OK:
        return None
    from serial.tools import list_ports
    # VID/PID du firmware RP2040 du reacteur -- A DEFINIR une fois le firmware
    # flashe (branchez le reacteur puis `python -m serial.tools.list_ports -v`).
    REACTOR_VID = 0x2E8A  # Raspberry Pi Foundation (defaut RP2040)
    REACTOR_PID = 0x000A  # Placeholder -- remplacer par le vrai PID du firmware
    for port in list_ports.comports():
        if port.vid == REACTOR_VID and port.pid == REACTOR_PID:
            return port.device
    return None


def ouvrir_serie(port_force=None):
    global _serial_conn
    if not _SERIAL_OK:
        print("[KIOSK] pyserial non installe — le reacteur ne recevra pas d'etat (interface seule).")
        return
    port = port_force or _detecter_port_reacteur()
    if not port:
        print("[KIOSK] Reacteur non trouve sur les ports serie — mode degrade (pas de liaison serie).")
        return
    try:
        with _serial_lock:
            _serial_conn = serial.Serial(port, REACTOR_BAUDRATE, timeout=1)
        print(f"[KIOSK] Liaison serie ouverte avec le reacteur sur {port}.")
    except Exception as e:
        print(f"[KIOSK] Impossible d'ouvrir la liaison serie ({port}) : {e}")
        _serial_conn = None


def envoyer_etat_reacteur(state: str) -> None:
    """Envoie un etat (LISTEN / PROCESS / SPEAK) au reacteur physique.
    No-op silencieux si le reacteur n'est pas connecte."""
    global _serial_conn
    if _serial_conn is None:
        return
    try:
        with _serial_lock:
            _serial_conn.write(f"{state}\n".encode("utf-8"))
    except Exception as e:
        print(f"[KIOSK] Erreur envoi etat reacteur ({state}) : {e}")
        try:
            _serial_conn.close()
        except Exception:
            pass
        _serial_conn = None


def fermer_serie():
    global _serial_conn
    if _serial_conn is not None:
        try:
            _serial_conn.close()
        except Exception:
            pass
        _serial_conn = None


# ==================== VERROUILLAGE SOURIS (hook souris) + COMBO DE SECOURS ====================
# Le clavier n'est JAMAIS bloqué (aucun BlockInput) : seule la souris est
# interceptée et avalée via un hook bas niveau WH_MOUSE_LL. Le clavier reste
# utilisable en permanence, notamment pour le combo de secours.

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14

WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104

VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_MENU = 0x12   # Alt
VK_F12 = 0x7B

# use_last_error=True : necessaire pour que ctypes.get_last_error() reflete
# fiablement le vrai code d'erreur Win32 en cas d'echec (sans ce flag,
# ctypes.windll.* ne preserve pas la valeur de GetLastError() entre l'appel
# echoue et sa lecture cote Python).
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# GetAsyncKeyState avec les codes generiques (VK_CONTROL/VK_SHIFT/VK_MENU)
# reconnait indifferemment la touche Gauche ou Droite. C'est deliberement
# PAS le vkCode brut du hook WH_KEYBOARD_LL : celui-ci rapporte les codes
# specifiques Gauche/Droite (VK_LCONTROL/VK_RCONTROL 0xA2/0xA3,
# VK_LSHIFT/VK_RSHIFT 0xA0/0xA1, VK_LMENU/VK_RMENU 0xA4/0xA5), jamais les
# codes generiques 0x11/0x10/0x12 -- c'est pour ca que le combo de secours
# ne se declenchait jamais malgre l'appui physique des 4 touches.
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]

# restype/argtypes explicites pour TOUTES les fonctions retournant un
# handle/pointeur : sans ça, ctypes suppose un retour c_int (32 bits) par
# defaut pour une fonction Windows non declaree. En Python 64 bits,
# GetModuleHandleW renvoie un handle 64 bits quasi toujours > 2^31 (adresse
# de module soumise a l'ASLR) : sans restype correct, ctypes TRONQUE
# silencieusement la valeur de retour (verifie : 0x7ff701e50000 devient
# 0x1e50000), ce qui corrompt le handle de module passe a
# SetWindowsHookExW -> echec silencieux avec GetLastError()=126
# (ERROR_MOD_NOT_FOUND). Reproductible sur N'IMPORTE QUEL Python 64 bits,
# admin ou non -- ce n'est PAS un probleme d'UIPI, de desktop ou d'antivirus.
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.HMODULE, wintypes.DWORD]

user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, ctypes.c_void_p]

user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]

user32.GetMessageW.restype = ctypes.c_int
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]

user32.TranslateMessage.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]

user32.DispatchMessageW.restype = ctypes.c_ssize_t
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


#  restype c_ssize_t (pas c_long) : LRESULT est pointer-sized (LONG_PTR),
# donc 64 bits sur Python 64 bits -- c_long reste 32 bits meme sur Windows
# 64 bits (modele LLP64). Nos handlers ne renvoient que 0/1/CallNextHookEx,
# donc ca ne changeait rien en pratique, mais c'est le type correct pour
# rester coherent avec CallNextHookEx (meme restype, cf. plus haut).
LowLevelKeyboardProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, ctypes.POINTER(KBDLLHOOKSTRUCT))
LowLevelMouseProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, ctypes.POINTER(MSLLHOOKSTRUCT))

_kb_hook_handle = None
_mouse_hook_handle = None
_souris_bloquee = False

# Signale la fin (succes ou echec) de l'installation des hooks par le thread
# dedie -- permet a bloquer_souris() de savoir si le combo manuel sera
# reellement utilisable avant de decider d'armer ou non le filet de secours.
_hooks_installes = threading.Event()
_kb_hook_ok = False


def _touche_appuyee(vk):
    return (user32.GetAsyncKeyState(vk) & 0x8000) != 0


def _combo_urgence_detecte():
    return _touche_appuyee(VK_CONTROL) and _touche_appuyee(VK_MENU) and _touche_appuyee(VK_SHIFT)


def _hook_proc_clavier(nCode, wParam, lParam):
    # Le hook bas niveau (WH_KEYBOARD_LL) reçoit tous les événements clavier —
    # le clavier n'étant jamais bloqué, ceci sert uniquement à détecter le
    # seul combo de secours : Ctrl+Alt+Shift+F12. On ne réagit qu'au KEYDOWN
    # de F12 (déclencheur), et on vérifie l'état réel des modificateurs via
    # GetAsyncKeyState plutôt qu'un set suivi manuellement : plus fiable
    # (aucun risque de touche "fantôme" bloquée si un KEYUP est raté) et
    # insensible au fait que vkCode rapporte la touche Gauche ou Droite.
    if nCode == 0:
        vk = lParam.contents.vkCode
        if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN) and vk == VK_F12 and _combo_urgence_detecte():
            print("[KIOSK] Combo de secours detecte (Ctrl+Alt+Shift+F12) — deverrouillage.")
            threading.Thread(target=failsafe_handler, daemon=True).start()
    return user32.CallNextHookEx(_kb_hook_handle, nCode, wParam, lParam)


def _hook_proc_souris(nCode, wParam, lParam):
    # Avale l'evenement (ne pas propager, ne pas appeler CallNextHookEx) tant
    # que la souris est bloquee : clics, mouvement et molette sont interceptes.
    if nCode == 0 and _souris_bloquee:
        return 1
    return user32.CallNextHookEx(_mouse_hook_handle, nCode, wParam, lParam)


_hook_proc_clavier_ref = LowLevelKeyboardProc(_hook_proc_clavier)
_hook_proc_souris_ref = LowLevelMouseProc(_hook_proc_souris)


def _boucle_hooks_secours():
    """Installe les hooks bas niveau (clavier pour le combo de secours,
    souris pour le blocage) + pompe de messages dediee (necessaire :
    SetWindowsHookEx(WH_*_LL) exige un message loop sur le thread qui a
    installe le hook)."""
    global _kb_hook_handle, _mouse_hook_handle, _kb_hook_ok
    module_handle = kernel32.GetModuleHandleW(None)

    ctypes.set_last_error(0)
    _kb_hook_handle = user32.SetWindowsHookExW(WH_KEYBOARD_LL, _hook_proc_clavier_ref, module_handle, 0)
    _kb_hook_ok = bool(_kb_hook_handle)
    if not _kb_hook_ok:
        print(f"[KIOSK] ATTENTION : impossible d'installer le hook clavier de secours "
              f"(GetLastError={ctypes.get_last_error()}).")

    ctypes.set_last_error(0)
    _mouse_hook_handle = user32.SetWindowsHookExW(WH_MOUSE_LL, _hook_proc_souris_ref, module_handle, 0)
    if not _mouse_hook_handle:
        print(f"[KIOSK] ATTENTION : impossible d'installer le hook souris "
              f"(GetLastError={ctypes.get_last_error()}).")

    # Signale la fin de la tentative d'installation (succes ou echec) AVANT de
    # rentrer dans la pompe de messages bloquante ci-dessous : c'est ce que
    # bloquer_souris() attend pour decider d'armer ou non le filet de secours.
    _hooks_installes.set()

    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def demarrer_hooks_secours():
    threading.Thread(target=_boucle_hooks_secours, daemon=True).start()


DELAI_SECOURS_AUTO_SEC = 20

_secours_declenche = threading.Event()
_secours_lock = threading.Lock()
_minuteur_secours = None
_minuteur_secours_delai = DELAI_SECOURS_AUTO_SEC


def _minuteur_secours_expire():
    """Filet de securite : ne doit etre arme que quand un vrai probleme rend
    le combo manuel inutilisable (cf. _armer_filet_secours_si_necessaire).
    S'il se declenche, on debloque automatiquement -- sans dependre d'aucune
    touche."""
    if not _secours_declenche.is_set():
        print(f"[KIOSK] Filet de securite : probleme detecte et pas de "
              f"deverrouillage manuel apres {_minuteur_secours_delai}s — "
              f"deverrouillage automatique.")
        failsafe_handler()


def demarrer_minuteur_secours(delai=DELAI_SECOURS_AUTO_SEC):
    """(Re)arme le filet de securite. A n'appeler QUE via
    _armer_filet_secours_si_necessaire(), jamais inconditionnellement : ce
    minuteur est un filet de secours pour les pannes reelles, pas une limite
    de temps qui s'applique en usage normal."""
    global _minuteur_secours, _minuteur_secours_delai
    if _minuteur_secours is not None:
        _minuteur_secours.cancel()
    _minuteur_secours_delai = delai
    _minuteur_secours = threading.Timer(delai, _minuteur_secours_expire)
    _minuteur_secours.daemon = True
    _minuteur_secours.start()
    return _minuteur_secours


def _armer_filet_secours_si_necessaire():
    """N'arme le filet de securite automatique QUE si un vrai probleme
    empeche le fonctionnement normal du kiosque -- pas comme limite de temps
    systematique. Deux cas reels couverts :
    - l'installation des hooks (thread dedie) n'a pas fini a temps (situation
      anormale, ex : thread bloque/plante) ;
    - le hook clavier de secours n'a pas pu s'installer (le combo manuel
      Ctrl+Alt+Shift+F12 ne pourra donc jamais se declencher).
    En usage normal (hook clavier operationnel), rien n'est arme : le
    kiosque reste ouvert indefiniment jusqu'au combo manuel ou a l'arret du
    process (watcher, reacteur debranche)."""
    if not _hooks_installes.wait(timeout=5):
        print("[KIOSK] ATTENTION : installation des hooks non confirmee apres 5s "
              "— activation du filet de securite (combo manuel potentiellement indisponible).")
        demarrer_minuteur_secours()
        return True
    if not _kb_hook_ok:
        print("[KIOSK] Filet de securite active : le hook clavier de secours n'a pas "
              "pu s'installer, le combo manuel Ctrl+Alt+Shift+F12 est inutilisable.")
        demarrer_minuteur_secours()
        return True
    return False


def bloquer_souris():
    global _souris_bloquee
    _souris_bloquee = True
    _secours_declenche.clear()
    print("[KIOSK] Souris bloquee (clavier libre). Combo de secours : Ctrl+Alt+Shift+F12.")
    _armer_filet_secours_si_necessaire()
    return _souris_bloquee


def debloquer_souris():
    """Debloque la souris SANS fermer le kiosque (contrairement a
    failsafe_handler, reserve au combo de secours) -- utilise quand un
    overlay de contenu (site genere, navigateur de fichiers) est affiche
    par-dessus l'ecran principal, pour permettre de cliquer/scroller dedans.
    Le retour a l'ecran principal (orbe) doit rappeler bloquer_souris()."""
    global _souris_bloquee
    _souris_bloquee = False
    print("[KIOSK] Souris debloquee (overlay de contenu affiche).")
    return _souris_bloquee


def failsafe_handler():
    """Combo de secours (Ctrl+Alt+Shift+F12) OU expiration du filet de
    securite automatique : debloque la souris, ferme la fenetre du kiosque,
    retour normal immediat. Idempotent (peut etre appele par les deux
    chemins sans double-execution)."""
    global _souris_bloquee, _fermeture_autorisee
    with _secours_lock:
        if _secours_declenche.is_set():
            return
        _secours_declenche.set()
    if _minuteur_secours is not None:
        _minuteur_secours.cancel()
    _souris_bloquee = False
    _fermeture_autorisee = True
    print("[KIOSK] Souris debloquee — fermeture du kiosque.")
    if _window is not None:
        try:
            _window.destroy()
        except Exception as e:
            print(f"[KIOSK] Erreur fermeture fenetre : {e}")


def _empecher_fermeture():
    """Bloque Alt+F4 / fermeture normale : seul un combo de secours peut fermer le kiosque."""
    return _fermeture_autorisee


# ==================== BASCULE BOOT -> INTERFACE JARVIS ====================

def _port_ouvert(port, timeout=0.3):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except (ConnectionRefusedError, OSError):
        return False


def _attendre_port(port, timeout):
    debut = time.time()
    while time.time() - debut < timeout:
        if _port_ouvert(port):
            return True
        time.sleep(0.3)
    return False


def _lancer_backend_et_basculer(window):
    """Demarre le backend main2.py dans un thread, attend que l'interface web
    soit prete, puis fait basculer la fenetre du sas de demarrage vers l'UI
    reelle (qui a sa propre sequence de boot animee, cf. #boot-overlay dans
    frontend/index.html — inutile de la dupliquer ici)."""
    os.environ["JARVIS_KIOSK_MODE"] = "1"

    def _run_backend():
        sys.path.insert(0, APP_DIR)
        import main2
        main2.main()

    threading.Thread(target=_run_backend, daemon=True).start()

    _attendre_port(5173, timeout=45) or _attendre_port(8080, timeout=5)

    url = FRONTEND_URL if _port_ouvert(5173) else FRONTEND_URL_FALLBACK
    try:
        window.load_url(url)
        print(f"[KIOSK] Interface JARVIS affichee ({url}).")
    except Exception as e:
        print(f"[KIOSK] Erreur bascule vers l'interface JARVIS : {e}")


# ==================== ENTREE PRINCIPALE ====================

def main():
    global _window

    if not _WEBVIEW_OK:
        print("[KIOSK] pywebview manquant. Installez-le : pip install pywebview")
        sys.exit(1)

    simulation = "--simuler-reacteur" in sys.argv or os.environ.get("JARVIS_KIOSK_SIMULATION") == "1"

    port_force = None
    if "--port" in sys.argv:
        try:
            port_force = sys.argv[sys.argv.index("--port") + 1]
        except IndexError:
            pass

    if simulation:
        print("=" * 70)
        print("[KIOSK] ***  MODE SIMULATION ACTIF — AUCUN MATERIEL REEL  ***")
        print("[KIOSK] ***  Reacteur non connecte : LISTEN/PROCESS/SPEAK ne seront PAS envoyes.  ***")
        print("[KIOSK] ***  Combo de sortie : Ctrl+Alt+Shift+F12  (+ filet auto {}s)  ***".format(DELAI_SECOURS_AUTO_SEC))
        print("[KIOSK] ***  on_top desactive en simulation (Gestionnaire des taches reste accessible).  ***")
        print("[KIOSK] ***  NE PAS LAISSER CE MODE ACTIF EN USAGE REEL — a des fins de TEST uniquement.  ***")
        print("=" * 70)
    else:
        ouvrir_serie(port_force)

    demarrer_hooks_secours()

    _window = webview.create_window(
        title="J.A.R.V.I.S [SIMULATION]" if simulation else "J.A.R.V.I.S",
        url=BOOT_HTML,
        fullscreen=True,
        frameless=True,
        # on_top uniquement en mode kiosque reel : en simulation, on le
        # desactive expres pour garder le Gestionnaire des taches accessible
        # (Ctrl+Shift+Echap) en filet de secours manuel pendant les tests.
        on_top=not simulation,
        easy_drag=False,
        background_color="#04070a",
    )
    _window.events.closing += _empecher_fermeture

    def _on_closed():
        global _souris_bloquee
        fermer_serie()
        _souris_bloquee = False

    _window.events.closed += _on_closed

    bloquer_souris()

    webview.start(_lancer_backend_et_basculer, _window, private_mode=False)

    fermer_serie()


if __name__ == "__main__":
    main()
