# -*- coding: utf-8 -*-
"""
Publier une nouvelle version de JARVIS (reserve aux administrateurs reseau / cyber).

A lancer depuis un CLONE git du depot (jamais depuis une installation perso) :
    python launcher\\publier_version.py

Ce que fait le script :
  1. verifie que tout est commite et pousse sur GitHub ;
  2. demande le numero de version, les notes et si c'est une beta ;
  3. cree le tag git (ex : v1.2) et le pousse ;
  4. cree la Release GitHub -> tous les launchers des collegues la voient.
     (GitHub Actions compile ensuite JARVIS_Launcher.exe et l'ajoute a la Release.)

Jeton : variable d'environnement GITHUB_TOKEN, sinon il est demande (non affiche).
Le jeton doit avoir le droit "Contents: Read and write" sur le depot.
"""

import getpass
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request


def git(*args, check=True):
    r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        sys.exit(f"[ERREUR] git {' '.join(args)}\n{r.stderr.strip()}")
    return r.stdout.strip()


def repo_from_remote():
    url = git("remote", "get-url", "origin")
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    if not m:
        sys.exit(f"[ERREUR] Le remote 'origin' n'est pas un depot GitHub : {url}")
    return m.group(1)


def api(method, url, token, payload=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(payload).encode() if payload else None,
                                 headers={"Authorization": "Bearer " + token,
                                          "Accept": "application/vnd.github+json",
                                          "User-Agent": "JARVIS-Publisher"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        sys.exit(f"[ERREUR] GitHub {e.code} : {e.read().decode('utf-8', 'ignore')}")


def main():
    os.chdir(git("rev-parse", "--show-toplevel"))
    repo = repo_from_remote()
    print(f"Depot : {repo}")

    if git("status", "--porcelain"):
        sys.exit("[ERREUR] Des modifications ne sont pas commitees. Faites git commit puis relancez.")
    git("fetch", "origin", "--tags")
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if git("rev-list", "--count", f"origin/{branch}..HEAD", check=False) not in ("", "0"):
        sys.exit(f"[ERREUR] Des commits ne sont pas pousses. Faites git push origin {branch} puis relancez.")

    tags = [t for t in git("tag", "--list", "v*", "--sort=-v:refname").splitlines() if t]
    last = tags[0] if tags else "aucune"
    print(f"Derniere version : {last}")
    sug = "v1.0"
    if tags:
        nums = [int(x) for x in re.findall(r"\d+", tags[0].split("-")[0])] or [1, 0]
        nums[-1] += 1
        sug = "v" + ".".join(map(str, nums))

    tag = input(f"Nouvelle version [{sug}] : ").strip() or sug
    if not tag.startswith("v"):
        tag = "v" + tag
    if tag in tags:
        sys.exit(f"[ERREUR] La version {tag} existe deja.")
    name = input(f"Titre [J.A.R.V.I.S {tag[1:]}] : ").strip() or f"J.A.R.V.I.S {tag[1:]}"
    print("Notes de version (ce que les collegues verront). Ligne vide pour terminer :")
    lines = []
    while True:
        line = input("  ")
        if not line:
            break
        lines.append(line if line.startswith(("-", "*", "#")) else "- " + line)
    notes = "\n".join(lines) or "Corrections et ameliorations."
    beta = input("Version de test (beta) visible seulement par les testeurs ? [o/N] : ").strip().lower() in ("o", "oui", "y")

    print("\n" + "=" * 50)
    print(f" {name}  ({tag}){'  [BETA]' if beta else ''}")
    print(f" Commit : {git('log', '-1', '--format=%h %s')}")
    print(notes)
    print("=" * 50)
    if input("Publier ? [o/N] : ").strip().lower() not in ("o", "oui", "y"):
        sys.exit("Annule.")

    token = os.environ.get("GITHUB_TOKEN") or getpass.getpass("Jeton GitHub (non affiche) : ").strip()
    if not token:
        sys.exit("[ERREUR] Jeton requis.")

    git("tag", "-a", tag, "-m", f"{name}\n\n{notes}")
    git("push", "origin", tag)
    rel = api("POST", f"https://api.github.com/repos/{repo}/releases", token,
              {"tag_name": tag, "name": name, "body": notes, "prerelease": beta})
    print(f"\n[OK] Version publiee : {rel.get('html_url')}")
    print("Les launchers des collegues la proposeront au prochain demarrage (ou via 'Rechercher des mises a jour').")


if __name__ == "__main__":
    main()
