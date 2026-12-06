import sys
import os
import json

CONFIG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jarvis_config.json")

# Tous les fichiers source qui peuvent contenir le prénom
FICHIERS = [
    "main2.py",
    "main2_fixed.py",
    "jarvis_agent.py",
    "spotify_controller.py",
    "deezer_controller.py",
    "app_launcher.py",
    "file_manager.py",
    "google_services.py",
    "vision_module.py",
    "ha_config.py",
]


def get_prenom_actuel():
    """Lit le prénom actuel depuis jarvis_config.json."""
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f).get("user_name", "Esteban")
    except Exception:
        return "Esteban"


def sauvegarder_prenom(prenom):
    """Enregistre le nouveau prénom dans jarvis_config.json."""
    try:
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                config = json.load(f)
        except Exception:
            config = {}
        config["user_name"] = prenom.lower()
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=4)
    except Exception as e:
        print(f"[ERREUR] Sauvegarde jarvis_config.json : {e}")


def remplacer_prenom(nouveau_prenom, ancien_prenom=None):
    """
    Remplace le prénom partout dans les fichiers source.
    Lit automatiquement l'ancien prénom depuis jarvis_config.json si non fourni.
    Peut être appelé autant de fois que souhaité.
    """
    if not nouveau_prenom or not nouveau_prenom.strip():
        return

    nouveau = nouveau_prenom.strip()

    if ancien_prenom is None:
        ancien_prenom = get_prenom_actuel()

    ancien = ancien_prenom.strip()

    # Versions capitalisée et minuscule pour les remplacements dans le code
    ancien_cap = ancien[0].upper() + ancien[1:].lower() if ancien else ancien
    ancien_low = ancien.lower()
    nouveau_cap = nouveau[0].upper() + nouveau[1:].lower() if nouveau else nouveau
    nouveau_low = nouveau.lower()

    if ancien_low == nouveau_low:
        print(f"[INFO] Prénom identique ({nouveau_cap}), aucun changement nécessaire.")
        return

    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    modifies = 0

    for nom_fichier in FICHIERS:
        chemin = os.path.join(base, nom_fichier)
        if not os.path.exists(chemin):
            continue
        try:
            with open(chemin, "r", encoding="utf-8") as f:
                contenu = f.read()
            nouveau_contenu = contenu.replace(ancien_cap, nouveau_cap).replace(ancien_low, nouveau_low)
            if nouveau_contenu != contenu:
                with open(chemin, "w", encoding="utf-8") as f:
                    f.write(nouveau_contenu)
                print(f"[OK] {nom_fichier} : {ancien_cap} → {nouveau_cap}")
                modifies += 1
            else:
                print(f"[INFO] {nom_fichier} : aucune occurrence trouvée, ignoré.")
        except Exception as e:
            print(f"[ERREUR] {nom_fichier} : {e}")

    sauvegarder_prenom(nouveau_low)
    print(f"\n[OK] Prénom mis à jour : {ancien_cap} → {nouveau_cap} ({modifies} fichier(s) modifié(s))")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: rename_user.py <nouveau_prenom>")
        sys.exit(1)
    remplacer_prenom(sys.argv[1])
