"""
Test d'isolation du combo de secours (Ctrl+Alt+Shift+F12) et du filet de
securite automatique de jarvis_kiosk.py -- SANS bloquer la souris ni ouvrir
de fenetre webview. A lancer AVANT tout nouveau test avec blocage reel :

    python test_combo_secours.py

Simule l'appui des 4 touches via SendInput (evenements clavier reels au
niveau OS, donc traverse vraiment le hook WH_KEYBOARD_LL) et verifie que
failsafe_handler() se declenche. Verifie aussi que : (1) en usage normal
(hook clavier operationnel), le kiosque reste ouvert plus de 20s SANS que
le filet automatique ne se declenche a tort ; (2) le filet automatique ne
s'arme et ne se declenche que quand un vrai probleme est simule (hook
clavier en panne), avec un delai raccourci pour ne pas attendre 20s reelles
dans ce cas-la.
"""

import ctypes
import sys
import time
from ctypes import wintypes

import jarvis_kiosk as kiosk

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002

PUL = ctypes.POINTER(ctypes.c_ulong)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", PUL),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", PUL),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    # Les 3 membres reels de l'union Win32 (ki/mi/hi) doivent TOUS etre
    # declares : Windows valide que cbSize (= sizeof(INPUT)) correspond
    # exactement a la vraie taille de la structure INPUT et REJETTE l'appel
    # sinon ("If cbSize is not the size of an INPUT structure, the function
    # fails" -- doc MSDN). Avec seulement "ki" declare, sizeof(INPUT) valait
    # 32 au lieu des 40 attendus sur x64 -- SendInput echouait donc a
    # CHAQUE appel, silencieusement (retour 0), meme avec des VK valides.
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]


# use_last_error=True : necessaire pour que ctypes.get_last_error() reflete
# le vrai code d'erreur Win32 (sans ce flag, ctypes.windll.user32 ne
# preserve pas fiablement la valeur de GetLastError() entre l'appel echoue
# et sa lecture cote Python).
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SendInput.restype = wintypes.UINT
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]


def _envoyer_touche(vk, appuyer):
    extra = ctypes.pointer(ctypes.c_ulong(0))
    flags = 0 if appuyer else KEYEVENTF_KEYUP
    ki = KEYBDINPUT(vk, 0, flags, 0, extra)
    inp = INPUT(INPUT_KEYBOARD, _INPUTUNION(ki=ki))
    ctypes.set_last_error(0)
    envoyes = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))
    if envoyes != 1:
        err = ctypes.get_last_error()
        raise OSError(f"SendInput a echoue pour vk={vk:#x} appuyer={appuyer} (GetLastError={err})")


def _relacher_tout():
    for vk in (kiosk.VK_F12, kiosk.VK_SHIFT, kiosk.VK_MENU, kiosk.VK_CONTROL):
        _envoyer_touche(vk, appuyer=False)
    time.sleep(0.05)


def test_combo_simule_declenche_failsafe():
    print("[TEST] 1/4 -- Combo Ctrl+Alt+Shift+F12 simule via SendInput...")
    kiosk._window = None
    kiosk._fermeture_autorisee = False
    kiosk._secours_declenche.clear()
    kiosk.demarrer_hooks_secours()
    time.sleep(0.3)  # laisser le thread hook installer les hooks + demarrer sa boucle GetMessage

    try:
        _envoyer_touche(kiosk.VK_CONTROL, True)
        _envoyer_touche(kiosk.VK_MENU, True)
        _envoyer_touche(kiosk.VK_SHIFT, True)
        _envoyer_touche(kiosk.VK_F12, True)

        delai_max = 2.0
        debut = time.time()
        while time.time() - debut < delai_max and not kiosk._secours_declenche.is_set():
            time.sleep(0.05)
    finally:
        _relacher_tout()

    assert kiosk._secours_declenche.is_set(), (
        "ECHEC : le combo simule n'a PAS declenche failsafe_handler() -- "
        "la detection est encore cassee."
    )
    assert kiosk._fermeture_autorisee is True
    assert kiosk._souris_bloquee is False
    print("[TEST] 1/4 OK -- failsafe_handler() declenche par le combo simule.")


def test_touche_isolee_ne_declenche_rien():
    print("[TEST] 2/4 -- F12 seul (sans Ctrl+Alt+Shift) ne doit RIEN declencher...")
    kiosk._fermeture_autorisee = False
    kiosk._secours_declenche.clear()
    kiosk._souris_bloquee = True  # simule un etat "bloque" sans relancer le minuteur

    try:
        _envoyer_touche(kiosk.VK_F12, True)
        time.sleep(0.3)
    finally:
        _relacher_tout()

    assert not kiosk._secours_declenche.is_set(), (
        "ECHEC : F12 seul a declenche le combo de secours (faux positif)."
    )
    print("[TEST] 2/4 OK -- pas de faux positif sur F12 seul.")
    kiosk._souris_bloquee = False


def test_usage_normal_pas_de_declenchement_auto():
    print("[TEST] 3/4 -- Usage normal (hooks OK) : le filet automatique ne doit "
          "PAS se declencher, meme apres plus de 20s...")
    kiosk._fermeture_autorisee = False
    kiosk._secours_declenche.clear()
    kiosk._minuteur_secours = None

    # Reproduit l'etat "hooks installes avec succes" tel qu'obtenu par
    # demarrer_hooks_secours() en usage reel (deja demarres par le test 1,
    # donc _hooks_installes est deja signale et _kb_hook_ok est True).
    assert kiosk._hooks_installes.is_set(), (
        "Precondition invalide : les hooks ne sont pas encore installes "
        "(test 1 doit tourner avant celui-ci)."
    )
    assert kiosk._kb_hook_ok, (
        "Precondition invalide : le hook clavier de secours n'a pas pu "
        "s'installer -- ce test verifie le cas nominal (hook OK)."
    )

    arme = kiosk._armer_filet_secours_si_necessaire()
    assert arme is False, (
        "ECHEC : le filet de securite a ete arme alors que tout fonctionne "
        "normalement (hook clavier operationnel) -- il ne doit servir que de "
        "secours, pas de limite de temps systematique."
    )
    assert kiosk._minuteur_secours is None, (
        "ECHEC : un minuteur a ete demarre alors qu'aucun probleme reel n'a "
        "ete detecte."
    )

    delai_observation = kiosk.DELAI_SECOURS_AUTO_SEC + 5
    print(f"[TEST]      Attente de {delai_observation}s (> {kiosk.DELAI_SECOURS_AUTO_SEC}s) "
          "sans qu'aucun filet ne se declenche a tort...")
    debut = time.time()
    while time.time() - debut < delai_observation:
        assert not kiosk._secours_declenche.is_set(), (
            f"ECHEC : le filet de securite s'est declenche a tort apres "
            f"{time.time() - debut:.1f}s en usage normal, sans aucun probleme "
            f"reel ni combo manuel."
        )
        time.sleep(0.5)

    print(f"[TEST] 3/4 OK -- kiosque reste ouvert {delai_observation}s en usage normal, "
          "aucun filet declenche a tort.")


def test_filet_securite_automatique():
    print("[TEST] 4/4 -- Filet de securite automatique quand un vrai probleme est "
          "detecte (hook clavier en panne simule, delai raccourci a 1s)...")
    kiosk._window = None
    kiosk._fermeture_autorisee = False
    kiosk._secours_declenche.clear()

    # Simule le seul vrai cas d'usage du filet : le hook clavier de secours
    # n'a pas pu s'installer, le combo manuel est donc inutilisable.
    kb_hook_ok_original = kiosk._kb_hook_ok
    kiosk._kb_hook_ok = False
    try:
        kiosk.demarrer_minuteur_secours(delai=1)

        debut = time.time()
        while time.time() - debut < 3.0 and not kiosk._secours_declenche.is_set():
            time.sleep(0.05)

        assert kiosk._secours_declenche.is_set(), (
            "ECHEC : le filet de securite automatique ne s'est PAS declenche "
            "alors qu'un vrai probleme (hook clavier en panne) etait present."
        )
        assert kiosk._fermeture_autorisee is True
        print("[TEST] 4/4 OK -- filet de securite automatique declenche sans touche, "
              f"apres ~{time.time() - debut:.2f}s (delai configure : 1s), "
              "uniquement parce qu'un vrai probleme etait simule.")
    finally:
        kiosk._kb_hook_ok = kb_hook_ok_original


if __name__ == "__main__":
    if sys.platform != "win32":
        print("Ce test necessite Windows (SendInput / SetWindowsHookEx).")
        sys.exit(1)

    test_combo_simule_declenche_failsafe()
    test_touche_isolee_ne_declenche_rien()
    test_usage_normal_pas_de_declenchement_auto()
    test_filet_securite_automatique()

    print("\n[TEST] TOUS LES TESTS D'ISOLATION SONT PASSES.")
    print("[TEST] Le combo de secours fonctionne, le kiosque reste ouvert "
          "indefiniment en usage normal, et le filet automatique ne sert que "
          "de secours en cas de vrai probleme -- le tout sans blocage reel de "
          "souris ni fenetre kiosque.")
