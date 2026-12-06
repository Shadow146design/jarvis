import os
import subprocess
try:
    import psutil
except ImportError:
    psutil = None
import time
import asyncio
import shutil

# MODE BOULOT
# ==========================================

def _boulot_trouver_exe(noms_exe: list, chemins_hints: list = None) -> str:
    """Trouve un exécutable sur n'importe quel Windows.
    Ordre : registre App Paths → PATH système → chemins connus."""
    # 1. Registre Windows (le plus fiable — tous les apps installées y sont)
    try:
        import winreg
        for exe in noms_exe:
            for hive in [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]:
                try:
                    key = winreg.OpenKey(
                        hive,
                        f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{exe}"
                    )
                    path, _ = winreg.QueryValueEx(key, "")
                    winreg.CloseKey(key)
                    p = os.path.expandvars(path.strip('"'))
                    if os.path.exists(p):
                        return p
                except Exception:
                    pass
    except ImportError:
        pass

    # 2. PATH système
    for exe in noms_exe:
        found = shutil.which(exe)
        if found:
            return found

    # 3. Chemins connus communs
    if chemins_hints:
        for hint in chemins_hints:
            p = os.path.expandvars(hint)
            if os.path.exists(p):
                return p

    return ""


def _boulot_lancer(label: str, noms_exe: list,
                   chemins_hints: list = None, env_key: str = None) -> bool:
    """Lance une application — détection universelle, sans popup d'erreur Windows."""
    # Override via .env (priorité absolue)
    if env_key:
        env_val = os.path.expandvars(os.getenv(env_key, ""))
        if env_val and os.path.exists(env_val):
            try:
                subprocess.Popen([env_val])
                return True
            except Exception:
                pass

    # Détection automatique (registre → PATH → hints)
    exe_path = _boulot_trouver_exe(noms_exe, chemins_hints)
    if exe_path:
        try:
            args = [exe_path]
            if os.path.basename(exe_path).lower() == "update.exe":
                # Update.exe (le stub de mise à jour Squirrel, utilisé par
                # Discord/Slack/etc.) lancé seul ne fait qu'une vérification
                # de mise à jour silencieuse puis se ferme aussitôt — sans
                # jamais ouvrir l'appli. Il faut explicitement lui dire quel
                # exécutable démarrer ensuite via --processStart.
                cible = next((n for n in noms_exe if n.lower() != "update.exe"), None)
                if cible:
                    args += ["--processStart", cible]
            subprocess.Popen(args)
            return True
        except Exception:
            pass

    # Pas trouvé — on log silencieusement, aucune popup Windows
    print(f"[BOULOT] {label} introuvable sur ce PC (registre, PATH et hints épuisés)")
    return False


def _fermer_app(noms_process: list) -> bool:
    """Termine tous les processus correspondant aux noms donnés (insensible à la casse)."""
    if psutil is None:
        return False
    tues = 0
    noms_lower = [n.lower() for n in noms_process]
    for proc in psutil.process_iter(['name']):
        try:
            if proc.info['name'] and proc.info['name'].lower() in noms_lower:
                proc.terminate()
                tues += 1
        except Exception:
            pass
    return tues > 0


# Catalogue d'applications ouvrables / fermables par commande vocale
_APPS_CATALOGUE = {
    # ── Navigateurs ──────────────────────────────────────────
    "chrome": {
        "label": "Google Chrome", "noms": ["chrome.exe"],
        "hints": [
            r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
            r"%PROGRAMFILES%\Google\Chrome\Application\chrome.exe",
            r"%PROGRAMFILES(X86)%\Google\Chrome\Application\chrome.exe",
        ],
    },
    "firefox": {
        "label": "Firefox", "noms": ["firefox.exe"],
        "hints": [r"%PROGRAMFILES%\Mozilla Firefox\firefox.exe", r"%PROGRAMFILES(X86)%\Mozilla Firefox\firefox.exe"],
    },
    "edge": {
        "label": "Microsoft Edge", "noms": ["msedge.exe"],
        "hints": [
            r"%PROGRAMFILES(X86)%\Microsoft\Edge\Application\msedge.exe",
            r"%PROGRAMFILES%\Microsoft\Edge\Application\msedge.exe",
        ],
    },
    "opera": {
        "label": "Opera", "noms": ["opera.exe"],
        "hints": [
            r"%LOCALAPPDATA%\Programs\Opera\opera.exe",
            r"%LOCALAPPDATA%\Programs\Opera GX\opera.exe",
            r"%APPDATA%\Opera Software\Opera Stable\opera.exe",
            r"%APPDATA%\Opera Software\Opera GX Stable\opera.exe",
        ],
    },
    "brave": {
        "label": "Brave", "noms": ["brave.exe"],
        "hints": [
            r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%PROGRAMFILES%\BraveSoftware\Brave-Browser\Application\brave.exe",
        ],
    },
    # ── Jeux / Launchers ─────────────────────────────────────
    "steam": {
        "label": "Steam", "noms": ["steam.exe"],
        "hints": [r"%PROGRAMFILES(X86)%\Steam\steam.exe", r"%PROGRAMFILES%\Steam\steam.exe"],
    },
    "rocket league": {
        # Ouverture gérée à part via _lancer_rocket_league() (URI Epic
        # dédiée, EpicGamesLauncher.exe ne se lance pas fiablement via
        # explorer.exe) — cette entrée sert surtout à la fermeture par nom
        # de processus via la commande générique "ferme rocket league".
        "label": "Rocket League", "noms": ["RocketLeague.exe"],
        "hints": [r"%USERPROFILE%\Desktop\rocketleague\Binaries\Win64\RocketLeague.exe"],
    },
    "epic": {
        "label": "Epic Games", "noms": ["EpicGamesLauncher.exe"],
        "hints": [
            r"%PROGRAMFILES(X86)%\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
            r"%PROGRAMFILES%\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
        ],
    },
    "origin": {
        "label": "Origin", "noms": ["Origin.exe"],
        "hints": [r"%PROGRAMFILES(X86)%\Origin\Origin.exe", r"%PROGRAMFILES%\Origin\Origin.exe"],
    },
    "ea": {
        "label": "EA App", "noms": ["EADesktop.exe", "EA.exe"],
        "hints": [
            r"%PROGRAMFILES%\Electronic Arts\EA Desktop\EA Desktop.exe",
            r"%PROGRAMFILES(X86)%\Electronic Arts\EA Desktop\EA Desktop.exe",
        ],
    },
    "ubisoft": {
        "label": "Ubisoft Connect", "noms": ["UbisoftConnect.exe", "upc.exe"],
        "hints": [
            r"%PROGRAMFILES(X86)%\Ubisoft\Ubisoft Game Launcher\UbisoftConnect.exe",
            r"%PROGRAMFILES%\Ubisoft\Ubisoft Game Launcher\UbisoftConnect.exe",
        ],
    },
    "gog": {
        "label": "GOG Galaxy", "noms": ["GalaxyClient.exe"],
        "hints": [
            r"%PROGRAMFILES(X86)%\GOG Galaxy\GalaxyClient.exe",
            r"%PROGRAMFILES%\GOG Galaxy\GalaxyClient.exe",
        ],
    },
    "minecraft": {
        "label": "Minecraft", "noms": ["Minecraft.exe", "MinecraftLauncher.exe"],
        "hints": [
            r"%PROGRAMFILES(X86)%\Minecraft Launcher\MinecraftLauncher.exe",
            r"%LOCALAPPDATA%\Packages\Microsoft.4297127D64EC6_8wekyb3d8bbwe\Minecraft.exe",
        ],
    },
    # ── Communication ────────────────────────────────────────
    "discord": {
        "label": "Discord", "noms": ["Discord.exe", "Update.exe"],
        "hints": [
            r"%LOCALAPPDATA%\Discord\Update.exe",
            r"%LOCALAPPDATA%\Discord\app-*\Discord.exe",
            r"%APPDATA%\Discord\Update.exe",
        ],
    },
    "teams": {
        "label": "Microsoft Teams", "noms": ["ms-teams.exe", "Teams.exe"],
        "hints": [
            r"%LOCALAPPDATA%\Microsoft\WindowsApps\ms-teams.exe",
            r"%LOCALAPPDATA%\Microsoft\Teams\current\Teams.exe",
            r"%PROGRAMFILES%\Microsoft\Teams\current\Teams.exe",
        ],
    },
    "whatsapp": {
        "label": "WhatsApp", "noms": ["WhatsApp.exe"],
        "hints": [
            r"%LOCALAPPDATA%\WhatsApp\WhatsApp.exe",
            r"%LOCALAPPDATA%\Programs\WhatsApp\WhatsApp.exe",
        ],
    },
    "telegram": {
        "label": "Telegram", "noms": ["Telegram.exe"],
        "hints": [
            r"%APPDATA%\Telegram Desktop\Telegram.exe",
            r"%LOCALAPPDATA%\Telegram Desktop\Telegram.exe",
        ],
    },
    "zoom": {
        "label": "Zoom", "noms": ["Zoom.exe"],
        "hints": [
            r"%APPDATA%\Zoom\bin\Zoom.exe",
            r"%PROGRAMFILES%\Zoom\bin\Zoom.exe",
            r"%PROGRAMFILES(X86)%\Zoom\bin\Zoom.exe",
        ],
    },
    "skype": {
        "label": "Skype", "noms": ["Skype.exe"],
        "hints": [
            r"%LOCALAPPDATA%\Microsoft\WindowsApps\Skype.exe",
            r"%PROGRAMFILES(X86)%\Microsoft\Skype for Desktop\Skype.exe",
        ],
    },
    # ── Bureautique / Office ─────────────────────────────────
    "word": {
        "label": "Microsoft Word", "noms": ["WINWORD.EXE", "winword.exe"],
        "hints": [
            r"%PROGRAMFILES%\Microsoft Office\root\Office16\WINWORD.EXE",
            r"%PROGRAMFILES(X86)%\Microsoft Office\root\Office16\WINWORD.EXE",
            r"%PROGRAMFILES%\Microsoft Office\Office16\WINWORD.EXE",
        ],
    },
    "excel": {
        "label": "Microsoft Excel", "noms": ["EXCEL.EXE", "excel.exe"],
        "hints": [
            r"%PROGRAMFILES%\Microsoft Office\root\Office16\EXCEL.EXE",
            r"%PROGRAMFILES(X86)%\Microsoft Office\root\Office16\EXCEL.EXE",
            r"%PROGRAMFILES%\Microsoft Office\Office16\EXCEL.EXE",
        ],
    },
    "powerpoint": {
        "label": "Microsoft PowerPoint", "noms": ["POWERPNT.EXE", "powerpnt.exe"],
        "hints": [
            r"%PROGRAMFILES%\Microsoft Office\root\Office16\POWERPNT.EXE",
            r"%PROGRAMFILES(X86)%\Microsoft Office\root\Office16\POWERPNT.EXE",
        ],
    },
    "outlook": {
        "label": "Outlook", "noms": ["OUTLOOK.EXE", "outlook.exe", "olk.exe"],
        "hints": [
            r"%PROGRAMFILES%\Microsoft Office\root\Office16\OUTLOOK.EXE",
            r"%PROGRAMFILES(X86)%\Microsoft Office\root\Office16\OUTLOOK.EXE",
            r"%LOCALAPPDATA%\Microsoft\WindowsApps\olk.exe",
        ],
    },
    "onenote": {
        "label": "OneNote", "noms": ["ONENOTE.EXE", "onenote.exe"],
        "hints": [
            r"%PROGRAMFILES%\Microsoft Office\root\Office16\ONENOTE.EXE",
            r"%PROGRAMFILES(X86)%\Microsoft Office\root\Office16\ONENOTE.EXE",
        ],
    },
    # ── Créatif / Design ─────────────────────────────────────
    "photoshop": {
        "label": "Photoshop", "noms": ["Photoshop.exe"],
        "hints": [
            r"%PROGRAMFILES%\Adobe\Adobe Photoshop 2024\Photoshop.exe",
            r"%PROGRAMFILES%\Adobe\Adobe Photoshop 2025\Photoshop.exe",
            r"%PROGRAMFILES%\Adobe\Adobe Photoshop CC 2023\Photoshop.exe",
            r"%PROGRAMFILES%\Adobe\Adobe Photoshop 2023\Photoshop.exe",
        ],
    },
    "premiere": {
        "label": "Premiere Pro", "noms": ["Adobe Premiere Pro.exe"],
        "hints": [
            r"%PROGRAMFILES%\Adobe\Adobe Premiere Pro 2024\Adobe Premiere Pro.exe",
            r"%PROGRAMFILES%\Adobe\Adobe Premiere Pro 2025\Adobe Premiere Pro.exe",
            r"%PROGRAMFILES%\Adobe\Adobe Premiere Pro CC 2023\Adobe Premiere Pro.exe",
        ],
    },
    "after effects": {
        "label": "After Effects", "noms": ["AfterFX.exe"],
        "hints": [
            r"%PROGRAMFILES%\Adobe\Adobe After Effects 2024\Support Files\AfterFX.exe",
            r"%PROGRAMFILES%\Adobe\Adobe After Effects 2025\Support Files\AfterFX.exe",
            r"%PROGRAMFILES%\Adobe\Adobe After Effects 2023\Support Files\AfterFX.exe",
        ],
    },
    "illustrator": {
        "label": "Illustrator", "noms": ["Illustrator.exe"],
        "hints": [
            r"%PROGRAMFILES%\Adobe\Adobe Illustrator 2024\Support Files\Contents\Windows\Illustrator.exe",
            r"%PROGRAMFILES%\Adobe\Adobe Illustrator 2025\Support Files\Contents\Windows\Illustrator.exe",
        ],
    },
    "capcut": {
        "label": "CapCut", "noms": ["CapCut.exe"],
        "hints": [
            r"%LOCALAPPDATA%\CapCut\Apps\CapCut.exe",
            r"%PROGRAMFILES%\CapCut\CapCut.exe",
        ],
    },
    "obs": {
        "label": "OBS Studio", "noms": ["obs64.exe", "obs32.exe"],
        "hints": [
            r"%PROGRAMFILES%\obs-studio\bin\64bit\obs64.exe",
            r"%PROGRAMFILES(X86)%\obs-studio\bin\64bit\obs64.exe",
        ],
    },
    "blender": {
        "label": "Blender", "noms": ["blender.exe"],
        "hints": [
            r"%PROGRAMFILES%\Blender Foundation\Blender 4.0\blender.exe",
            r"%PROGRAMFILES%\Blender Foundation\Blender 3.6\blender.exe",
            r"%PROGRAMFILES%\Blender Foundation\Blender\blender.exe",
        ],
    },
    "gimp": {
        "label": "GIMP", "noms": ["gimp-2.10.exe", "gimp.exe"],
        "hints": [
            r"%PROGRAMFILES%\GIMP 2\bin\gimp-2.10.exe",
            r"%PROGRAMFILES(X86)%\GIMP 2\bin\gimp-2.10.exe",
        ],
    },
    # ── Développement ────────────────────────────────────────
    "vscode": {
        "label": "Visual Studio Code", "noms": ["Code.exe"],
        "hints": [
            r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
            r"%PROGRAMFILES%\Microsoft VS Code\Code.exe",
        ],
    },
    "claude": {
        "label": "Claude", "noms": ["claude.exe", "Claude.exe"],
        "hints": [
            r"%LOCALAPPDATA%\AnthropicClaude\claude.exe",
            r"%PROGRAMFILES%\AnthropicClaude\claude.exe",
            r"%APPDATA%\AnthropicClaude\claude.exe",
        ],
    },
    "terminal": {
        "label": "Terminal", "noms": ["wt.exe", "WindowsTerminal.exe"],
        "hints": [
            r"%LOCALAPPDATA%\Microsoft\WindowsApps\wt.exe",
        ],
    },
    # ── Multimédia ───────────────────────────────────────────
    "vlc": {
        "label": "VLC", "noms": ["vlc.exe"],
        "hints": [
            r"%PROGRAMFILES%\VideoLAN\VLC\vlc.exe",
            r"%PROGRAMFILES(X86)%\VideoLAN\VLC\vlc.exe",
        ],
    },
    "spotify": {
        "label": "Spotify", "noms": ["Spotify.exe"],
        "hints": [
            r"%APPDATA%\Spotify\Spotify.exe",
            r"%LOCALAPPDATA%\Microsoft\WindowsApps\Spotify.exe",
        ],
    },
    # ── Utilitaires ──────────────────────────────────────────
    "filezilla": {
        "label": "FileZilla", "noms": ["filezilla.exe"],
        "hints": [
            r"%PROGRAMFILES%\FileZilla FTP Client\filezilla.exe",
            r"%PROGRAMFILES(X86)%\FileZilla FTP Client\filezilla.exe",
        ],
    },
    "winrar": {
        "label": "WinRAR", "noms": ["WinRAR.exe"],
        "hints": [
            r"%PROGRAMFILES%\WinRAR\WinRAR.exe",
            r"%PROGRAMFILES(X86)%\WinRAR\WinRAR.exe",
        ],
    },
    "7zip": {
        "label": "7-Zip", "noms": ["7zFM.exe"],
        "hints": [
            r"%PROGRAMFILES%\7-Zip\7zFM.exe",
            r"%PROGRAMFILES(X86)%\7-Zip\7zFM.exe",
        ],
    },
    "antigravity": {
        "label": "Antigravity", "noms": ["Antigravity.exe", "antigravity.exe"],
        "hints": [
            r"%LOCALAPPDATA%\Antigravity\Antigravity.exe",
            r"%PROGRAMFILES%\Antigravity\Antigravity.exe",
            r"%PROGRAMFILES(X86)%\Antigravity\Antigravity.exe",
            r"%APPDATA%\Antigravity\Antigravity.exe",
            r"%LOCALAPPDATA%\Programs\Antigravity\Antigravity.exe",
        ],
    },
}
# Alias — plusieurs façons de nommer la même app
_APPS_CATALOGUE["ea app"]          = _APPS_CATALOGUE["ea"]
_APPS_CATALOGUE["microsoft edge"]  = _APPS_CATALOGUE["edge"]
_APPS_CATALOGUE["opera gx"]        = _APPS_CATALOGUE["opera"]
_APPS_CATALOGUE["google chrome"]   = _APPS_CATALOGUE["chrome"]
_APPS_CATALOGUE["epic games"]      = _APPS_CATALOGUE["epic"]
_APPS_CATALOGUE["epic game"]       = _APPS_CATALOGUE["epic"]
_APPS_CATALOGUE["ubisoft connect"] = _APPS_CATALOGUE["ubisoft"]
_APPS_CATALOGUE["uplay"]          = _APPS_CATALOGUE["ubisoft"]
_APPS_CATALOGUE["gog galaxy"]     = _APPS_CATALOGUE["gog"]
_APPS_CATALOGUE["visual studio code"] = _APPS_CATALOGUE["vscode"]
_APPS_CATALOGUE["vs code"]        = _APPS_CATALOGUE["vscode"]
_APPS_CATALOGUE["code"]           = _APPS_CATALOGUE["vscode"]
_APPS_CATALOGUE["premiere pro"]   = _APPS_CATALOGUE["premiere"]
_APPS_CATALOGUE["adobe premiere"] = _APPS_CATALOGUE["premiere"]
_APPS_CATALOGUE["adobe photoshop"]= _APPS_CATALOGUE["photoshop"]
_APPS_CATALOGUE["adobe after effects"] = _APPS_CATALOGUE["after effects"]
_APPS_CATALOGUE["adobe illustrator"] = _APPS_CATALOGUE["illustrator"]
_APPS_CATALOGUE["microsoft word"] = _APPS_CATALOGUE["word"]
_APPS_CATALOGUE["microsoft excel"]= _APPS_CATALOGUE["excel"]
_APPS_CATALOGUE["microsoft powerpoint"] = _APPS_CATALOGUE["powerpoint"]
_APPS_CATALOGUE["powerpoint"]     = _APPS_CATALOGUE["powerpoint"]
_APPS_CATALOGUE["ppt"]            = _APPS_CATALOGUE["powerpoint"]
_APPS_CATALOGUE["microsoft outlook"] = _APPS_CATALOGUE["outlook"]
_APPS_CATALOGUE["microsoft teams"]= _APPS_CATALOGUE["teams"]
_APPS_CATALOGUE["obs studio"]     = _APPS_CATALOGUE["obs"]
_APPS_CATALOGUE["sept zip"]       = _APPS_CATALOGUE["7zip"]
_APPS_CATALOGUE["7 zip"]          = _APPS_CATALOGUE["7zip"]

def _charger_custom_apps():
    """Charge les applications dynamiques depuis jarvis_config.json et les ajoute a _APPS_CATALOGUE."""
    import json
    try:
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jarvis_config.json")
        if not os.path.exists(config_path):
            return
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)
            custom_apps = config.get("custom_apps", [])
            
            keys_to_remove = [k for k, v in _APPS_CATALOGUE.items() if v.get("is_custom")]
            for k in keys_to_remove:
                del _APPS_CATALOGUE[k]
                
            for app in custom_apps:
                app_id = app.get("id")
                app_label = app.get("label")
                app_path = app.get("exe_path")
                if app_id and app_path:
                    exe_name = os.path.basename(app_path.replace("\\", "/"))
                    new_app = {
                        "label": app_label,
                        "noms": [exe_name],
                        "hints": [app_path],
                        "is_custom": True
                    }
                    _APPS_CATALOGUE[app_id] = new_app
                    if app_label:
                        _APPS_CATALOGUE[app_label.lower()] = new_app
    except Exception as e:
        print(f"[BOULOT] Erreur chargement custom apps : {e}")

_charger_custom_apps()


def _boulot_playlist_lien() -> str:
    """Lit à chaud le lien de la playlist favorite depuis jarvis_config.json
    (même clé que playlist_10h, réutilisée ici comme musique de fond)."""
    try:
        import json
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jarvis_config.json")
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f).get("playlist_10h_lien", "")
    except Exception:
        return ""


def _boulot_lancer_claude_desktop() -> bool:
    """Lance l'app de bureau Claude.

    Sur ce PC, Claude desktop est installée en tant que package Microsoft
    Store (pas un .exe classique dans Program Files) : chercher
    "claude.exe" par registre/PATH tombe sur le CLI Claude Code
    (ex. C:\\Users\\...\\.local\\bin\\claude.exe), pas sur l'app — même nom
    d'exécutable, deux programmes différents. Il faut donc la lancer via
    son identifiant Store (shell:appsFolder), résolu dynamiquement avec
    Get-StartApps pour ne pas dépendre du hash d'éditeur figé dans le nom
    du package (change si l'app est réinstallée).
    """
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-StartApps | Where-Object { $_.Name -eq 'Claude' }).AppID"],
            capture_output=True, text=True, timeout=10
        )
        app_id = result.stdout.strip()
        if app_id:
            subprocess.Popen(["explorer.exe", f"shell:appsFolder\\{app_id}"])
            return True
    except Exception:
        pass

    # Repli : installation classique par exécutable (autre PC / autre mode
    # de distribution de l'app).
    return _boulot_lancer(
        "Claude", ["Claude.exe"],
        chemins_hints=[
            r"%LOCALAPPDATA%\AnthropicClaude\claude.exe",
            r"%PROGRAMFILES%\AnthropicClaude\claude.exe",
            r"%APPDATA%\AnthropicClaude\claude.exe",
        ],
    )


async def mode_boulot():
    """Lance Claude, un terminal Claude Code (--dangerously-skip-permissions),
    VS Code, et de la musique Deezer en fond, en disposition à l'écran."""
    try:
        import win32gui, win32con, win32api
    except ImportError:
        return "pywin32 manquant — installez-le pour la disposition des fenêtres."

    def _trouver_hwnd(titres):
        found = [None]
        def cb(hwnd, _):
            if found[0]:
                return
            if win32gui.IsWindowVisible(hwnd):
                t = win32gui.GetWindowText(hwnd)
                if any(mot.lower() in t.lower() for mot in titres):
                    found[0] = hwnd
        win32gui.EnumWindows(cb, None)
        return found[0]

    await parler("Bien, je prépare votre espace de travail.")

    # ── 1. Musique Deezer en fond (PRIORITE — lancée en premier, en tâche
    #      de fond car deezer_lancer_playlist prend plusieurs secondes) ────
    lien_playlist = _boulot_playlist_lien()
    if lien_playlist:
        from deezer_controller import deezer_lancer_playlist, deezer_lien_vers_uri_app
        uri_musique = deezer_lien_vers_uri_app(lien_playlist) or lien_playlist
        asyncio.create_task(deezer_lancer_playlist(uri_musique, mode_aleatoire=True, minimiser_apres=True))

    # ── 2. Claude (app de bureau) ────────────────────────────
    _boulot_lancer_claude_desktop()
    time.sleep(0.3)

    # ── 3. Terminal Claude Code (--dangerously-skip-permissions) ─────────
    # Titre explicite "Agent CLI" (pas "Claude ...") pour ne pas être
    # confondu avec la fenêtre de l'app Claude lors de la recherche par
    # titre plus bas (les deux contiendraient sinon "claude").
    subprocess.Popen(
        'cmd /c start "Agent CLI" cmd /k "claude --dangerously-skip-permissions"',
        shell=True
    )
    # Claude Code renomme lui-même sa fenêtre une fois lancé (statut/
    # spinner dans la barre de titre), ce qui écrase le titre "Agent CLI"
    # posé par "start" — la rechercher par titre 7 secondes plus tard (au
    # moment de la disposition) échouait donc et la fenêtre restait mal
    # placée. On capture son hwnd tout de suite, tant que ce titre initial
    # tient encore, pour la repositionner directement par hwnd plus loin
    # (un hwnd reste valide même après un changement de titre).
    hwnd_agent_cli = None
    _fin_capture = time.time() + 3
    while time.time() < _fin_capture and not hwnd_agent_cli:
        hwnd_agent_cli = _trouver_hwnd(["Agent CLI"])
        if not hwnd_agent_cli:
            time.sleep(0.2)
    time.sleep(0.3)

    # ── 4. VS Code ────────────────────────────────────────────
    _boulot_lancer(
        "VS Code", ["Code.exe"],
        chemins_hints=[
            r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
            r"%PROGRAMFILES%\Microsoft VS Code\Code.exe",
        ],
    )
    time.sleep(0.3)

    await parler("Applications lancées, j'arrange votre espace dans quelques secondes.")
    time.sleep(7)

    # ── 5. Disposition : VS Code en moitié gauche, Claude et le
    #      terminal Claude Code empilés dans la moitié droite ───────────
    screen_w = win32api.GetSystemMetrics(0)
    screen_h = win32api.GetSystemMetrics(1)
    work_h   = screen_h - 48
    hw = screen_w // 2
    hh = work_h  // 2

    #  ┌──────────────────┬──────────────────┐
    #  │                  │  Claude          │
    #  │   VS Code        │  (haut droite)   │
    #  │   (moitié gauche)├──────────────────┤
    #  │                  │  Agent CLI       │
    #  │                  │  (bas droite)    │
    #  └──────────────────┴──────────────────┘
    disposition = [
        {"hwnd": None,           "titres": ["Visual Studio Code"], "pos": (0,  0,  hw, work_h)},
        {"hwnd": None,           "titres": ["Claude"],             "pos": (hw, 0,  hw, hh)},
        {"hwnd": hwnd_agent_cli, "titres": ["Agent CLI"],          "pos": (hw, hh, hw, hh)},
    ]

    ok = 0
    for item in disposition:
        hwnd = item["hwnd"] if item["hwnd"] and win32gui.IsWindow(item["hwnd"]) else _trouver_hwnd(item["titres"])
        if hwnd:
            x, y, w, h = item["pos"]
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetWindowPos(
                hwnd, win32con.HWND_TOP, x, y, w, h,
                win32con.SWP_SHOWWINDOW
            )
            time.sleep(0.2)
            ok += 1

    if ok == 3:
        return "Votre espace de travail est prêt, Kylian. Bonne journée !"
    return f"Espace prêt — {ok}/3 fenêtres positionnées. Musique lancée en fond."


# MODE GAME / ESPORT
# ==========================================

_URI_ROCKET_LEAGUE = (
    "com.epicgames.launcher://apps/"
    "9773aa1aa54f4f7b80e44bef04986cea%3A530145df28a24424923f5828cc9031a1%3ASugar"
    "?action=launch"
)
# Pas de "&silent=true" : en conditions réelles, le lancement silencieux
# laissait le launcher tourner en tâche de fond (process visible, aucune
# fenêtre) sans jamais démarrer le jeu — sans doute bloqué sur une étape
# (vérification/connexion) que le mode silencieux masque sans la débloquer.
# Sans ce flag, le launcher peut brièvement apparaître à l'écran, mais le
# jeu se lance bien (vérifié : processus RocketLeague.exe + RocketLeague_EAC
# démarrés avec succès).


def _lancer_rocket_league() -> bool:
    """Lance Rocket League via son URI Epic Games Launcher (jeu installé
    via Epic — même URI que le raccourci bureau "rocket league.url").

    Passe l'URI directement à EpicGamesLauncher.exe plutôt qu'à explorer.exe :
    ce dernier échoue silencieusement sur cette URI précise (le "&" dans sa
    query string "?action=launch&silent=true" casse le parsing interne
    d'explorer, contrairement aux URI simples comme deezer:// qui n'en ont
    pas) — vérifié en conditions réelles, aucun processus ne démarrait."""
    exe = _boulot_trouver_exe(["EpicGamesLauncher.exe"], _APPS_CATALOGUE["epic"]["hints"])
    if not exe:
        print("[GAME] EpicGamesLauncher.exe introuvable sur ce PC.")
        return False
    try:
        subprocess.Popen([exe, _URI_ROCKET_LEAGUE])
        return True
    except Exception as e:
        print(f"[GAME] Impossible de lancer Rocket League : {e}")
        return False


def _game_playlist_lien() -> str:
    """Lit à chaud le lien de la playlist phonk depuis jarvis_config.json."""
    try:
        import json
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jarvis_config.json")
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f).get("playlist_phonk_lien", "")
    except Exception:
        return ""


def _activer_focus_assist(mode: str = "priority") -> bool:
    """Active (mode="priority") ou désactive (mode="off") l'Assistant de
    concentration Windows, pour couper les notifications parasites (Discord,
    mail, etc.) pendant une session de jeu.

    Pas d'API publique officielle pour ça : Windows stocke ce réglage dans
    un blob binaire propriétaire (registre), dont on ne modifie que le nom
    du profil actif ("Unrestricted" ↔ "PriorityOnly", tous deux codés sur
    40 caractères UTF-16 — même longueur, donc l'échange ne décale pas le
    reste du blob). Fragile par nature : susceptible de casser si Microsoft
    change ce format dans une future mise à jour Windows. Échoue
    silencieusement (retourne False) plutôt que de faire planter le mode
    game si le blob ne correspond pas au format attendu.
    """
    import winreg

    profils = {
        "off": "Microsoft.QuietHoursProfile.Unrestricted",
        "priority": "Microsoft.QuietHoursProfile.PriorityOnly",
    }
    nouveau_profil = profils.get(mode)
    if not nouveau_profil:
        return False

    chemin = (r"Software\Microsoft\Windows\CurrentVersion\CloudStore\Store"
              r"\Cache\DefaultAccount\$$windows.data.notifications.quiethourssettings\Current")
    try:
        cle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, chemin, 0, winreg.KEY_READ | winreg.KEY_WRITE)
        data, type_valeur = winreg.QueryValueEx(cle, "Data")

        for ancien_nom in profils.values():
            ancien_bytes = ancien_nom.encode("utf-16-le")
            idx = data.find(ancien_bytes)
            if idx > 0 and data[idx - 1] == len(ancien_nom):
                nouveau_bytes = nouveau_profil.encode("utf-16-le")
                data = data[:idx - 1] + bytes([len(nouveau_profil)]) + nouveau_bytes + data[idx + len(ancien_bytes):]
                winreg.SetValueEx(cle, "Data", 0, type_valeur, data)
                winreg.CloseKey(cle)
                return True

        winreg.CloseKey(cle)
        return False
    except Exception as e:
        print(f"[GAME] Impossible de modifier l'Assistant de concentration : {e}")
        return False


async def mode_game():
    """Lance Discord, Rocket League, la playlist phonk sur l'application
    Deezer en fond, et active l'Assistant de concentration Windows pour
    couper les notifications parasites."""
    await parler("Bien reçu, je prépare votre session, Kylian.")

    # ── Musique phonk en fond (app desktop Deezer) ───────────────────────
    lien_playlist = _game_playlist_lien()
    if lien_playlist:
        from deezer_controller import deezer_lancer_playlist, deezer_lien_vers_uri_app
        uri_musique = deezer_lien_vers_uri_app(lien_playlist) or lien_playlist
        asyncio.create_task(deezer_lancer_playlist(uri_musique, mode_aleatoire=True, minimiser_apres=True))

    # ── Discord ────────────────────────────────────────────────────────
    info_discord = _APPS_CATALOGUE.get("discord")
    if info_discord:
        _boulot_lancer("Discord", info_discord["noms"], chemins_hints=info_discord["hints"])
    time.sleep(0.3)

    # ── Rocket League ─────────────────────────────────────────────────
    _lancer_rocket_league()

    # ── Coupe les notifications parasites ────────────────────────────
    _activer_focus_assist("priority")

    return "Mode compétition activé, Kylian. GG d'avance !"


# MODE CODE ROUGE
# ==========================================

_PROCESS_CODE_ROUGE = [
    "RocketLeague.exe", "RocketLeague_EAC.exe",
    "steam.exe", "steamwebhelper.exe",
    "EpicGamesLauncher.exe", "EpicWebHelper.exe", "EpicOnlineServicesUserHelper.exe",
    "Discord.exe",
]


async def mode_code_rouge() -> str:
    """Ferme d'un coup les jeux/launchers/Discord (liste ciblée volontairement
    restreinte — un vrai kill de tous les process risquerait de fermer
    JARVIS lui-même, l'explorateur Windows, ou d'autres applications avec du
    travail non sauvegardé)."""
    tues = _fermer_app(_PROCESS_CODE_ROUGE)
    return "Tout a été nettoyé, Monsieur." if tues else "Rien à fermer, tout était déjà calme, Monsieur."


# MODE CLUTCH
# ==========================================

async def mode_clutch() -> str:
    """Mute instantanément Discord et joue un bip discret — pas de longue
    phrase pour ne pas distraire en plein 1v1.

    Simule Ctrl+Alt+M : ce raccourci doit être configuré côté Discord comme
    "Basculer sourdine" (Paramètres utilisateur > Voix et vidéo > Raccourcis
    clavier) — Discord n'expose pas de mute programmatique en dehors de son
    système de raccourcis globaux."""
    try:
        import pyautogui
        pyautogui.hotkey('ctrl', 'alt', 'm')
    except Exception as e:
        print(f"[CLUTCH] Impossible d'envoyer le raccourci mute : {e}")
    try:
        import winsound
        winsound.Beep(880, 120)
    except Exception:
        pass
    return "Silence radio."


# MODE VICTOIRE
# ==========================================

async def mode_victoire() -> str:
    """Joue un petit son de victoire synthétisé (pas de fichier audio requis)."""
    try:
        import winsound
        for freq, duree in [(660, 100), (880, 100), (1046, 200)]:
            winsound.Beep(freq, duree)
    except Exception as e:
        print(f"[VICTOIRE] Impossible de jouer le son : {e}")
    return "Victoire enregistrée. Beau jeu, Monsieur."


# MODE INSTANT REPLAY / CLIP
# ==========================================

async def mode_clip() -> str:
    """Simule Alt+F10, le raccourci par défaut de l'Instant Replay NVIDIA
    ShadowPlay, pour sauvegarder les dernières secondes de gameplay.
    Nécessite qu'Instant Replay soit activé dans GeForce Experience (sans
    quoi la combinaison ne déclenche rien de visible)."""
    try:
        import pyautogui
        pyautogui.hotkey('alt', 'f10')
    except Exception as e:
        print(f"[CLIP] Impossible d'envoyer le raccourci ShadowPlay : {e}")
        return "Je n'ai pas réussi à déclencher l'enregistrement, Kylian."
    return "Action sauvegardée."

