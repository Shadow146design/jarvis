# -*- coding: utf-8 -*-
"""
Supervision de JARVIS en direct.

Suit, pendant que JARVIS tourne :
  - les clients connectes au serveur WebSocket (interface web, mobile) : type,
    adresse IP, heure de connexion, inactivite ;
  - l'etat courant (veille / ecoute / reflexion / parle) ;
  - la derniere commande recue et le nombre total de commandes ;
  - la duree de fonctionnement (uptime).

Ces informations sont ecrites dans `jarvis_status.json` (a cote de main2.py et,
si possible, dans le dossier du launcher) pour que le JARVIS Launcher les
affiche dans son onglet "Supervision" : on voit ainsi qui se connecte a JARVIS
et ce qu'il fait, et pas seulement "allume / eteint".

Uniquement la bibliotheque standard. Toutes les ecritures sont silencieuses en
cas d'erreur : ce module ne doit jamais faire planter JARVIS.
"""

import atexit
import json
import os
import threading
import time

_DIR = os.path.dirname(os.path.abspath(__file__))
_LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
# Emplacements d'ecriture : dossier JARVIS + dossier partage du launcher.
_PATHS = [os.path.join(_DIR, "jarvis_status.json"),
          os.path.join(_LOCALAPPDATA, "JARVIS_Launcher", "jarvis_status.json")]

_lock = threading.RLock()
_clients = {}   # id -> {"type", "ip", "since", "last"}
_info = {"started_at": time.time(), "pid": os.getpid(), "state": "veille",
         "last_command": None, "last_command_at": None, "commands_count": 0}
_started = False


def _snapshot():
    now = time.time()
    clients = []
    for cid, c in _clients.items():
        clients.append({"id": cid, "type": c["type"], "ip": c.get("ip", ""),
                        "since": c["since"], "idle_s": int(now - c["last"])})
    clients.sort(key=lambda c: c["since"])
    return {
        "running": True,
        "pid": _info["pid"],
        "started_at": _info["started_at"],
        "uptime_s": int(now - _info["started_at"]),
        "state": _info["state"],
        "last_command": _info["last_command"],
        "last_command_at": _info["last_command_at"],
        "commands_count": _info["commands_count"],
        "clients": clients,
        "clients_count": len(clients),
        "web_count": sum(1 for c in clients if c["type"] == "web"),
        "mobile_count": sum(1 for c in clients if c["type"] == "mobile"),
        "updated_at": now,
    }


def _write():
    try:
        data = json.dumps(_snapshot(), ensure_ascii=False)
    except Exception:
        return
    for path in _PATHS:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(tmp, path)
        except Exception:
            pass


# ---- API appelee par main2.py (chaque appel est protege chez l'appelant) ----

def client_connect(cid, ctype="web", ip=""):
    with _lock:
        _clients[cid] = {"type": ctype or "web", "ip": ip or "", "since": time.time(), "last": time.time()}
    _write()


def client_set_type(cid, ctype):
    with _lock:
        if cid in _clients and ctype:
            _clients[cid]["type"] = ctype
            _clients[cid]["last"] = time.time()
    _write()


def client_touch(cid):
    with _lock:
        if cid in _clients:
            _clients[cid]["last"] = time.time()


def client_disconnect(cid):
    with _lock:
        _clients.pop(cid, None)
    _write()


def set_state(state):
    with _lock:
        _info["state"] = state or "veille"
    _write()


def record_command(texte, source="voix"):
    with _lock:
        _info["last_command"] = (texte or "").strip()[:200]
        _info["last_command_at"] = time.time()
        _info["commands_count"] += 1
    _write()


def mark_stopped():
    for path in _PATHS:
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    d = json.load(f)
                d["running"] = False
                d["clients"] = []
                d["clients_count"] = 0
                d["updated_at"] = time.time()
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(d, f, ensure_ascii=False)
        except Exception:
            pass


def _refresh_loop():
    while True:
        time.sleep(4)
        _write()  # rafraichit uptime / inactivite meme sans evenement


def start():
    """A appeler une fois au demarrage du serveur JARVIS."""
    global _started
    with _lock:
        if _started:
            return
        _started = True
        _info["started_at"] = time.time()
    _write()
    threading.Thread(target=_refresh_loop, daemon=True).start()
    atexit.register(mark_stopped)


if __name__ == "__main__":  # petit test manuel
    start()
    client_connect(1, "web", "127.0.0.1")
    client_connect(2, "mobile", "192.168.1.50")
    set_state("ecoute")
    record_command("quelle heure est-il", "voix")
    print(json.dumps(_snapshot(), indent=2, ensure_ascii=False))
