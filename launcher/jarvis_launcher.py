# -*- coding: utf-8 -*-
"""
J.A.R.V.I.S Launcher — installe, verifie, repare et met a jour JARVIS
depuis les "Releases" GitHub, avec un panneau Administrateur pour publier
des mises a jour sans toucher a git.

Principe :
  * Une version = une Release GitHub (tag vX.Y) pointant sur un commit.
  * Le launcher lit la liste des fichiers du tag (API git/trees) : chaque
    fichier a une empreinte git SHA-1. "Verifier et reparer" compare chaque
    fichier local : absent -> telecharge, different -> sauvegarde + reecrit.
  * Les fichiers personnels (.env, jarvis_config.json, conversations...) ne
    sont jamais ecrases.
  * Panneau Admin (jeton GitHub avec droit d'ecriture) : deposer des fichiers,
    remplir le rapport, publier. Toutes les versions restent disponibles :
    on peut retirer une version ratee ou republier une ancienne version.

Interface : pywebview (HTML/CSS dans launcher/ui). Mode texte : --verifier
"""

import base64
import ctypes
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

LAUNCHER_VERSION = "2.2.0"
DEFAULT_REPO = "Shadow146design/jarvis"
LAUNCHER_ASSET = "JARVIS_Launcher.exe"
RULES_FILE = ".jarvis-launcher.json"
STATE_FILE = ".jarvis_launcher_state.json"
BACKUP_DIR = ".launcher_backup"
REPORTS_DIR = "rapports"
RETIRED_MARK = "<!-- jarvis:retiree -->"
MAX_BACKUPS = 5
FLEET_PORT = 8777
DEFAULT_FLEET_URL = f"http://127.0.0.1:{FLEET_PORT}"

LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
CONFIG_DIR = os.path.join(LOCALAPPDATA, "JARVIS_Launcher")
CONFIG_PATH = os.path.join(CONFIG_DIR, "launcher_config.json")
DEFAULT_INSTALL_DIR = os.path.join(LOCALAPPDATA, "Programs", "JARVIS")
WORKSPACE_ROOT = os.path.join(os.path.expanduser("~"), "Documents", "JARVIS_Admin")

# Jamais envoyes aux postes des collegues.
DEFAULT_EXCLUDE = ["Output/*", ".github/*", "launcher/*", REPORTS_DIR + "/*",
                   "*.pyc", "__pycache__/*"]
# Fichiers personnels : jamais ecrases, seulement recrees s'ils manquent.
DEFAULT_KEEP_LOCAL = [
    ".env", "jarvis_config.json", "jarvis_conversations.json", "jarvis_memoire.json",
    "jarvis_tts_quota.json", "site_gen_historique.json", "domotique_data.json",
    "credentials.json", "token.json", "*.pickle", "ObsidianVault/*", "venv/*",
    "logs/*", "frontend/node_modules/*", "DEMARRER_JARVIS.bat", "jarvis_status.json",
]
# Jamais publies par le panneau admin (donnees personnelles / secrets).
NEVER_PUBLISH = [
    ".env", "jarvis_config.json", "jarvis_conversations.json", "jarvis_memoire.json",
    "jarvis_tts_quota.json", "site_gen_historique.json", "credentials.json",
    "token.json", "*.pickle", "*.token.json", STATE_FILE, "jarvis_status.json",
]
SKIP_DIRS = {"venv", ".venv", "node_modules", "__pycache__", ".git", BACKUP_DIR, "logs",
             "ObsidianVault", "Output", ".build_venv", "build", "dist", ".idea", ".vscode"}
SECRET_PATTERNS = [
    (r"AIza[0-9A-Za-z_\-]{35}", "cle Google"),
    (r"\bsk-[A-Za-z0-9_\-]{20,}", "cle OpenAI"),
    (r"\bgsk_[A-Za-z0-9]{20,}", "cle Groq"),
    (r"\bghp_[A-Za-z0-9]{36}", "jeton GitHub"),
    (r"github_pat_[A-Za-z0-9_]{40,}", "jeton GitHub"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "cle privee"),
]

CREATE_NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ----------------------------------------------------------------------------
# Utilitaires
# ----------------------------------------------------------------------------

def resource_path(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for root in (base, os.path.join(base, "..")):
        cand = os.path.join(root, *parts)
        if os.path.exists(cand):
            return os.path.abspath(cand)
    return None


def git_blob_sha1(path):
    size = os.path.getsize(path)
    h = hashlib.sha1(b"blob %d\0" % size)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def git_blob_sha1_bytes(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def version_key(tag):
    t = (tag or "").lstrip("vV").split("-")[0]
    return tuple(int("".join(c for c in p if c.isdigit()) or 0) for p in t.split("."))


def match_any(path, patterns):
    """Motif avec '/' : compare au chemin complet. Sans '/' : compare au nom du fichier."""
    name = path.rsplit("/", 1)[-1]
    for p in patterns:
        if "/" in p:
            if fnmatch.fnmatch(path, p):
                return True
        elif fnmatch.fnmatch(name, p):
            return True
    return False


def safe_join(root, rel):
    rel = rel.replace("\\", "/")
    if not rel or rel.startswith("/") or ":" in rel or any(p in ("..", "") for p in rel.split("/")):
        raise ValueError(f"Chemin refuse : {rel}")
    full = os.path.abspath(os.path.join(root, *rel.split("/")))
    root_abs = os.path.abspath(root)
    if os.path.commonpath([full, root_abs]) != root_abs:
        raise ValueError(f"Chemin refuse : {rel}")
    return full


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def is_retired(rel):
    return RETIRED_MARK in (rel.get("body") or "")


def strip_marks(body):
    return (body or "").replace(RETIRED_MARK, "").strip()


# --- Chiffrement du jeton admin (Windows DPAPI : lisible seulement par cet utilisateur) ---

class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, protect):
    if os.name != "nt":
        return data
    buf = ctypes.create_string_buffer(data, len(data))
    inp = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _DataBlob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI a echoue")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def protect_secret(s):
    return base64.b64encode(_dpapi(s.encode("utf-8"), True)).decode() if s else ""


def unprotect_secret(s):
    try:
        return _dpapi(base64.b64decode(s), False).decode("utf-8") if s else ""
    except Exception:
        return ""


# ----------------------------------------------------------------------------
# Acces GitHub
# ----------------------------------------------------------------------------

class GitHubError(RuntimeError):
    pass


class GitHub:
    def __init__(self, repo, token=""):
        self.repo = repo.strip().strip("/")
        self.token = (token or "").strip()

    def _req(self, method, url, payload=None, accept="application/vnd.github+json", timeout=40):
        headers = {"User-Agent": "JARVIS-Launcher/" + LAUNCHER_VERSION, "Accept": accept}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        last = None
        for attempt in range(3 if method == "GET" else 1):
            try:
                req = urllib.request.Request(url, data=data, method=method, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "ignore")
                if e.code == 403 and "rate limit" in body.lower():
                    raise GitHubError("Limite de requetes GitHub atteinte (60/heure sans jeton). "
                                      "Reessayez plus tard ou ajoutez un jeton dans Parametres.")
                if e.code == 401:
                    raise GitHubError("Jeton GitHub invalide ou expire.")
                if e.code < 500:
                    try:
                        msg = json.loads(body).get("message", body)
                    except ValueError:
                        msg = body
                    raise GitHubError(f"GitHub {e.code} : {msg}")
                last = e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last = e
            time.sleep(1.5 * (attempt + 1))
        raise GitHubError(f"Connexion impossible a GitHub : {last}")

    def api(self, path, method="GET", payload=None):
        url = path if path.startswith("https://") else f"https://api.github.com/repos/{self.repo}{path}"
        raw = self._req(method, url, payload)
        return json.loads(raw) if raw else {}

    # -- lecture -------------------------------------------------------------
    def releases(self, include_beta=False, include_hidden=False):
        rels = []
        for page in (1, 2, 3):
            chunk = self.api(f"/releases?per_page=100&page={page}")
            rels += chunk
            if len(chunk) < 100:
                break
        if not include_hidden:
            rels = [r for r in rels if not r.get("draft") and not is_retired(r)]
        if not include_beta:
            rels = [r for r in rels if not r.get("prerelease")]
        rels.sort(key=lambda r: (version_key(r["tag_name"]), r.get("published_at") or r.get("created_at") or ""),
                  reverse=True)
        return rels

    def tree(self, ref):
        data = self.api(f"/git/trees/{urllib.parse.quote(ref, safe='')}?recursive=1")
        if data.get("truncated"):
            raise GitHubError("Liste des fichiers tronquee par GitHub (depot trop grand).")
        return {t["path"]: {"sha": t["sha"], "size": t.get("size", 0), "mode": t.get("mode", "100644")}
                for t in data["tree"] if t["type"] == "blob"}

    def raw(self, ref, path):
        q = "/".join(urllib.parse.quote(p) for p in path.split("/"))
        return self._req("GET", f"https://raw.githubusercontent.com/{self.repo}/"
                                f"{urllib.parse.quote(ref, safe='')}/{q}", accept="*/*", timeout=120)

    def rules(self, ref):
        try:
            return json.loads(self.raw(ref, RULES_FILE).decode("utf-8"))
        except Exception:
            return {}

    def download_asset(self, asset, dest, progress=None):
        if self.token:
            url, accept = asset["url"], "application/octet-stream"
        else:
            url, accept = asset["browser_download_url"], "*/*"
        headers = {"User-Agent": "JARVIS-Launcher/" + LAUNCHER_VERSION, "Accept": accept}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as r, \
                open(dest, "wb") as f:
            total, done = int(r.headers.get("Content-Length") or asset.get("size") or 0), 0
            for chunk in iter(lambda: r.read(256 * 1024), b""):
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)

    # -- ecriture (admin) ------------------------------------------------------
    def me(self):
        return self.api("https://api.github.com/user")

    def repo_info(self):
        return self.api("")

    def commit_of_tag(self, tag):
        obj = self.api(f"/git/ref/tags/{urllib.parse.quote(tag, safe='')}")["object"]
        while obj["type"] == "tag":
            obj = self.api(f"/git/tags/{obj['sha']}")["object"]
        return obj["sha"]

    def tree_of_commit(self, sha):
        return self.api(f"/git/commits/{sha}")["tree"]["sha"]

    def branch_head(self, branch):
        return self.api(f"/git/ref/heads/{urllib.parse.quote(branch, safe='')}")["object"]["sha"]

    def create_blob(self, data):
        return self.api("/git/blobs", "POST", {"content": base64.b64encode(data).decode(),
                                               "encoding": "base64"})["sha"]

    def create_tree(self, base_tree, entries):
        payload = {"tree": entries}
        if base_tree:
            payload["base_tree"] = base_tree
        return self.api("/git/trees", "POST", payload)["sha"]

    def create_commit(self, message, tree, parents):
        return self.api("/git/commits", "POST", {"message": message, "tree": tree, "parents": parents})["sha"]

    def create_tag_ref(self, tag, sha):
        self.api("/git/refs", "POST", {"ref": f"refs/tags/{tag}", "sha": sha})

    def move_branch(self, branch, sha):
        self.api(f"/git/refs/heads/{urllib.parse.quote(branch, safe='')}", "PATCH", {"sha": sha, "force": False})

    def create_release(self, tag, name, body, prerelease):
        return self.api("/releases", "POST", {"tag_name": tag, "name": name, "body": body,
                                              "prerelease": prerelease, "draft": False})

    def update_release(self, rid, **fields):
        return self.api(f"/releases/{rid}", "PATCH", fields)


# ----------------------------------------------------------------------------
# Moteur : scan / reparation / mise a jour
# ----------------------------------------------------------------------------

class Engine:
    def __init__(self, gh, install_dir, log, progress):
        self.gh, self.dir, self.log, self.progress = gh, install_dir, log, progress

    def state_path(self):
        return os.path.join(self.dir, STATE_FILE)

    def state(self):
        return load_json(self.state_path(), {})

    def scan(self, ref, exclude=None):
        self.log(f"Recuperation de la liste des fichiers de {ref}...")
        rules = self.gh.rules(ref)
        if exclude is None:
            exclude = DEFAULT_EXCLUDE + rules.get("exclude", []) + [RULES_FILE]
        keep_local = DEFAULT_KEEP_LOCAL + rules.get("keep_local", [])
        tree = {p: v for p, v in self.gh.tree(ref).items() if not match_any(p, exclude)}

        missing, changed, ok, kept = [], [], [], []
        total = len(tree)
        self.log(f"Analyse de {total} fichiers dans {self.dir}")
        for i, (path, info) in enumerate(sorted(tree.items()), 1):
            self.progress(i, total, f"Analyse : {path}")
            full = safe_join(self.dir, path)
            if not os.path.isfile(full):
                missing.append(path)
            elif match_any(path, keep_local):
                kept.append(path)
            elif git_blob_sha1(full) != info["sha"]:
                changed.append(path)
            else:
                ok.append(path)

        old_files = self.state().get("files", {})
        obsolete = [p for p in old_files if p not in tree and not match_any(p, keep_local)
                    and os.path.isfile(safe_join(self.dir, p))]
        self.log(f"Resultat : {len(ok)} OK, {len(missing)} manquant(s), {len(changed)} endommage(s)/modifie(s), "
                 f"{len(kept)} personnel(s) conserve(s), {len(obsolete)} obsolete(s)")
        return {"ref": ref, "tree": tree, "missing": missing, "changed": changed,
                "ok": ok, "kept": kept, "obsolete": obsolete}

    def apply(self, plan, release_name="", post_install=True):
        ref, tree = plan["ref"], plan["tree"]
        todo = plan["missing"] + plan["changed"]
        os.makedirs(self.dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup_root = os.path.join(self.dir, BACKUP_DIR, stamp)
        errors = []

        def backup(path):
            dst = os.path.join(backup_root, *path.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(safe_join(self.dir, path), dst)

        def fetch(path):
            data = self.gh.raw(ref, path)
            if git_blob_sha1_bytes(data) != tree[path]["sha"]:
                raise GitHubError("empreinte invalide apres telechargement")
            return data

        if todo:
            self.log(f"Telechargement de {len(todo)} fichier(s)...")
        done = 0
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(fetch, p): p for p in todo}
            for fut in as_completed(futures):
                path = futures[fut]
                done += 1
                self.progress(done, len(todo), f"Telechargement : {path}")
                try:
                    data = fut.result()
                    full = safe_join(self.dir, path)
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    if os.path.exists(full):
                        backup(path)
                    tmp = full + ".launcher_new"
                    with open(tmp, "wb") as f:
                        f.write(data)
                    os.replace(tmp, full)
                    self.log(("  + ajoute   " if path in plan["missing"] else "  ~ repare   ") + path)
                except PermissionError:
                    errors.append(path)
                    self.log(f"  ! {path} : fichier verrouille (fermez JARVIS puis relancez)")
                except Exception as e:
                    errors.append(path)
                    self.log(f"  ! {path} : {e}")

        for path in plan["obsolete"]:
            try:
                backup(path)
                os.remove(safe_join(self.dir, path))
                self.log(f"  - supprime {path} (n'existe plus dans cette version)")
            except Exception as e:
                self.log(f"  ! suppression {path} : {e}")

        if os.path.isdir(backup_root):
            self.log(f"Anciennes copies sauvegardees dans {BACKUP_DIR}\\{stamp}")
        self._prune_backups()
        if errors:
            raise RuntimeError(f"{len(errors)} fichier(s) n'ont pas pu etre ecrits. "
                               "Fermez JARVIS et relancez la reparation.")
        self.save_state(ref, release_name, tree)
        if post_install:
            self._post_install(set(todo))

    def save_state(self, ref, name, tree):
        save_json(self.state_path(), {
            "version": ref, "name": name, "installed_at": time.strftime("%Y-%m-%d %H:%M"),
            "repo": self.gh.repo, "files": {p: v["sha"] for p, v in tree.items()},
        })

    def _prune_backups(self):
        root = os.path.join(self.dir, BACKUP_DIR)
        if os.path.isdir(root):
            for old in sorted(os.listdir(root))[:-MAX_BACKUPS]:
                shutil.rmtree(os.path.join(root, old), ignore_errors=True)

    def _run(self, cmd, cwd):
        self.log("> " + " ".join(cmd))
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             creationflags=CREATE_NO_WINDOW, text=True, errors="replace")
        for line in p.stdout:
            if line.strip():
                self.log("    " + line.rstrip())
        return p.wait()

    def _post_install(self, written):
        venv_py = os.path.join(self.dir, "venv", "Scripts", "python.exe")
        install_bat = os.path.join(self.dir, "install.bat")
        if not os.path.isfile(venv_py):
            if os.path.isfile(install_bat):
                self.log("Premiere installation : installation des dependances (install.bat)...")
                self.log("Une fenetre s'ouvre, laissez-la se terminer.")
                subprocess.run(["cmd", "/c", install_bat, "/auto"], cwd=self.dir,
                               creationflags=CREATE_NEW_CONSOLE)
            return
        if "requirements.txt" in written:
            self.log("requirements.txt a change : mise a jour des modules Python...")
            self._run([venv_py, "-m", "pip", "install", "-r", "requirements.txt",
                       "--disable-pip-version-check"], self.dir)
        if {"frontend/package.json", "frontend/package-lock.json"} & written:
            npm = shutil.which("npm") or shutil.which("npm.cmd")
            if npm:
                self.log("Interface web modifiee : npm install...")
                self._run([npm, "install"], os.path.join(self.dir, "frontend"))


# ----------------------------------------------------------------------------
# Publication (panneau admin)
# ----------------------------------------------------------------------------

def gitignore_patterns(text):
    pats = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "!")):
            pats.append(line.rstrip("/").lstrip("/"))
    return pats


def ignored_by(rel, pats):
    parts = rel.split("/")
    for p in pats:
        if "/" in p:
            if fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(rel, p + "/*"):
                return True
        elif any(fnmatch.fnmatch(part, p) for part in parts):
            return True
    return False


def find_secrets(data):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return []
    return sorted({label for pat, label in SECRET_PATTERNS if re.search(pat, text)})


def render_report(r, files, base, author, version):
    lines = [f"## {r['name']}", "",
             f"**Type :** {r.get('type') or 'Mise a jour'}  ",
             f"**Version :** {version} (basee sur {base})  ",
             f"**Publiee par :** {author}, le {time.strftime('%d/%m/%Y a %H:%M')}", ""]
    for key, title in (("changes", "Ce qui a change"), ("why", "Pourquoi"),
                       ("tests", "Tests effectues"), ("risks", "Risques / points d'attention")):
        if (r.get(key) or "").strip():
            lines += [f"### {title}", r[key].strip(), ""]
    if files:
        lines += ["### Fichiers", *files, ""]
    return "\n".join(lines)


class Publisher:
    def __init__(self, gh, log, progress):
        self.gh, self.log, self.progress = gh, log, progress

    def next_version(self):
        tags = [r["tag_name"] for r in self.gh.releases(True, True)]
        if not tags:
            return "v1.0"
        nums = list(version_key(max(tags, key=version_key))) or [1, 0]
        if len(nums) < 2:
            nums.append(0)
        nums[-1] += 1
        return "v" + ".".join(map(str, nums))

    def file_status(self, local, rel, tree):
        safe_join("C:/x", rel)
        if match_any(rel, NEVER_PUBLISH):
            return {"status": "bloque", "note": "fichier personnel : jamais publie"}
        sha = git_blob_sha1(local)
        if rel in tree and tree[rel]["sha"] == sha:
            return {"status": "identique"}
        if os.path.getsize(local) < 5 * 1024 * 1024:
            with open(local, "rb") as f:
                sec = find_secrets(f.read())
            if sec:
                return {"status": "bloque", "note": "contient un secret : " + ", ".join(sec)}
        return {"status": "modifie" if rel in tree else "nouveau"}

    def resolve(self, paths, base_tag):
        """Transforme des fichiers/dossiers deposes en liste de fichiers a publier."""
        base = self.gh.tree(base_tag)
        try:
            ign = gitignore_patterns(self.gh.raw(base_tag, ".gitignore").decode("utf-8", "ignore"))
        except Exception:
            ign = []
        by_name = {}
        for p in base:
            by_name.setdefault(p.rsplit("/", 1)[-1].lower(), []).append(p)

        items, deletions, seen = [], [], set()

        def add(local, rel, explicit):
            rel = rel.replace("\\", "/").strip("/")
            if rel in seen or (not explicit and match_any(rel, NEVER_PUBLISH)):
                return
            seen.add(rel)
            item = {"local": local, "path": rel, "size": os.path.getsize(local)}
            item.update(self.file_status(local, rel, base))
            items.append(item)

        def walk(folder, prefix):
            for root, dirs, files in os.walk(folder):
                rel_root = os.path.relpath(root, folder).replace("\\", "/")
                rel_root = "" if rel_root == "." else rel_root
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS
                           and not ignored_by(f"{prefix}{rel_root}/{d}".replace("//", "/").strip("/"), ign)]
                for fn in files:
                    rel = f"{prefix}{rel_root}/{fn}".replace("//", "/").strip("/")
                    if fn.endswith((".pyc", ".launcher_new", ".log", ".tmp")) or fn == STATE_FILE \
                            or ignored_by(rel, ign) or match_any(rel, DEFAULT_KEEP_LOCAL):
                        continue
                    add(os.path.join(root, fn), rel, False)

        for p in paths:
            p = os.path.abspath(p)
            if os.path.isdir(p):
                if os.path.isfile(os.path.join(p, "main2.py")):
                    # Dossier JARVIS complet : on calcule toutes les differences.
                    walk(p, "")
                    rules = {}
                    try:
                        rules = json.loads(self.gh.raw(base_tag, RULES_FILE))
                    except Exception:
                        pass
                    skip = (DEFAULT_EXCLUDE + rules.get("exclude", []) + DEFAULT_KEEP_LOCAL
                            + [RULES_FILE, ".gitignore", ".env.example"])
                    for bp in base:
                        if bp not in seen and not match_any(bp, skip) and not ignored_by(bp, ign) \
                                and not os.path.exists(os.path.join(p, *bp.split("/"))):
                            deletions.append(bp)
                else:
                    walk(p, os.path.basename(p) + "/")
            elif os.path.isfile(p):
                cands = by_name.get(os.path.basename(p).lower(), [])
                add(p, cands[0] if len(cands) == 1 else os.path.basename(p), True)
        order = {"bloque": 0, "modifie": 1, "nouveau": 2, "identique": 3}
        items.sort(key=lambda i: (order[i["status"]], i["path"]))
        return {"items": items, "deletions": sorted(deletions)}

    def _check_rights(self):
        info = self.gh.repo_info()
        if not info.get("permissions", {}).get("push"):
            raise GitHubError("Ce jeton n'a pas le droit d'ecriture sur le depot.")
        return info

    def _check_version(self, version):
        version = version.strip()
        if not version.startswith("v"):
            version = "v" + version
        if not re.fullmatch(r"v\d+(\.\d+){0,3}(-[A-Za-z0-9.]+)?", version):
            raise RuntimeError(f"Numero de version invalide : {version} (exemple : v1.2)")
        if version in {r["tag_name"] for r in self.gh.releases(True, True)}:
            raise RuntimeError(f"La version {version} existe deja.")
        return version

    def _finish(self, info, base_commit, tree_sha, message, version, name, body, beta):
        branch = info.get("default_branch", "main")
        head = self.gh.branch_head(branch)
        parent = base_commit or head
        commit = self.gh.create_commit(message, tree_sha, [parent])
        self.progress(3, 4, "Creation de la version")
        self.gh.create_tag_ref(version, commit)
        if parent == head:
            self.gh.move_branch(branch, commit)
            self.log(f"Branche {branch} mise a jour.")
        else:
            self.log(f"Basee sur une ancienne version : la branche {branch} n'est pas modifiee "
                     f"(le contenu est conserve sur le tag {version}).")
        rel = self.gh.create_release(version, name, body, beta)
        self.progress(4, 4, f"Version {version} publiee")
        return rel

    def publish(self, p, author):
        report = p["report"]
        if not (report.get("name") or "").strip():
            raise RuntimeError("Le nom de la mise a jour est obligatoire.")
        files = [f for f in p["files"] if f.get("status") in ("modifie", "nouveau")]
        deletions = p.get("deletions", [])
        if not files and not deletions:
            raise RuntimeError("Aucun fichier modifie a publier.")
        for f in files:
            safe_join("C:/x", f["path"])
            if match_any(f["path"], NEVER_PUBLISH):
                raise RuntimeError(f"{f['path']} est un fichier personnel : publication refusee.")

        info = self._check_rights()
        version = self._check_version(p["version"])
        self.log(f"Publication de {version} : {len(files)} fichier(s), {len(deletions)} suppression(s)")
        base_commit = self.gh.commit_of_tag(p["base"])
        base_tree_sha = self.gh.tree_of_commit(base_commit)
        base_tree = self.gh.tree(p["base"])

        entries, lines = [], []
        for i, f in enumerate(files, 1):
            self.progress(i, len(files) + 2, f"Envoi : {f['path']}")
            with open(f["local"], "rb") as fh:
                data = fh.read()
            sec = find_secrets(data)
            if sec:
                raise RuntimeError(f"{f['path']} contient un secret ({', '.join(sec)}) : publication refusee.")
            sha = self.gh.create_blob(data)
            mode = base_tree.get(f["path"], {}).get("mode", "100644")
            entries.append({"path": f["path"], "mode": mode, "type": "blob", "sha": sha})
            lines.append(("- modifie : " if f["path"] in base_tree else "- ajoute : ") + f"`{f['path']}`")
            self.log(f"  envoye {f['path']}")
        for d in deletions:
            entries.append({"path": d, "mode": base_tree.get(d, {}).get("mode", "100644"), "type": "blob", "sha": None})
            lines.append(f"- supprime : `{d}`")

        body = render_report(report, lines, p["base"], author, version)
        rep_sha = self.gh.create_blob(body.encode("utf-8"))
        entries.append({"path": f"{REPORTS_DIR}/{version}.md", "mode": "100644", "type": "blob", "sha": rep_sha})
        tree_sha = self.gh.create_tree(base_tree_sha, entries)
        message = f"{version} - {report['name']}\n\n{body}"
        return self._finish(info, base_commit, tree_sha, message, version, report["name"], body, bool(p.get("beta")))

    def restore(self, p, author):
        """Republie le contenu d'une ancienne version comme nouvelle version (retour arriere)."""
        report = dict(p["report"])
        if not (report.get("name") or "").strip():
            raise RuntimeError("Le nom de la mise a jour est obligatoire.")
        info = self._check_rights()
        version = self._check_version(p["version"])
        self.progress(1, 4, f"Lecture de {p['source']}")
        old_tree = self.gh.tree_of_commit(self.gh.commit_of_tag(p["source"]))
        report["type"] = report.get("type") or "Retour arriere"
        body = render_report(report, [f"- Contenu identique a **{p['source']}**"], p["source"], author, version)
        rep_sha = self.gh.create_blob(body.encode("utf-8"))
        self.progress(2, 4, "Preparation")
        tree_sha = self.gh.create_tree(old_tree, [{"path": f"{REPORTS_DIR}/{version}.md", "mode": "100644",
                                                   "type": "blob", "sha": rep_sha}])
        message = f"{version} - {report['name']} (retour a {p['source']})\n\n{body}"
        return self._finish(info, None, tree_sha, message, version, report["name"], body, bool(p.get("beta")))


# ----------------------------------------------------------------------------
# API exposee a l'interface (pywebview)
# ----------------------------------------------------------------------------

# ----------------------------------------------------------------------------
# Supervision du parc (quels postes utilisent JARVIS, et leur etat)
# ----------------------------------------------------------------------------
# Chaque launcher envoie regulierement un "signe de vie" (heartbeat) a un petit
# serveur. N'importe quel poste peut heberger ce serveur. Par defaut chaque
# launcher heberge le sien sur 127.0.0.1 et s'y signale : il se voit donc
# lui-meme. Pour voir plusieurs postes, ils pointent vers la meme adresse.

import getpass
import platform
import socket
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import psutil
except Exception:
    psutil = None

MACHINE_ID = f"{uuid.getnode():012x}"
ONLINE_WINDOW = 90  # secondes avant de considerer un poste hors ligne


def _jarvis_running(install_dir):
    if psutil:
        try:
            for p in psutil.process_iter(["cmdline"]):
                if any("main2.py" in str(c) for c in (p.info.get("cmdline") or [])):
                    return True
        except Exception:
            pass
    for port in (5173, 8765):  # frontend Vite / websocket JARVIS
        try:
            with socket.create_connection(("127.0.0.1", port), 0.2):
                return True
        except OSError:
            pass
    return False


def local_metrics():
    m = {"cpu": None, "ram_pct": None, "ram_used": None, "ram_total": None,
         "disk_pct": None, "disk_used": None, "disk_total": None}
    if psutil:
        try:
            m["cpu"] = round(psutil.cpu_percent(interval=0.25))
            vm = psutil.virtual_memory()
            m.update(ram_pct=round(vm.percent), ram_used=vm.used, ram_total=vm.total)
        except Exception:
            pass
    try:
        du = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        m.update(disk_pct=round(du.used / du.total * 100), disk_used=du.used, disk_total=du.total)
    except Exception:
        pass
    return m


def read_jarvis_status(install):
    """Lit jarvis_status.json ecrit par JARVIS (voir qui y est connecte)."""
    for path in (os.path.join(install, "jarvis_status.json"),
                 os.path.join(CONFIG_DIR, "jarvis_status.json")):
        try:
            with open(path, "r", encoding="utf-8-sig") as f:  # tolere un BOM eventuel
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and (time.time() - (d.get("updated_at") or 0)) < 20:
            return d
    return None


def poste_record(cfg):
    install = cfg.get("install_dir", DEFAULT_INSTALL_DIR)
    st = load_json(os.path.join(install, STATE_FILE), {})
    status = read_jarvis_status(install)
    rec = {
        "id": MACHINE_ID,
        "label": (cfg.get("poste_label") or "").strip() or socket.gethostname(),
        "host": socket.gethostname(),
        "user": getpass.getuser(),
        "os": platform.system() + " " + platform.release(),
        "launcher": LAUNCHER_VERSION,
        "jarvis_version": st.get("version"),
        "jarvis_installed": os.path.isfile(os.path.join(install, "main2.py")),
        "jarvis_running": _jarvis_running(install) or bool(status and status.get("running")),
        "admin": cfg.get("admin_login") or None,
        "ts": time.time(),
    }
    if status and status.get("running"):
        rec.update({
            "jarvis_clients": status.get("clients_count", 0),
            "jarvis_web": status.get("web_count", 0),
            "jarvis_mobile": status.get("mobile_count", 0),
            "jarvis_state": status.get("state"),
            "jarvis_last_command": status.get("last_command"),
            "jarvis_commands": status.get("commands_count", 0),
            "jarvis_uptime_s": status.get("uptime_s", 0),
            "jarvis_client_list": status.get("clients", [])[:12],
        })
    rec.update(local_metrics())
    return rec


class FleetServer:
    """Petit serveur HTTP (bibliotheque standard) qui collecte les heartbeats."""

    def __init__(self, port=FLEET_PORT):
        self.port = port
        self.path = os.path.join(CONFIG_DIR, "parc.json")
        self.store = {r["id"]: r for r in load_json(self.path, []) if isinstance(r, dict) and r.get("id")}
        self._httpd = None

    def start(self):
        store, save_path = self.store, self.path

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                body = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/postes"):
                    self._send(200, list(store.values()))
                else:
                    self._send(200, {"ok": True, "service": "jarvis-parc"})

            def do_POST(self):
                if not self.path.startswith("/heartbeat"):
                    return self._send(404, {"ok": False})
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    rec = json.loads(self.rfile.read(n) or b"{}")
                    if rec.get("id"):
                        rec["ts"] = time.time()
                        store[rec["id"]] = rec
                        save_json(save_path, list(store.values()))
                    self._send(200, {"ok": True})
                except Exception as e:
                    self._send(400, {"ok": False, "error": str(e)})

        self._httpd = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()

    def stop(self):
        if self._httpd:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None


class Api:
    def __init__(self):
        self._window = None
        self._busy = False
        self._maxed = False
        self._lock = threading.Lock()
        self._tree_cache = {}
        self._fleet = None
        self._reporter_started = False
        self._cfg = {"repo": DEFAULT_REPO, "install_dir": DEFAULT_INSTALL_DIR, "token": "",
                     "beta": False, "auto_update": True, "admin_token": "", "admin_login": "",
                     "fleet_url": DEFAULT_FLEET_URL, "fleet_host": True, "poste_label": ""}
        self._cfg.update(load_json(CONFIG_PATH, {}))
        self._start_fleet()

    # -- interne -------------------------------------------------------------
    def _save(self):
        save_json(CONFIG_PATH, self._cfg)

    def _admin_token(self):
        return unprotect_secret(self._cfg.get("admin_token", ""))

    def _gh(self):
        return GitHub(self._cfg["repo"], self._admin_token() or self._cfg.get("token", ""))

    def _emit(self, kind, data=None):
        if self._window:
            try:
                self._window.evaluate_js(
                    f"window.onEvent && window.onEvent({json.dumps({'kind': kind, 'data': data})})")
            except Exception:
                pass

    def _log(self, msg):
        self._emit("log", time.strftime("[%H:%M:%S] ") + str(msg))

    def _progress(self, done, total, label=""):
        self._emit("progress", {"done": done, "total": total, "label": label})

    def _task(self, title, fn):
        with self._lock:
            if self._busy:
                return {"ok": False, "error": "Une operation est deja en cours."}
            self._busy = True
        self._emit("task", {"state": "start", "title": title})

        def run():
            try:
                result = fn()
                self._busy = False
                self._emit("task", {"state": "done", "title": title, "result": result})
            except Exception as e:
                self._busy = False
                self._log("ERREUR : " + str(e))
                self._emit("task", {"state": "error", "title": title, "error": str(e)})
        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    def _publisher(self):
        if not self._admin_token():
            raise RuntimeError("Connexion administrateur requise.")
        return Publisher(self._gh(), self._log, self._progress)

    # -- supervision du parc ---------------------------------------------------
    def _start_fleet(self):
        if self._fleet:
            self._fleet.stop()
            self._fleet = None
        if self._cfg.get("fleet_host", True):
            try:
                self._fleet = FleetServer(FLEET_PORT)
                self._fleet.start()
            except OSError:
                self._fleet = None  # port deja pris (autre instance / autre hote)
        if not self._reporter_started:
            self._reporter_started = True
            threading.Thread(target=self._report_loop, daemon=True).start()

    def _post_heartbeat(self):
        url = (self._cfg.get("fleet_url") or "").rstrip("/")
        if not url.startswith("http"):
            return
        try:
            data = json.dumps(poste_record(self._cfg)).encode("utf-8")
            req = urllib.request.Request(url + "/heartbeat", data=data, method="POST",
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=4).close()
        except Exception:
            pass

    def _report_loop(self):
        while True:
            self._post_heartbeat()
            time.sleep(30)

    def get_supervision(self):
        rec = poste_record(self._cfg)
        url = (self._cfg.get("fleet_url") or "").rstrip("/")
        postes, server_ok = [], False
        if url.startswith("http"):
            try:
                with urllib.request.urlopen(url + "/postes", timeout=4) as r:
                    postes = json.loads(r.read() or b"[]")
                    server_ok = True
            except Exception:
                postes = []
        now = time.time()
        by = {p["id"]: p for p in postes if isinstance(p, dict) and p.get("id")}
        by[rec["id"]] = rec  # notre poste toujours present et a jour
        lst = list(by.values())
        for p in lst:
            p["online"] = (now - (p.get("ts") or 0)) < ONLINE_WINDOW
            p["is_self"] = p.get("id") == rec["id"]
            p["seen_s"] = int(now - (p.get("ts") or now))
        lst.sort(key=lambda p: (not p["is_self"], not p["online"], (p.get("label") or "").lower()))
        return {"self": rec, "postes": lst, "server": url,
                "hosting": bool(self._fleet), "server_ok": server_ok,
                "online_count": sum(1 for p in lst if p["online"]), "total": len(lst)}

    # -- fenetre ---------------------------------------------------------------
    def win_minimize(self):
        self._window.minimize()

    def win_maximize(self):
        if self._maxed:
            self._window.restore()
        else:
            self._window.maximize()
        self._maxed = not self._maxed

    def win_close(self):
        self._window.destroy()

    def open_url(self, url):
        if isinstance(url, str) and url.startswith("https://"):
            os.startfile(url)

    # -- etat --------------------------------------------------------------------
    def get_state(self):
        d = self._cfg["install_dir"]
        st = load_json(os.path.join(d, STATE_FILE), {})
        return {
            "launcher_version": LAUNCHER_VERSION,
            "frozen": bool(getattr(sys, "frozen", False)),
            "repo": self._cfg["repo"], "install_dir": d,
            "beta": self._cfg.get("beta", False), "auto_update": self._cfg.get("auto_update", True),
            "has_token": bool(self._cfg.get("token")),
            "installed": os.path.isfile(os.path.join(d, "main2.py")),
            "installed_version": st.get("version"), "installed_name": st.get("name"),
            "installed_at": st.get("installed_at"),
            "admin": self._cfg.get("admin_login") if self._admin_token() else None,
            "busy": self._busy,
            "fleet_url": self._cfg.get("fleet_url", DEFAULT_FLEET_URL),
            "fleet_host": self._cfg.get("fleet_host", True),
            "poste_label": self._cfg.get("poste_label", ""),
        }

    def get_releases(self):
        try:
            admin = bool(self._admin_token())
            gh = self._gh()
            rels = gh.releases(include_beta=True, include_hidden=admin)
            out = [{
                "id": r["id"], "tag": r["tag_name"], "name": r.get("name") or r["tag_name"],
                "body": strip_marks(r.get("body")),
                "date": (r.get("published_at") or r.get("created_at") or "")[:10],
                "author": (r.get("author") or {}).get("login", "?"), "beta": bool(r.get("prerelease")),
                "retired": is_retired(r) or bool(r.get("draft")), "url": r.get("html_url"),
                "has_launcher": any(a["name"] == LAUNCHER_ASSET for a in r.get("assets", [])),
            } for r in rels]
            launcher_update = None
            visible = [r for r in out if not r["retired"] and (not r["beta"] or self._cfg.get("beta"))]
            if visible and getattr(sys, "frozen", False):
                remote = gh.rules(visible[0]["tag"]).get("launcher_version")
                if remote and version_key(remote) > version_key(LAUNCHER_VERSION):
                    launcher_update = remote
            return {"ok": True, "releases": out, "launcher_update": launcher_update}
        except Exception as e:
            return {"ok": False, "error": str(e), "releases": []}

    # -- actions joueur ------------------------------------------------------------
    def install(self, tag, name=""):
        def job():
            eng = Engine(self._gh(), self._cfg["install_dir"], self._log, self._progress)
            self._log("=" * 50)
            plan = eng.scan(tag)
            if not (plan["missing"] or plan["changed"] or plan["obsolete"]):
                self._log("Tous les fichiers sont intacts.")
                eng.save_state(tag, name, plan["tree"])
                self._progress(1, 1, "Verification terminee : tout est en ordre")
                return {"fixed": 0}
            eng.apply(plan, name)
            self._progress(1, 1, f"JARVIS {tag} est pret")
            self._log(f"JARVIS {tag} est installe et verifie.")
            return {"fixed": len(plan["missing"]) + len(plan["changed"])}
        return self._task(f"JARVIS {tag}", job)

    def launch(self):
        d = self._cfg["install_dir"]
        bat = os.path.join(d, "DEMARRER_JARVIS.bat")
        if not os.path.isfile(bat):
            return {"ok": False, "error": "DEMARRER_JARVIS.bat introuvable : lancez Verifier."}
        subprocess.Popen(["cmd", "/c", bat], cwd=d, creationflags=CREATE_NEW_CONSOLE)
        return {"ok": True}

    def open_dir(self, path=None):
        d = path or self._cfg["install_dir"]
        if os.path.isdir(d):
            os.startfile(d)
            return {"ok": True}
        return {"ok": False, "error": "Le dossier n'existe pas encore."}

    def choose_dir(self):
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=self._cfg["install_dir"])
        return os.path.normpath(r[0]) if r else None

    def save_settings(self, s):
        repo = (s.get("repo") or "").strip().replace("https://github.com/", "").strip("/")
        if repo.count("/") != 1:
            return {"ok": False, "error": "Depot invalide. Format : proprietaire/nom"}
        self._cfg.update({"repo": repo, "install_dir": os.path.normpath(s.get("install_dir") or DEFAULT_INSTALL_DIR),
                          "beta": bool(s.get("beta")), "auto_update": bool(s.get("auto_update"))})
        if s.get("token") != "********":
            self._cfg["token"] = (s.get("token") or "").strip()
        self._cfg["fleet_url"] = (s.get("fleet_url") or "").strip() or DEFAULT_FLEET_URL
        self._cfg["fleet_host"] = bool(s.get("fleet_host"))
        self._cfg["poste_label"] = (s.get("poste_label") or "").strip()
        self._save()
        self._start_fleet()
        self._post_heartbeat()
        return {"ok": True}

    def update_launcher(self):
        def job():
            gh = self._gh()
            asset = None
            for r in gh.releases(self._cfg.get("beta")):
                asset = next((a for a in r.get("assets", []) if a["name"] == LAUNCHER_ASSET), None)
                if asset:
                    break
            if not asset or not getattr(sys, "frozen", False):
                raise RuntimeError("Aucun launcher a telecharger.")
            exe, new = sys.executable, sys.executable + ".new"
            gh.download_asset(asset, new, lambda d, t: self._progress(d, t, "Telechargement du launcher"))
            bat = os.path.join(CONFIG_DIR, "maj_launcher.bat")
            pid = os.getpid()
            with open(bat, "w", encoding="mbcs", errors="ignore") as f:
                f.write(f'@echo off\r\n:attente\r\ntasklist /FI "PID eq {pid}" | find "{pid}" >nul '
                        f'&& (timeout /t 1 >nul & goto attente)\r\n'
                        f'move /y "{new}" "{exe}" >nul\r\nstart "" "{exe}"\r\ndel "%~f0"\r\n')
            subprocess.Popen(["cmd", "/c", bat], creationflags=CREATE_NO_WINDOW)
            threading.Timer(0.8, self._window.destroy).start()
        return self._task("Mise a jour du launcher", job)

    # -- admin -------------------------------------------------------------------
    def admin_login(self, token):
        token = (token or "").strip()
        gh = GitHub(self._cfg["repo"], token)
        try:
            info = gh.repo_info()
            if not info.get("permissions", {}).get("push"):
                return {"ok": False, "error": "Ce compte n'a pas le droit d'ecriture sur " + self._cfg["repo"]}
            login = gh.me().get("login", "admin")
        except Exception as e:
            return {"ok": False, "error": str(e)}
        self._cfg["admin_token"] = protect_secret(token)
        self._cfg["admin_login"] = login
        self._save()
        return {"ok": True, "login": login}

    def admin_logout(self):
        self._cfg["admin_token"] = ""
        self._cfg["admin_login"] = ""
        self._save()
        return {"ok": True}

    def admin_next_version(self):
        try:
            return self._publisher().next_version()
        except Exception:
            return "v1.0"

    def admin_pick(self, folder=False):
        import webview
        if folder:
            r = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True)
        return list(r) if r else []

    def admin_resolve(self, paths, base):
        try:
            return {"ok": True, **self._publisher().resolve(paths, base)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def admin_file_status(self, local, rel, base):
        try:
            pub = self._publisher()
            if base not in self._tree_cache:
                self._tree_cache[base] = pub.gh.tree(base)
            return pub.file_status(local, rel.strip().strip("/"), self._tree_cache[base])
        except Exception as e:
            return {"status": "bloque", "note": str(e)}

    def admin_publish(self, payload):
        def job():
            rel = self._publisher().publish(payload, self._cfg.get("admin_login", "admin"))
            self._log(f"Publiee : {rel.get('html_url')}")
            return {"tag": rel.get("tag_name"), "url": rel.get("html_url")}
        return self._task("Publication " + payload.get("version", ""), job)

    def admin_restore(self, payload):
        def job():
            rel = self._publisher().restore(payload, self._cfg.get("admin_login", "admin"))
            self._log(f"Publiee : {rel.get('html_url')}")
            return {"tag": rel.get("tag_name"), "url": rel.get("html_url")}
        return self._task(f"Retour a {payload.get('source')}", job)

    def admin_visibility(self, rid, mode, body):
        try:
            gh = self._publisher().gh
            body = strip_marks(body)
            if mode == "retiree":
                gh.update_release(rid, body=RETIRED_MARK + "\n" + body)
            else:
                gh.update_release(rid, body=body, prerelease=(mode == "beta"))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def admin_workspace(self, tag):
        folder = os.path.join(WORKSPACE_ROOT, tag)

        def job():
            self._publisher()
            eng = Engine(self._gh(), folder, self._log, self._progress)
            plan = eng.scan(tag, exclude=["Output/*"])
            eng.apply(plan, tag, post_install=False)
            os.startfile(folder)
            self._log(f"Espace de travail pret : {folder}")
            return {"folder": folder}
        return self._task(f"Espace de travail {tag}", job)


def run_gui():
    import webview
    from webview.dom import DOMEventHandler

    api = Api()
    window = webview.create_window("J.A.R.V.I.S Launcher", resource_path("ui", "index.html"), js_api=api,
                                   width=1320, height=800, min_size=(1100, 680), frameless=True,
                                   easy_drag=False, background_color="#101014")
    api._window = window

    def on_drop(e):
        files = (e.get("dataTransfer") or {}).get("files") or []
        paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
        if paths:
            api._emit("drop", paths)

    def bind(win):
        win.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True)
        win.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
        if os.environ.get("JARVIS_LAUNCHER_PAGE"):  # ouverture directe d'une page (tests)
            time.sleep(4)
            win.evaluate_js(f"show({json.dumps(os.environ['JARVIS_LAUNCHER_PAGE'])})")

    os.makedirs(CONFIG_DIR, exist_ok=True)
    webview.start(bind, window, private_mode=False, storage_path=os.path.join(CONFIG_DIR, "webview"),
                  icon=resource_path("jarvis_hd.ico"))


def run_cli():
    cfg = {"repo": DEFAULT_REPO, "install_dir": DEFAULT_INSTALL_DIR, "token": "", "beta": False}
    cfg.update(load_json(CONFIG_PATH, {}))
    gh = GitHub(cfg["repo"], cfg.get("token", ""))
    eng = Engine(gh, cfg["install_dir"], print, lambda d, t, l="": None)
    rel = gh.releases(cfg.get("beta", False))[0]
    plan = eng.scan(rel["tag_name"])
    if plan["missing"] or plan["changed"] or plan["obsolete"]:
        eng.apply(plan, rel.get("name", ""))
    else:
        eng.save_state(rel["tag_name"], rel.get("name", ""), plan["tree"])
    print("OK : JARVIS", rel["tag_name"])


if __name__ == "__main__":
    if "--verifier" in sys.argv:
        run_cli()
    else:
        run_gui()
