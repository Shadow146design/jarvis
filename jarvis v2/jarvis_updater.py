"""
JARVIS — Système de mise à jour à distance.

Fonctionnement :
  • L'ADMIN clique sur « Publier » dans la console admin : son JARVIS empaquette
    le code (jamais les clés API ni les réglages perso), puis le dépose sur un
    dépôt GitHub sous forme de « release » (GitHub sert juste de stockage).
  • Chaque JARVIS installé interroge ce dépôt au démarrage (via le lanceur
    jarvis_launcher.py) et toutes les 15 minutes pendant qu'il tourne.
    Si une version plus récente existe, elle est téléchargée, vérifiée (SHA-256)
    puis installée par-dessus l'ancienne. Les utilisateurs n'ont rien à faire
    sur GitHub : JARVIS s'en charge.

Fichiers utilisés :
  VERSION                     → numéro de version installé (ex. 8.6)
  jarvis_update_source.json   → {"github_repo": "pseudo/depot"} (public, livré avec JARVIS)
  .env : JARVIS_UPDATE_TOKEN  → jeton GitHub, UNIQUEMENT sur le PC de l'admin
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import requests

APP_DIR = os.path.dirname(os.path.abspath(__file__))
VERSION_FILE = "VERSION"
SOURCE_FILE = "jarvis_update_source.json"
ASSET_NAME = "jarvis_update.zip"
DEFAULT_VERSION = "8.5"
API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
HEADERS = {"User-Agent": "JARVIS-Updater", "Accept": "application/vnd.github+json"}

# ── Ce qui part dans une mise à jour (liste blanche) ─────────────────────────
PACKAGE_EXTS = {
    ".py", ".ts", ".js", ".mjs", ".html", ".css", ".bat", ".md", ".iss", ".ico",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".mp3", ".wav", ".ogg",
    ".glb", ".gltf", ".woff", ".woff2", ".ttf",
}
PACKAGE_NAMES = {
    "VERSION", SOURCE_FILE, "requirements.txt", ".env.example", ".gitignore",
    "jarvis_config.example.json", "frontend/package.json",
    "frontend/package-lock.json", "frontend/tsconfig.json",
}
# Dossiers jamais empaquetés ni écrasés
EXCLUDED_DIRS = {"venv", "node_modules", "dist", "__pycache__", "Output", "ObsidianVault"}
EXCLUDED_DIR_PREFIXES = (".", "_backup", "_update")
# Données personnelles de chaque utilisateur : jamais envoyées, jamais écrasées
PROTECTED = {
    ".env", "jarvis_config.json", "jarvis_memoire.json", "jarvis_conversations.json",
    "site_gen_historique.json", ".installer_setup_done", ".jarvis_cache_version",
}


class UpdateError(Exception):
    """Erreur lisible par l'utilisateur (affichée telle quelle)."""


# ── Versions ────────────────────────────────────────────────────────────────
def lire_version(dossier: str = APP_DIR) -> str:
    try:
        with open(os.path.join(dossier, VERSION_FILE), encoding="utf-8") as f:
            v = f.read().strip()
            return v or DEFAULT_VERSION
    except OSError:
        return DEFAULT_VERSION


def ecrire_version(version: str, dossier: str = APP_DIR) -> None:
    with open(os.path.join(dossier, VERSION_FILE), "w", encoding="utf-8") as f:
        f.write(version.strip() + "\n")


def version_tuple(v: str) -> tuple:
    nums = tuple(int(x) for x in re.findall(r"\d+", v or ""))
    return nums or (0,)


def est_plus_recente(a: str, b: str) -> bool:
    """True si la version a est strictement plus récente que b."""
    ta, tb = version_tuple(a), version_tuple(b)
    n = max(len(ta), len(tb))
    return ta + (0,) * (n - len(ta)) > tb + (0,) * (n - len(tb))


def version_suivante(v: str) -> str:
    parts = list(version_tuple(v))
    parts[-1] += 1
    return ".".join(str(p) for p in parts)


# ── Dépôt GitHub ─────────────────────────────────────────────────────────────
_RE_DEPOT = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def normaliser_depot(texte: str) -> str:
    """Accepte « pseudo/depot » ou une URL github.com/pseudo/depot."""
    t = (texte or "").strip()
    m = re.search(r"github\.com[/:]([^/\s]+/[^/\s]+?)(?:\.git)?/?$", t)
    if m:
        t = m.group(1)
    return t.strip("/")


def lire_depot(dossier: str = APP_DIR) -> str:
    try:
        with open(os.path.join(dossier, SOURCE_FILE), encoding="utf-8") as f:
            return str(json.load(f).get("github_repo", "")).strip()
    except (OSError, ValueError):
        return ""


def ecrire_depot(depot: str, dossier: str = APP_DIR) -> None:
    with open(os.path.join(dossier, SOURCE_FILE), "w", encoding="utf-8") as f:
        json.dump({"github_repo": depot}, f, indent=2)
        f.write("\n")


# ── Vérification ─────────────────────────────────────────────────────────────
def verifier(depot: str | None = None, timeout: float = 8) -> dict | None:
    """Renvoie la dernière version publiée, ou None si rien n'est publié.
    Lève une exception réseau si GitHub est injoignable."""
    depot = depot or lire_depot()
    if not depot:
        return None
    r = requests.get(f"{API}/repos/{depot}/releases/latest", headers=HEADERS, timeout=timeout)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    rel = r.json()
    asset = next((a for a in rel.get("assets", []) if a.get("name") == ASSET_NAME), None)
    if not asset:
        return None
    corps = rel.get("body") or ""
    m = re.search(r"sha256:([0-9a-f]{64})", corps)
    return {
        "version": str(rel.get("tag_name", "")).lstrip("vV"),
        "url": asset["browser_download_url"],
        "sha256": m.group(1) if m else "",
        "changelog": re.sub(r"<!--.*?-->", "", corps, flags=re.S).strip(),
        "date": rel.get("published_at", ""),
        "taille": asset.get("size", 0),
    }


def maj_disponible(dossier: str = APP_DIR) -> dict | None:
    info = verifier(lire_depot(dossier))
    if info and est_plus_recente(info["version"], lire_version(dossier)):
        return info
    return None


# ── Empaquetage ──────────────────────────────────────────────────────────────
def _dossier_exclu(nom: str) -> bool:
    return nom in EXCLUDED_DIRS or nom.startswith(EXCLUDED_DIR_PREFIXES)


def _fichier_autorise(rel: str) -> bool:
    nom = rel.rsplit("/", 1)[-1]
    if rel in PROTECTED or nom in PROTECTED:
        return False
    if any(_dossier_exclu(p) for p in rel.split("/")[:-1]):
        return False
    if rel in PACKAGE_NAMES:
        return True
    if nom.startswith(".env"):
        return False
    return os.path.splitext(nom)[1].lower() in PACKAGE_EXTS


def fichiers_du_paquet(source: str):
    """(chemin absolu, chemin relatif « / ») de chaque fichier à publier."""
    for racine, dossiers, fichiers in os.walk(source):
        dossiers[:] = [d for d in dossiers if not _dossier_exclu(d)]
        for nom in fichiers:
            absolu = os.path.join(racine, nom)
            rel = os.path.relpath(absolu, source).replace(os.sep, "/")
            if _fichier_autorise(rel):
                yield absolu, rel


def sha256_fichier(chemin: str) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def construire_paquet(source: str, version: str, depot: str, zip_dest: str) -> int:
    n = 0
    with zipfile.ZipFile(zip_dest, "w", zipfile.ZIP_DEFLATED) as z:
        for absolu, rel in fichiers_du_paquet(source):
            if rel in ("VERSION", SOURCE_FILE):
                continue  # réécrits ci-dessous avec les bonnes valeurs
            z.write(absolu, rel)
            n += 1
        z.writestr("VERSION", version + "\n")
        z.writestr(SOURCE_FILE, json.dumps({"github_repo": depot}, indent=2) + "\n")
    return n + 2


# ── Publication (admin) ─────────────────────────────────────────────────────
def _erreur_github(r: requests.Response, action: str) -> UpdateError:
    try:
        detail = r.json().get("message", "")
    except ValueError:
        detail = r.text[:200]
    if r.status_code == 401:
        return UpdateError("Jeton GitHub refusé (invalide ou expiré). Crée un nouveau jeton et enregistre-le.")
    if r.status_code in (403, 404):
        return UpdateError(f"{action} : accès refusé par GitHub ({r.status_code} — {detail}). "
                           "Vérifie le nom du dépôt et que le jeton a la permission « Contents : Read and write ».")
    return UpdateError(f"{action} : erreur GitHub {r.status_code} — {detail}")


def publier(version: str, changelog: str, token: str, source: str | None = None,
            depot: str | None = None, log=print) -> dict:
    source = os.path.abspath(source or APP_DIR)
    depot = normaliser_depot(depot or lire_depot(source) or lire_depot())
    version = (version or "").strip().lstrip("vV")
    if not token:
        raise UpdateError("Aucun jeton GitHub enregistré sur ce PC.")
    if not _RE_DEPOT.match(depot):
        raise UpdateError("Dépôt GitHub non configuré (format attendu : pseudo/nom-du-depot).")
    if not re.fullmatch(r"\d+(\.\d+)*", version):
        raise UpdateError("Numéro de version invalide (exemple : 8.6 ou 8.6.1).")
    if not os.path.isfile(os.path.join(source, "main2.py")):
        raise UpdateError(f"Le dossier source ne contient pas main2.py : {source}")

    auth = {**HEADERS, "Authorization": f"Bearer {token}"}

    log(f"Connexion au dépôt {depot}…")
    r = requests.get(f"{API}/repos/{depot}", headers=auth, timeout=15)
    if r.status_code != 200:
        raise _erreur_github(r, "Accès au dépôt")
    if r.json().get("private"):
        raise UpdateError("Le dépôt est PRIVÉ : les JARVIS des utilisateurs ne pourraient pas télécharger "
                          "la mise à jour. Passe-le en public (Settings → Danger Zone → Change visibility).")

    derniere = verifier(depot)
    if derniere and not est_plus_recente(version, derniere["version"]):
        raise UpdateError(f"La version {version} doit être plus récente que la dernière publiée "
                          f"({derniere['version']}).")

    tmp = tempfile.mkdtemp(prefix="jarvis_publi_")
    try:
        zip_path = os.path.join(tmp, ASSET_NAME)
        log(f"Empaquetage du code depuis {source}…")
        n = construire_paquet(source, version, depot, zip_path)
        sha = sha256_fichier(zip_path)
        taille = os.path.getsize(zip_path)
        log(f"Paquet prêt : {n} fichiers, {taille / 1_048_576:.1f} Mo (clés API et réglages exclus).")

        corps = f"{changelog.strip() or 'Mise à jour de JARVIS.'}\n\n<!-- sha256:{sha} -->"
        donnees = {"tag_name": f"v{version}", "name": f"JARVIS v{version}", "body": corps}
        log("Création de la publication sur GitHub…")
        r = requests.post(f"{API}/repos/{depot}/releases", headers=auth, json=donnees, timeout=30)
        if r.status_code == 422 and "empty" in r.text.lower():
            # Dépôt tout neuf sans aucun fichier : GitHub exige un premier commit.
            log("Dépôt vide : création d'un premier fichier README…")
            import base64
            readme = base64.b64encode("# JARVIS — mises à jour\n".encode()).decode()
            requests.put(f"{API}/repos/{depot}/contents/README.md", headers=auth, timeout=30,
                         json={"message": "Initialisation", "content": readme})
            r = requests.post(f"{API}/repos/{depot}/releases", headers=auth, json=donnees, timeout=30)
        if r.status_code != 201:
            raise _erreur_github(r, "Création de la publication")
        release = r.json()

        log("Envoi du paquet…")
        with open(zip_path, "rb") as f:
            up = requests.post(
                f"{UPLOADS}/repos/{depot}/releases/{release['id']}/assets",
                params={"name": ASSET_NAME},
                headers={**auth, "Content-Type": "application/zip"},
                data=f, timeout=600,
            )
        if up.status_code != 201:
            requests.delete(f"{API}/repos/{depot}/releases/{release['id']}", headers=auth, timeout=30)
            raise _erreur_github(up, "Envoi du paquet")

        # Le PC de l'admin est déjà à jour : on enregistre le nouveau numéro.
        for dossier in {source, APP_DIR}:
            ecrire_version(version, dossier)
            ecrire_depot(depot, dossier)
        log(f"✔ Version {version} publiée. Les JARVIS connectés la recevront dans les 15 minutes.")
        return {"version": version, "sha256": sha, "fichiers": n, "url": release.get("html_url", "")}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── Installation (chaque utilisateur) ───────────────────────────────────────
def _python_venv(app_dir: str) -> str:
    p = os.path.join(app_dir, "venv", "Scripts", "python.exe")
    return p if os.path.isfile(p) else sys.executable


def appliquer(info: dict, app_dir: str = APP_DIR, log=print) -> bool:
    """Télécharge, vérifie et installe la mise à jour. Renvoie True si réussie.
    En cas d'échec, les fichiers d'origine sont restaurés."""
    app_dir = os.path.abspath(app_dir)
    ancienne = lire_version(app_dir)
    tmp = tempfile.mkdtemp(prefix="jarvis_maj_")
    sauvegarde = os.path.join(app_dir, "_update_backup", ancienne)
    remplaces: list[str] = []
    nouveaux: list[str] = []
    try:
        # 1. Téléchargement
        zip_path = os.path.join(tmp, ASSET_NAME)
        log(f"Téléchargement de la version {info['version']}…")
        with requests.get(info["url"], headers={"User-Agent": HEADERS["User-Agent"]},
                          stream=True, timeout=60) as r:
            r.raise_for_status()
            total = int(r.headers.get("Content-Length") or info.get("taille") or 0)
            recu, palier = 0, 0
            with open(zip_path, "wb") as f:
                for bloc in r.iter_content(1 << 16):
                    f.write(bloc)
                    recu += len(bloc)
                    if total and recu * 100 // total >= palier + 20:
                        palier = recu * 100 // total
                        log(f"  {palier} %")

        # 2. Vérification d'intégrité
        if info.get("sha256"):
            if sha256_fichier(zip_path) != info["sha256"]:
                raise UpdateError("Fichier téléchargé corrompu (empreinte SHA-256 différente). Mise à jour annulée.")
            log("Intégrité vérifiée (SHA-256).")

        # 3. Extraction dans un dossier temporaire (avec contrôle des chemins)
        extrait = os.path.join(tmp, "x")
        with zipfile.ZipFile(zip_path) as z:
            for membre in z.namelist():
                cible = os.path.abspath(os.path.join(extrait, membre))
                if not cible.startswith(os.path.abspath(extrait) + os.sep):
                    raise UpdateError(f"Paquet invalide (chemin suspect : {membre}).")
            z.extractall(extrait)

        a_copier = []
        for racine, _d, fichiers in os.walk(extrait):
            for nom in fichiers:
                src = os.path.join(racine, nom)
                rel = os.path.relpath(src, extrait).replace(os.sep, "/")
                if not _fichier_autorise(rel):
                    continue  # jamais toucher aux données personnelles
                dst = os.path.join(app_dir, *rel.split("/"))
                if os.path.isfile(dst) and sha256_fichier(dst) == sha256_fichier(src):
                    continue
                a_copier.append((src, dst, rel))

        def _empreinte(rel):
            p = os.path.join(app_dir, *rel.split("/"))
            return sha256_fichier(p) if os.path.isfile(p) else ""
        avant = {k: _empreinte(k) for k in ("requirements.txt", "frontend/package.json",
                                             "frontend/package-lock.json")}

        # 4. Remplacement des fichiers (avec sauvegarde)
        log(f"Installation de {len(a_copier)} fichier(s) modifié(s)…")
        for src, dst, rel in a_copier:
            if os.path.isfile(dst):
                bak = os.path.join(sauvegarde, *rel.split("/"))
                os.makedirs(os.path.dirname(bak), exist_ok=True)
                shutil.copy2(dst, bak)
                remplaces.append(rel)
            else:
                nouveaux.append(rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)

        # 5. Dépendances si elles ont changé
        if _empreinte("requirements.txt") != avant["requirements.txt"]:
            log("Nouvelles dépendances Python : installation (peut prendre quelques minutes)…")
            subprocess.run([_python_venv(app_dir), "-m", "pip", "install", "-q", "-r",
                            os.path.join(app_dir, "requirements.txt")], cwd=app_dir)
        if (_empreinte("frontend/package.json") != avant["frontend/package.json"]
                or _empreinte("frontend/package-lock.json") != avant["frontend/package-lock.json"]):
            log("Nouvelles dépendances de l'interface : npm install…")
            subprocess.run("npm install --no-audit --no-fund", cwd=os.path.join(app_dir, "frontend"),
                           shell=True)

        log(f"✔ JARVIS mis à jour : {ancienne} → {lire_version(app_dir)}")
        return True
    except Exception as e:
        log(f"✖ Échec de la mise à jour : {e}")
        if remplaces or nouveaux:
            log("Restauration de la version précédente…")
            for rel in remplaces:
                try:
                    shutil.copy2(os.path.join(sauvegarde, *rel.split("/")),
                                 os.path.join(app_dir, *rel.split("/")))
                except OSError:
                    pass
            for rel in nouveaux:
                try:
                    os.remove(os.path.join(app_dir, *rel.split("/")))
                except OSError:
                    pass
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
