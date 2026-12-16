# JARVIS Launcher

Un launcher dans le style des launchers de jeux. Il sert à installer JARVIS, le mettre à jour automatiquement, vérifier et réparer ses fichiers. Il contient aussi un **panneau Administration** pour publier des mises à jour sans aucune commande git.

## Collègues

1. Téléchargez **JARVIS_Launcher.exe** une seule fois, depuis https://github.com/Shadow146design/jarvis/releases/latest
2. Ouvrez-le, puis cliquez sur **INSTALLER**.
3. Ensuite, tout est automatique. Dès qu'un administrateur publie une version, le launcher l'installe. Il revérifie toutes les 10 minutes et à chaque ouverture.

- **Vérifier et réparer** (menu `…` de la tuile, ou fiche JARVIS) : un fichier manquant est retéléchargé. Un fichier abîmé est sauvegardé dans `.launcher_backup\`, puis réécrit.
- Vos fichiers personnels ne sont jamais écrasés : `.env`, `jarvis_config.json`, conversations, `ObsidianVault`, `venv`…
- Depuis la fiche JARVIS, vous pouvez installer n'importe quelle version précédente.

## Administrateurs réseau / cyber

### Se connecter
1. Le propriétaire du dépôt vous ajoute : https://github.com/Shadow146design/jarvis/settings/access, puis **Add people**. Acceptez ensuite l'invitation sur https://github.com/Shadow146design/jarvis/invitations
2. Créez votre propre jeton avec **votre** compte GitHub : https://github.com/settings/tokens/new?scopes=repo,workflow&description=JARVIS%20Launcher (les cases `repo` et `workflow` sont déjà cochées).
3. Dans le launcher, allez dans **Administration**, collez le jeton, puis cliquez sur **Se connecter**.

Ne partagez jamais votre jeton : chaque admin a le sien, et son nom apparaît dans les rapports. Le jeton est chiffré avec Windows (DPAPI) : il n'est lisible que par votre session Windows.

### Publier une mise à jour
1. **Version de départ** : en général la dernière. Vous pouvez aussi partir d'une ancienne version. Le bouton **Télécharger dans un espace de travail** copie cette version dans `Documents\JARVIS_Admin\vX.Y\` pour que vous la modifiiez.
2. **Fichiers** : glissez vos fichiers dans la fenêtre, ou un dossier JARVIS complet.
   - Si vous glissez un dossier complet, le launcher compare chaque fichier à la version de départ. Il coche automatiquement les fichiers modifiés ou nouveaux, et propose ceux qui ont été supprimés.
   - Un fichier personnel (`.env`, config, conversations…) ou un fichier qui contient une clé API ou un jeton est **bloqué** : il ne peut pas partir.
3. **Rapport** (obligatoire) : le nom, le numéro de version (proposé automatiquement), le type, ce qui a changé, pourquoi, les tests effectués et les risques. Les champs sont pré-remplis, il suffit de les compléter.
4. **Publier**. Le rapport s'affiche dans les notes de version du launcher et il est archivé dans `rapports/vX.Y.md` sur GitHub. GitHub Actions recompile ensuite `JARVIS_Launcher.exe` et l'ajoute à la version.

Cochez **beta** pour faire tester une version d'abord : seuls les postes qui ont activé « Versions beta » la reçoivent.

### Si une version est ratée
Dans **Administration > Versions publiées**, toutes les versions sont conservées.

| Action | Effet |
|---|---|
| **Retirer** | La version est cachée. Les postes reviennent automatiquement à la version publique précédente. |
| **Republier** | Le contenu d'une ancienne version devient une nouvelle version officielle (ex. v1.4 = retour à v1.2). Une raison est demandée. |
| **Passer en beta / Rendre publique** | Change qui reçoit la version. |
| **Travailler dessus** | Télécharge cette version dans un espace de travail pour repartir de ses idées. |

## Supervision du parc

L'onglet **Supervision** montre tous les postes qui utilisent JARVIS : état en ligne, version installée, si JARVIS tourne, et les jauges CPU / mémoire / disque en direct.

Comment ça marche : chaque launcher envoie un « signe de vie » à un petit serveur. Par défaut, chaque poste héberge le sien en local (`127.0.0.1:8777`) et se voit donc lui-même.

Pour voir **tous les postes ensemble** :
1. Sur un poste « serveur » (allumé, par exemple le tien), laissez **Héberger le serveur de parc** activé, dans Paramètres. Notez son adresse IP locale (`ipconfig`).
2. Sur les autres postes, dans Paramètres > **Adresse du serveur de parc**, mettez `http://IP-DU-SERVEUR:8777` et décochez l'hébergement.
3. Donnez un **nom de poste** à chacun pour s'y retrouver.

Cela marche sur un même réseau (bureau, maison). Entre deux réseaux différents, il faudrait ouvrir le port 8777 ou passer par un vrai serveur. Aucune donnée n'est envoyée à l'extérieur : tout reste entre vos postes.

### Mettre à jour le launcher lui-même
1. Modifiez `launcher/`.
2. Augmentez `LAUNCHER_VERSION` dans `jarvis_launcher.py` **et** `launcher_version` dans `.jarvis-launcher.json`.
3. Publiez.

Les launchers installés affichent alors un bandeau « Mettre à jour le launcher ».

### Sécurité
- Chaque fichier téléchargé est contrôlé avec son empreinte git avant d'être écrit. Les chemins qui sortiraient du dossier d'installation (`..`, chemins absolus) sont refusés.
- Seul HTTPS vers `api.github.com` et `raw.githubusercontent.com` est utilisé.
- Les droits de publication sont ceux de GitHub : seul un compte qui a l'écriture sur le dépôt peut publier.
- L'exe n'est pas signé : SmartScreen affiche un avertissement au premier lancement.
- Mode sans interface, pour un script ou une GPO : `JARVIS_Launcher.exe --verifier`.

### Compiler l'exe à la main
`launcher\build_launcher.bat` produit `launcher\dist\JARVIS_Launcher.exe`. Il faut Python 3.10 ou plus récent.
