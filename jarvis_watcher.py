"""
J.A.R.V.I.S — Watcher du reacteur Arc physique
Tourne en fond au demarrage de Windows, surveille les ports USB, et lance
le mode kiosque (jarvis_kiosk.py) des que le reacteur (RP2040) est branche.
Le ferme automatiquement quand le reacteur est debranche.

Declencheur temporaire (avant reacteur physique) : en plus du reacteur reel,
la presence d'une cle USB precise (identifiee par son numero de serie de
volume, cf. CLE_USB_DECLENCHEUR_SERIAL plus bas) declenche aussi le mode
kiosque REEL (pas de simulation, on_top actif comme en usage final -- seule
la liaison serie avec le reacteur est absente/degradee). Remplacable par le
reacteur physique sans toucher au code : les deux declencheurs sont verifies
en parallele, il suffit de brancher le reacteur a la place de la cle.

Usage :
    python jarvis_watcher.py                     -> lance la surveillance
    python jarvis_watcher.py --install-startup    -> ajoute au demarrage Windows
    python jarvis_watcher.py --uninstall-startup  -> retire du demarrage Windows
    python jarvis_watcher.py --simuler-reacteur   -> lance directement le kiosque
                                                      SANS attendre de reacteur USB
                                                      (ou variable d'environnement
                                                      JARVIS_SIMULATE_REACTOR=1).
                                                      A UTILISER UNIQUEMENT POUR TESTER
                                                      le comportement du kiosque
                                                      (boot, BlockInput, combo d'urgence
                                                      Ctrl+Alt+Shift+F12) avant d'avoir
                                                      le materiel — ne pas laisser actif
                                                      en usage reel.
"""

import os
import sys
import time
import string
import ctypes
import subprocess

APP_DIR = os.path.dirname(os.path.abspath(__file__))
KIOSK_SCRIPT = os.path.join(APP_DIR, "jarvis_kiosk.py")

_venv_pythonw = os.path.join(APP_DIR, "venv", "Scripts", "pythonw.exe")
_venv_python = os.path.join(APP_DIR, "venv", "Scripts", "python.exe")
if os.path.exists(_venv_pythonw):
    PYTHON_EXE = _venv_pythonw
elif os.path.exists(_venv_python):
    PYTHON_EXE = _venv_python
else:
    PYTHON_EXE = sys.executable

PID_FILE = os.path.join(APP_DIR, ".jarvis_kiosk.pid")
POLL_INTERVAL = 2.0  # secondes

# VID/PID du firmware RP2040 du reacteur -- A DEFINIR une fois le firmware
# flashe (branchez le reacteur puis `python -m serial.tools.list_ports -v`
# pour lire son VID/PID reel).
REACTOR_VID = 0x2E8A
REACTOR_PID = 0x000A

try:
    from serial.tools import list_ports
except ImportError:
    print("[WATCHER] pyserial manquant. Installez-le : pip install pyserial")
    sys.exit(1)

try:
    import psutil
    _PSUTIL_OK = True
except ImportError:
    _PSUTIL_OK = False


def detecter_reacteur():
    for port in list_ports.comports():
        if port.vid == REACTOR_VID and port.pid == REACTOR_PID:
            return port.device
    return None


# Numero de serie de volume de la cle USB "lenovo" (lecteur D: au moment du
# reglage) -- declencheur TEMPORAIRE en attendant le reacteur physique Arc.
# Pour le relever sur une autre cle : `vol X:` dans une invite de commandes,
# ou Get-Volume en PowerShell (champ VolumeSerialNumber, format hexadecimal).
CLE_USB_DECLENCHEUR_SERIAL = 0x6A5F5442


def _serial_volume(lettre_racine: str):
    """Retourne le numero de serie (int) du volume monte sur cette racine
    (ex: "D:\\"), ou None si le lecteur n'existe pas / erreur."""
    vol_name_buf = ctypes.create_unicode_buffer(261)
    fs_name_buf = ctypes.create_unicode_buffer(261)
    serial_num = ctypes.c_uint(0)
    max_len = ctypes.c_uint(0)
    flags = ctypes.c_uint(0)
    try:
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(lettre_racine),
            vol_name_buf, ctypes.sizeof(vol_name_buf),
            ctypes.byref(serial_num),
            ctypes.byref(max_len),
            ctypes.byref(flags),
            fs_name_buf, ctypes.sizeof(fs_name_buf),
        )
    except Exception:
        return None
    return serial_num.value if ok else None


def detecter_cle_usb_declencheur():
    """Cherche, sur toutes les lettres de lecteur, un volume dont le numero de
    serie correspond a la cle USB declencheuse temporaire. Retourne True si
    trouvee, sinon False."""
    for lettre in string.ascii_uppercase:
        racine = f"{lettre}:\\"
        if not os.path.exists(racine):
            continue
        if _serial_volume(racine) == CLE_USB_DECLENCHEUR_SERIAL:
            return True
    return False


def _lire_pid_sauvegarde():
    if not os.path.exists(PID_FILE):
        return None
    try:
        with open(PID_FILE, "r") as f:
            return int(f.read().strip())
    except Exception:
        return None


def kiosk_deja_lance():
    pid = _lire_pid_sauvegarde()
    if pid is None:
        return False
    if _PSUTIL_OK:
        return psutil.pid_exists(pid)
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True, text=True, timeout=5
        )
        return str(pid) in out.stdout
    except Exception:
        return False


def lancer_kiosk(port, simulation=False):
    env = os.environ.copy()
    if simulation:
        env["JARVIS_KIOSK_SIMULATION"] = "1"
        cmd = [PYTHON_EXE, KIOSK_SCRIPT, "--simuler-reacteur"]
        print("[WATCHER] Lancement du kiosque en MODE SIMULATION (aucun port reel).")
    elif port:
        cmd = [PYTHON_EXE, KIOSK_SCRIPT, "--port", port]
        print(f"[WATCHER] Reacteur detecte sur {port} — lancement du mode kiosque (vrai mode).")
    else:
        # Declencheur present (cle USB temporaire) mais pas de port serie reel :
        # vrai mode kiosque quand meme (on_top actif, pas de flag simulation) --
        # jarvis_kiosk.py degrade proprement l'absence de liaison serie (pas
        # d'etats LISTEN/PROCESS/SPEAK envoyes, sans planter).
        cmd = [PYTHON_EXE, KIOSK_SCRIPT]
        print("[WATCHER] Déclencheur détecté (cle USB temporaire, pas de reacteur reel) "
              "— lancement du mode kiosque REEL (mode degrade, sans liaison serie).")

    proc = subprocess.Popen(cmd, cwd=APP_DIR, env=env)
    try:
        with open(PID_FILE, "w") as f:
            f.write(str(proc.pid))
    except Exception as e:
        print(f"[WATCHER] Impossible d'ecrire le fichier PID : {e}")


def arreter_kiosk():
    pid = _lire_pid_sauvegarde()
    if pid is None:
        return
    print("[WATCHER] Reacteur debranche — fermeture du mode kiosque.")
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
    try:
        os.remove(PID_FILE)
    except Exception:
        pass


def installer_demarrage():
    """Ajoute le watcher au demarrage de Windows (cle Run du registre, utilisateur courant)."""
    import winreg
    exe = PYTHON_EXE.replace("python.exe", "pythonw.exe")
    if not os.path.exists(exe):
        exe = PYTHON_EXE
    cmd = f'"{exe}" "{os.path.abspath(__file__)}"'
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                          0, winreg.KEY_SET_VALUE)
    winreg.SetValueEx(key, "JarvisReactorWatcher", 0, winreg.REG_SZ, cmd)
    winreg.CloseKey(key)
    print("[WATCHER] Ajoute au demarrage de Windows (HKCU\\...\\Run\\JarvisReactorWatcher).")


def desinstaller_demarrage():
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                              0, winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, "JarvisReactorWatcher")
        winreg.CloseKey(key)
        print("[WATCHER] Retire du demarrage de Windows.")
    except FileNotFoundError:
        print("[WATCHER] N'etait pas enregistre au demarrage.")


def boucle():
    print("[WATCHER] Surveillance : reacteur Arc (port serie) ou cle USB "
          "declencheuse temporaire...")
    present = False
    while True:
        port = detecter_reacteur()
        # La cle USB n'est verifiee que si le vrai reacteur n'est pas la --
        # inutile de scanner tous les lecteurs quand le reacteur reel repond deja.
        cle_usb_active = False if port else detecter_cle_usb_declencheur()
        declencheur_actif = bool(port or cle_usb_active)

        if declencheur_actif and not present:
            present = True
            if not kiosk_deja_lance():
                lancer_kiosk(port)  # port=None -> declenche par la cle USB uniquement
            else:
                print("[WATCHER] Kiosque deja lance, on ignore.")
        elif not declencheur_actif and present:
            present = False
            arreter_kiosk()
        time.sleep(POLL_INTERVAL)


def _mode_simulation_actif():
    return "--simuler-reacteur" in sys.argv or os.environ.get("JARVIS_SIMULATE_REACTOR") == "1"


if __name__ == "__main__":
    if "--install-startup" in sys.argv:
        installer_demarrage()
    elif "--uninstall-startup" in sys.argv:
        desinstaller_demarrage()
    elif _mode_simulation_actif():
        print("=" * 70)
        print("[WATCHER] ***  MODE SIMULATION — AUCUN RÉACTEUR PHYSIQUE REQUIS  ***")
        print("[WATCHER] ***  Lancement direct du kiosque, à des fins de TEST uniquement.  ***")
        print("[WATCHER] ***  Combo de sortie du kiosque : Ctrl+Alt+Shift+F12  ***")
        print("[WATCHER] ***  NE PAS LAISSER CE MODE ACTIF EN USAGE RÉEL.  ***")
        print("=" * 70)
        if kiosk_deja_lance():
            print("[WATCHER] Kiosque déjà lancé, on ignore.")
        else:
            lancer_kiosk(port=None, simulation=True)
    else:
        try:
            boucle()
        except KeyboardInterrupt:
            print("\n[WATCHER] Arret manuel.")
