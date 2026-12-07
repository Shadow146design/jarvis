# À faire en cours de projet : compiler l'installeur JARVIS

## 1. Installer Inno Setup (gratuit)
https://jrsoftware.org/isinfo.php → télécharger et installer "Inno Setup".

## 2. Cloner le repo proprement (important !)
Ne JAMAIS compiler depuis `C:\Program Files\JARVIS` (dossier personnel avec vraies clés API et vraies infos perso).
Toujours partir d'un clone propre depuis GitHub :

```
git clone https://github.com/Shadow146design/jarvis.git
```

## 3. Compiler
- Ouvrir `JARVIS_Setup.iss` (dans le dossier cloné) avec Inno Setup Compiler.
- Appuyer sur F9 (ou menu Build > Compile).
- Le fichier `JARVIS_Setup.exe` est généré dans le sous-dossier `Output/`.

## 4. Tester l'installeur
Lancer `Output\JARVIS_Setup.exe` : il doit demander prénom, âge, ville, mot de réveil et voix,
puis installer les dépendances automatiquement (via `install.bat`).

## Rappel
- Les clés API ne sont jamais demandées dans l'installeur : à remplir à la main dans `.env` après installation.
- Si on veut changer les questions posées (page `InfoPage` / `VoicePage`), c'est dans la section `[Code]` de `JARVIS_Setup.iss`.
