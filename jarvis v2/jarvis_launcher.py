"""
JARVIS — Lanceur avec mise à jour automatique.

Lancé par DEMARRER_JARVIS.bat :
  1. vérifie s'il existe une nouvelle version publiée par l'admin ;
  2. si oui, la télécharge et l'installe (les réglages et clés API sont conservés) ;
  3. démarre JARVIS (main2.py).
Si JARVIS demande à redémarrer pour installer une mise à jour (code de sortie 42),
le lanceur recommence à l'étape 1.

Options :
  --wait-pid PID   attend la fin de ce processus avant de commencer
                   (utilisé quand une ancienne version sans lanceur se met à jour)
"""
import os
import subprocess
import sys
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CODE_REDEMARRAGE_MAJ = 42


def _attendre_processus(pid: int, delai_max: float = 60) -> None:
    try:
        import psutil
    except ImportError:
        time.sleep(5)
        return
    fin = time.time() + delai_max
    while time.time() < fin and psutil.pid_exists(pid):
        time.sleep(0.5)
    time.sleep(1.5)  # laisser Windows libérer les ports et fichiers


def _verifier_et_installer() -> None:
    try:
        import jarvis_updater as upd
    except Exception as e:
        print(f"[MAJ] Module de mise à jour indisponible : {e}")
        return
    if not upd.lire_depot(APP_DIR):
        return  # aucun serveur de mise à jour configuré
    print(f"[MAJ] Version installée : {upd.lire_version(APP_DIR)} — recherche de mises à jour…")
    try:
        info = upd.maj_disponible(APP_DIR)
    except Exception as e:
        print(f"[MAJ] Impossible de vérifier (pas d'Internet ?) : {e}")
        return
    if not info:
        print("[MAJ] JARVIS est à jour.")
        return
    print()
    print("=" * 62)
    print(f"   NOUVELLE VERSION DE JARVIS : {info['version']}")
    if info.get("changelog"):
        for ligne in info["changelog"].splitlines()[:12]:
            print(f"   {ligne}")
    print("=" * 62)
    ok = upd.appliquer(info, APP_DIR, log=lambda m: print(f"[MAJ] {m}"))
    if not ok:
        print("[MAJ] JARVIS démarre avec la version actuelle.")
    print()


def main() -> int:
    os.chdir(APP_DIR)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if "--wait-pid" in sys.argv:
        try:
            pid = int(sys.argv[sys.argv.index("--wait-pid") + 1])
            print("[MAJ] Fermeture de JARVIS avant la mise à jour…")
            _attendre_processus(pid)
        except (ValueError, IndexError):
            pass

    env = dict(os.environ, JARVIS_LAUNCHER="1")
    while True:
        _verifier_et_installer()
        code = subprocess.call([sys.executable, os.path.join(APP_DIR, "main2.py")], cwd=APP_DIR, env=env)
        if code != CODE_REDEMARRAGE_MAJ:
            return code
        print("\n[MAJ] Redémarrage de JARVIS pour installer la mise à jour…\n")
        time.sleep(2)


if __name__ == "__main__":
    sys.exit(main())
