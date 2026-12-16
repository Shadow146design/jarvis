"""
leboncoin_listing_agent.py
---------------------------
Module autonome de génération d'annonces Leboncoin.

Rôle : l'utilisateur envoie une ou plusieurs PHOTOS de l'article (entrée
principale). L'agent analyse les photos avec Gemini Vision pour identifier
l'objet, son état visuel, sa marque, sa catégorie... Il ne pose une question
que pour ce qui n'est pas déductible d'une photo (typiquement le prix), ou
pour lever une ambiguïté. Affiche ensuite un récapitulatif de validation.

Point d'entrée principal : traiter_photos(chemins_images, texte_complementaire).
traiter_message() reste disponible pour répondre aux questions de relance ou
faire des corrections en langage naturel une fois la fiche en cours.

Interface graphique : voir leboncoin_gui.py (fenêtre pywebview qui pilote
cet agent -- ce fichier n'a aucune dépendance vers l'UI, il reste utilisable
tel quel en standalone, voir le bloc __main__ en bas).

Ce module NE PUBLIE RIEN automatiquement sur Leboncoin : il produit une fiche
validée que l'utilisateur peut ensuite utiliser pour remplir l'annonce
(manuellement ou via un script de pré-remplissage séparé, à construire
dans une étape suivante).
"""

import json
import os
from dataclasses import dataclass, field, asdict
from typing import Optional

import google.generativeai as genai
from PIL import Image


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# NOTE INTÉGRATION JARVIS : gemini-2.0-flash n'est plus garanti disponible sur
# la clé utilisée par ce projet -- main2.py (voir son commentaire du
# 07/09/2026 juste au-dessus de MODELS_LIST) a dû basculer vers des modèles
# plus récents après que 1.5/2.0/2.5-flash sont devenus indisponibles pour ce
# compte. On reprend ici le même modèle que celui vérifié fonctionnel par
# main2.py (CHOSEN_MODEL = MODELS_LIST[0]) pour éviter un 404 silencieux.
# A ajuster si main2.py change à nouveau de modèle par défaut.
GEMINI_MODEL = "gemini-3.5-flash"

# Champs qu'on considère "indispensables" avant de pouvoir générer une fiche complète.
# Adapte cette liste selon ce que tu juges critique pour Leboncoin.
CHAMPS_REQUIS = ["objet", "etat", "prix"]

# Familles de catégories réelles de Leboncoin (niveau racine du site).
# Sert à contraindre Gemini pour éviter qu'il invente des catégories qui n'existent pas.
CATEGORIES_LEBONCOIN = [
    "Véhicules", "Équipement auto-moto", "Immobilier", "Multimédia",
    "Maison & Jardin", "Mode", "Loisirs", "Famille", "Animaux",
    "Emploi", "Services", "Vacances", "Matériel professionnel",
]

# États standards Leboncoin utilisés dans les prompts ci-dessous. Exposé en
# constante (au lieu de rester caché dans les prompts) pour que leboncoin_gui.py
# puisse afficher ces 4 choix sous forme de boutons cliquables plutôt que de
# faire retaper la valeur à l'utilisateur.
ETATS_LEBONCOIN = ["Neuf", "Très bon état", "Bon état", "État satisfaisant"]


# ---------------------------------------------------------------------------
# Structure de données d'une annonce
# ---------------------------------------------------------------------------

@dataclass
class FicheAnnonce:
    objet: Optional[str] = None
    categorie: Optional[str] = None
    sous_categorie: Optional[str] = None
    titre: Optional[str] = None
    description: Optional[str] = None
    prix: Optional[float] = None
    etat: Optional[str] = None
    marque: Optional[str] = None
    autres_details: dict = field(default_factory=dict)

    def champs_manquants(self) -> list[str]:
        manquants = []
        for champ in CHAMPS_REQUIS:
            if getattr(self, champ) in (None, ""):
                manquants.append(champ)
        return manquants

    def est_complete(self) -> bool:
        return len(self.champs_manquants()) == 0

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Agent principal
# ---------------------------------------------------------------------------

class LeboncoinListingAgent:
    def __init__(self, api_key: Optional[str] = None):
        api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise ValueError(
                "Clé API Gemini manquante. Passe api_key= ou définis GEMINI_API_KEY."
            )
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(GEMINI_MODEL)
        self.fiche = FicheAnnonce()
        self._historique_utilisateur: list[str] = []

    # -- Étape 1 (entrée principale) : analyser les photos de l'article --

    def traiter_photos(self, chemins_images: list[str], texte_complementaire: str = "") -> dict:
        """
        Analyse une ou plusieurs photos de l'article à vendre et remplit
        la fiche automatiquement (objet, catégorie, état visuel, marque...).

        chemins_images : chemins locaux vers les fichiers image (jpg/png).
        texte_complementaire : note optionnelle envoyée en même temps que
            les photos (ex: "j'aimerais le vendre 15 euros").

        Le prix n'est jamais déduit d'une photo : s'il n'est pas donné dans
        texte_complementaire, une question sera posée pour l'obtenir.
        """
        images = [Image.open(chemin) for chemin in chemins_images]
        prompt = self._construire_prompt_extraction_photos(texte_complementaire)
        reponse = self.model.generate_content([prompt, *images])
        donnees = self._parser_json(reponse.text)
        self._fusionner_donnees(donnees)

        if texte_complementaire:
            self._historique_utilisateur.append(texte_complementaire)

        if not self.fiche.est_complete():
            question = self._generer_question_relance()
            return {"status": "question", "question": question}

        self._finaliser_fiche()
        return {
            "status": "recap",
            "fiche": self.fiche.to_dict(),
            "texte_recap": self.formater_recap(),
        }

    def _construire_prompt_extraction_photos(self, texte_complementaire: str) -> str:
        note = f'\nNote de l\'utilisateur envoyée avec les photos : "{texte_complementaire}"' if texte_complementaire else ""
        liste_categories = ", ".join(CATEGORIES_LEBONCOIN)
        return f"""Tu regardes une ou plusieurs photos d'un article à vendre sur Leboncoin.
Analyse-les pour identifier précisément l'objet, son état visuel apparent,
sa marque si un logo/étiquette est visible, et sa catégorie Leboncoin la
plus probable. Base-toi uniquement sur ce que tu vois.{note}

Réponds UNIQUEMENT avec un objet JSON (aucun texte autour, pas de markdown) :
{{
  "objet": "nom court et précis de l'objet identifié sur les photos",
  "categorie": "choisis UNIQUEMENT parmi cette liste exacte de familles Leboncoin : {liste_categories}",
  "sous_categorie": "sous-catégorie si déductible",
  "etat": "état visuel estimé, un de : Neuf / Très bon état / Bon état / État satisfaisant (null si vraiment impossible à juger)",
  "marque": "marque visible sur les photos (logo, étiquette) ou null si aucune n'est visible",
  "prix": null,
  "autres_details": {{"couleur": "...", "matiere_si_visible": "..."}}
}}

Le prix ne peut jamais être déduit d'une photo : laisse ce champ à null,
sauf si la note utilisateur ci-dessus en mentionne un explicitement."""

    # -- Étape 2 : répondre aux questions de relance / corrections -------

    def traiter_message(self, message_utilisateur: str) -> dict:
        """
        Traite un message utilisateur (description initiale ou réponse
        à une question de relance) et met à jour la fiche en cours.

        Retourne un dict avec soit :
          - {"status": "question", "question": "..."}  s'il manque des infos
          - {"status": "recap", "fiche": {...}, "texte_recap": "..."} si complet
        """
        self._historique_utilisateur.append(message_utilisateur)

        prompt = self._construire_prompt_extraction(message_utilisateur)
        reponse = self.model.generate_content(prompt)
        donnees = self._parser_json(reponse.text)

        self._fusionner_donnees(donnees)

        if not self.fiche.est_complete():
            question = self._generer_question_relance()
            return {"status": "question", "question": question}

        # Fiche complète -> génération titre/description optimisés
        self._finaliser_fiche()
        return {
            "status": "recap",
            "fiche": self.fiche.to_dict(),
            "texte_recap": self.formater_recap(),
        }

    # -- Construction des prompts ----------------------------------------

    def _construire_prompt_extraction(self, message: str) -> str:
        contexte = "\n".join(self._historique_utilisateur[:-1])
        fiche_actuelle = json.dumps(self.fiche.to_dict(), ensure_ascii=False)
        liste_categories = ", ".join(CATEGORIES_LEBONCOIN)
        return f"""Tu extrais des informations structurées pour une annonce Leboncoin
à partir d'un message utilisateur en français.

Fiche déjà connue à ce stade : {fiche_actuelle}

Contexte de la conversation précédente (s'il y en a) :
{contexte or "(aucun)"}

Nouveau message de l'utilisateur :
"{message}"

Cas particulier IMPORTANT : si l'utilisateur demande une estimation ou te
laisse décider du prix (ex: "estime-le", "propose un prix", "je sais pas,
à toi de voir", "combien tu penses ?"), NE redemande PAS le prix — propose
toi-même un prix de revente réaliste en euros, cohérent avec l'objet, la
marque et l'état déjà connus dans la fiche, et remplis directement le champ
"prix" avec ce nombre.

Réponds UNIQUEMENT avec un objet JSON (aucun texte autour, pas de markdown),
avec les clés suivantes (laisse une clé absente ou null si l'info n'est pas donnée) :
{{
  "objet": "nom court de l'objet vendu",
  "categorie": "choisis UNIQUEMENT parmi cette liste exacte de familles Leboncoin : {liste_categories}",
  "sous_categorie": "sous-catégorie si déductible",
  "prix": nombre en euros ou null,
  "etat": "un des 4 états Leboncoin standards : Neuf / Très bon état / Bon état / État satisfaisant",
  "marque": "marque si mentionnée ou null",
  "autres_details": {{"clé libre": "valeur"}}
}}
"""

    def _generer_question_relance(self) -> str:
        manquants = self.fiche.champs_manquants()
        prompt = f"""L'utilisateur décrit un objet à vendre sur Leboncoin.
Voici ce qu'on sait déjà : {json.dumps(self.fiche.to_dict(), ensure_ascii=False)}

Il manque ces informations : {manquants}

Pose UNE seule question courte et naturelle en français pour obtenir
l'information manquante la plus prioritaire (dans l'ordre : objet, etat, prix).
Réponds uniquement avec la question, sans préambule."""
        reponse = self.model.generate_content(prompt)
        return reponse.text.strip()

    def _finaliser_fiche(self) -> None:
        prompt = f"""Voici les infos d'une annonce Leboncoin :
{json.dumps(self.fiche.to_dict(), ensure_ascii=False)}

Génère un titre accrocheur (max 60 caractères, sans emoji, sans majuscules
excessives) et une description vendeuse et honnête (100-300 caractères,
qui reprend l'état et les caractéristiques clés).

Réponds UNIQUEMENT avec un JSON : {{"titre": "...", "description": "..."}}"""
        reponse = self.model.generate_content(prompt)
        donnees = self._parser_json(reponse.text)
        self.fiche.titre = donnees.get("titre", self.fiche.titre)
        self.fiche.description = donnees.get("description", self.fiche.description)

    # -- Utilitaires -------------------------------------------------------

    def _fusionner_donnees(self, donnees: dict) -> None:
        for cle, valeur in donnees.items():
            if valeur in (None, "", {}):
                continue
            if cle == "autres_details" and isinstance(valeur, dict):
                self.fiche.autres_details.update(valeur)
            elif hasattr(self.fiche, cle):
                setattr(self.fiche, cle, valeur)

    @staticmethod
    def _parser_json(texte: str) -> dict:
        texte = texte.strip()
        # Gemini renvoie parfois le JSON entouré de ```json ... ```
        if texte.startswith("```"):
            texte = texte.strip("`")
            texte = texte.split("\n", 1)[-1] if texte.lower().startswith("json") else texte
        try:
            return json.loads(texte)
        except json.JSONDecodeError:
            return {}

    def formater_recap(self) -> str:
        f = self.fiche
        return (
            "📋 RÉCAPITULATIF DE L'ANNONCE\n"
            "─────────────────────────────\n"
            f"Titre       : {f.titre}\n"
            f"Catégorie   : {f.categorie or '—'} / {f.sous_categorie or '—'}\n"
            f"Marque      : {f.marque or '—'}\n"
            f"État        : {f.etat}\n"
            f"Prix        : {f.prix} €\n"
            f"Description : {f.description}\n"
            "─────────────────────────────\n"
            "Dis \"valide\" pour confirmer, ou précise ce que tu veux changer "
            "(ex: \"le prix c'est 20€\")."
        )

    def appliquer_correction(self, instruction: str) -> str:
        """Permet de dire 'change le prix à 20€' et met à jour la fiche."""
        prompt = f"""Fiche actuelle : {json.dumps(self.fiche.to_dict(), ensure_ascii=False)}

L'utilisateur demande cette correction : "{instruction}"

Réponds UNIQUEMENT avec un JSON contenant les champs à modifier
(mêmes clés que la fiche), avec uniquement les valeurs qui changent."""
        reponse = self.model.generate_content(prompt)
        donnees = self._parser_json(reponse.text)
        self._fusionner_donnees(donnees)
        return self.formater_recap()

    def reset(self) -> None:
        self.fiche = FicheAnnonce()
        self._historique_utilisateur = []


# ---------------------------------------------------------------------------
# Mode standalone (test rapide en ligne de commande)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent = LeboncoinListingAgent()  # nécessite GEMINI_API_KEY dans l'environnement

    # Exemple d'utilisation avec des photos :
    #   resultat = agent.traiter_photos(["photo1.jpg", "photo2.jpg"], "je le vends 15 euros")
    #   print(resultat["question"] if resultat["status"] == "question" else resultat["texte_recap"])
    #
    # Le bloc ci-dessous simule la suite en texte (réponses aux questions / corrections) :

    print("Mode texte de secours — en réel, l'entrée principale est traiter_photos().")
    print("Décris l'objet à vendre (ou 'quit' pour sortir) :")
    while True:
        msg = input("> ")
        if msg.lower() in ("quit", "exit"):
            break

        if agent.fiche.est_complete():
            # On est déjà au stade récap -> on traite comme une correction
            if msg.strip().lower() == "valide":
                print("\n✅ Fiche validée, prête à être utilisée.")
                print(json.dumps(agent.fiche.to_dict(), ensure_ascii=False, indent=2))
                break
            print(agent.appliquer_correction(msg))
            continue

        resultat = agent.traiter_message(msg)
        if resultat["status"] == "question":
            print(resultat["question"])
        else:
            print("\n" + resultat["texte_recap"])
