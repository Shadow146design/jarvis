# -*- coding: utf-8 -*-
"""
leboncoin_gui.py
-----------------
Interface graphique locale (fenêtre pywebview) pour le générateur d'annonces
Leboncoin piloté par leboncoin_listing_agent.py.

Reprend le langage visuel déjà utilisé sur les autres fenêtres J.A.R.V.I.S
(secure_browser.py, boot_sequence.html, frontend/src/style.css) : fond
sombre, grille et ligne de scan en fond, coins HUD, accents néon cyan
#00e5ff avec halos, plus un vert #00ff88 pour "Valider" et un rouge #ff3b30
pour "Modifier" -- ce sont exactement les couleurs de succès/danger déjà
utilisées par les boutons ANCRER/fermer de secure_browser.py, pas une
nouvelle charte inventée pour l'occasion.

Ce module NE PUBLIE RIEN sur Leboncoin : "Valider" exporte simplement la
fiche en JSON + texte dans exports_leboncoin/. L'automatisation du dépôt
sur Leboncoin est une étape séparée, volontairement absente d'ici.

Deux façons de le lancer :
  - Intégré à J.A.R.V.I.S : main2.py appelle trigger_leboncoin_gui() dans un
    thread pendant que sa boucle pywebview principale tourne déjà (exactement
    le même schéma que secure_browser.trigger_browser).
  - Standalone : `python leboncoin_gui.py` (ou LANCER_ANNONCE_LEBONCOIN.bat)
    ouvre directement la fenêtre, sans lancer tout J.A.R.V.I.S.
"""

import os
import re
import json
import time
import threading

import webview

from leboncoin_listing_agent import LeboncoinListingAgent, ETATS_LEBONCOIN

APP_DIR = os.path.dirname(os.path.abspath(__file__))
EXPORTS_DIR = os.path.join(APP_DIR, "exports_leboncoin")

_window = None
_agent_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Pont Python <-> JS (window.pywebview.api.*)
# ---------------------------------------------------------------------------

class LeboncoinAPI:
    def __init__(self):
        self.agent = None
        self._erreur_init = None
        try:
            self.agent = LeboncoinListingAgent()
        except Exception as exc:
            self._erreur_init = str(exc)

    def pret(self):
        """Vérifié au chargement de la fenêtre : la clé GEMINI_API_KEY
        (variable d'environnement, jamais en dur) doit être présente."""
        if self._erreur_init:
            return {"ok": False, "erreur": self._erreur_init}
        return {"ok": True}

    def choisir_photos(self):
        """Ouvre le sélecteur de fichiers natif Windows (bouton Parcourir)."""
        if not _window:
            return []
        chemins = _window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=True,
            file_types=("Images (*.jpg;*.jpeg;*.png;*.webp;*.bmp)",),
        )
        return list(chemins) if chemins else []

    def analyser_photos(self, chemins_images, texte_complementaire=""):
        with _agent_lock:
            try:
                resultat = self.agent.traiter_photos(list(chemins_images or []), texte_complementaire or "")
                return self._enrichir(resultat)
            except Exception as exc:
                return {"status": "erreur", "message": str(exc)}

    def envoyer_message(self, message):
        with _agent_lock:
            try:
                resultat = self.agent.traiter_message(message)
                return self._enrichir(resultat)
            except Exception as exc:
                return {"status": "erreur", "message": str(exc)}

    def corriger(self, instruction):
        """Utilisé par le bouton 'Modifier' de l'écran récap : repasse par
        traiter_message() -- la correction est un message utilisateur comme
        un autre, et cela permet aussi de rouvrir une question si la
        correction rend la fiche incomplète (ex: 'en fait c'est pas un vélo
        mais une trottinette')."""
        return self.envoyer_message(instruction)

    def _enrichir(self, resultat):
        """Ajoute au retour brut de l'agent l'info dont l'UI a besoin pour
        savoir si la prochaine question doit s'afficher en boutons (état) ou
        en champ libre -- sans toucher à leboncoin_listing_agent.py."""
        resultat = dict(resultat)
        manquants = self.agent.fiche.champs_manquants()
        resultat["champ_prioritaire"] = manquants[0] if manquants else None
        resultat["etats_possibles"] = ETATS_LEBONCOIN
        return resultat

    def valider(self):
        """N'envoie rien sur Leboncoin : exporte juste la fiche finale
        (JSON + texte) sur le disque local."""
        with _agent_lock:
            try:
                os.makedirs(EXPORTS_DIR, exist_ok=True)
                horodatage = time.strftime("%Y%m%d_%H%M%S")
                slug = re.sub(r"[^a-z0-9]+", "-", (self.agent.fiche.objet or "annonce").lower()).strip("-") or "annonce"
                base = os.path.join(EXPORTS_DIR, f"{horodatage}_{slug}")

                chemin_json = base + ".json"
                with open(chemin_json, "w", encoding="utf-8") as f:
                    json.dump(self.agent.fiche.to_dict(), f, ensure_ascii=False, indent=2)

                chemin_txt = base + ".txt"
                with open(chemin_txt, "w", encoding="utf-8") as f:
                    f.write(self.agent.formater_recap())

                return {"ok": True, "json": chemin_json, "txt": chemin_txt}
            except Exception as exc:
                return {"ok": False, "erreur": str(exc)}

    def nouvelle_annonce(self):
        with _agent_lock:
            self.agent.reset()
        return {"ok": True}

    def fermer(self):
        fermer_fenetre()


# ---------------------------------------------------------------------------
# Fenêtre pywebview
# ---------------------------------------------------------------------------

def trigger_leboncoin_gui():
    """Ouvre (ou remet au premier plan) la fenêtre du générateur d'annonces.
    Appel prévu depuis un thread -- ne bloque jamais l'appelant."""
    global _window
    if _window is not None:
        try:
            _window.show()
            return
        except Exception:
            _window = None

    _window = webview.create_window(
        title="Annonce Leboncoin — J.A.R.V.I.S",
        html=HTML_TEMPLATE,
        width=900,
        height=780,
        min_size=(760, 620),
        background_color="#050508",
        js_api=LeboncoinAPI(),
    )
    _window.events.closed += _on_closed


def _on_closed():
    global _window
    _window = None


def fermer_fenetre():
    global _window
    if _window is not None:
        try:
            _window.destroy()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Interface (HTML + CSS + JS auto-suffisants, même approche que secure_browser.py)
# ---------------------------------------------------------------------------

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<title>Annonce Leboncoin — J.A.R.V.I.S</title>
<style>
  :root{
    --bg:#050508;
    --panel:#0a0a12;
    --panel2:#0d0d18;
    --cyan:#00e5ff;
    --cyan-dim:rgba(0,229,255,0.35);
    --green:#00ff88;
    --red:#ff3b30;
    --text:#e8f6ff;
    --text-dim:#7fa8b3;
  }
  *{ box-sizing:border-box; }
  html,body{
    margin:0; padding:0; width:100%; height:100%;
    background:var(--bg);
    color:var(--text);
    font-family:'Segoe UI', Arial, sans-serif;
    overflow:hidden;
    user-select:none;
  }
  body::before{
    content:''; position:fixed; inset:0; pointer-events:none;
    background-image:
      linear-gradient(rgba(0,229,255,0.025) 1px, transparent 1px),
      linear-gradient(90deg, rgba(0,229,255,0.025) 1px, transparent 1px);
    background-size:42px 42px;
  }
  body::after{
    content:''; position:fixed; top:-5%; left:0; width:100%; height:2px; pointer-events:none;
    background:linear-gradient(90deg, transparent 0%, rgba(0,229,255,0.55) 50%, transparent 100%);
    animation:scan 5s linear infinite;
  }
  @keyframes scan{ 0%{top:-3%;} 100%{top:103%;} }

  .app-frame{
    position:fixed; inset:14px;
    border:1px solid rgba(0,229,255,0.18);
    background:rgba(8,8,14,0.55);
    box-shadow:0 0 40px rgba(0,229,255,0.06), inset 0 0 30px rgba(0,229,255,0.03);
    display:flex; flex-direction:column;
  }
  .corner{ position:absolute; width:20px; height:20px; pointer-events:none; }
  .tl{ top:-1px; left:-1px; border-top:2px solid var(--cyan); border-left:2px solid var(--cyan); }
  .tr{ top:-1px; right:-1px; border-top:2px solid var(--cyan); border-right:2px solid var(--cyan); }
  .bl{ bottom:-1px; left:-1px; border-bottom:2px solid var(--cyan); border-left:2px solid var(--cyan); }
  .br{ bottom:-1px; right:-1px; border-bottom:2px solid var(--cyan); border-right:2px solid var(--cyan); }

  /* -- barre de titre -- */
  .titlebar{
    display:flex; align-items:center; justify-content:space-between;
    padding:14px 20px; border-bottom:1px solid rgba(0,229,255,0.18);
    -webkit-app-region:drag;
  }
  .titlebar h1{
    margin:0; font-family:'Courier New', monospace; font-size:15px; letter-spacing:4px;
    color:var(--cyan); text-transform:uppercase;
    text-shadow:0 0 12px rgba(0,229,255,0.6);
  }
  .titlebar .sous-titre{ font-size:10px; letter-spacing:2px; color:var(--text-dim); margin-top:3px; }
  .btn-fermer{
    -webkit-app-region:no-drag;
    width:28px; height:28px; border-radius:4px; cursor:pointer;
    background:rgba(255,59,48,0.08); border:1px solid var(--red); color:var(--red);
    display:flex; align-items:center; justify-content:center; font-size:13px;
    transition:all .15s;
  }
  .btn-fermer:hover{ background:var(--red); color:#000; box-shadow:0 0 18px rgba(255,59,48,0.5); }

  .contenu{ flex:1; min-height:0; position:relative; }
  .ecran{ position:absolute; inset:0; padding:22px; overflow-y:auto; display:none; }
  .ecran.actif{ display:flex; flex-direction:column; gap:16px; }

  h2.titre-etape{
    margin:0; font-family:'Courier New', monospace; font-size:12px; letter-spacing:3px;
    color:var(--text-dim); text-transform:uppercase;
  }

  /* -- panneaux generiques (profondeur / relief) -- */
  .panneau{
    position:relative;
    background:linear-gradient(180deg, var(--panel2), var(--panel));
    border:1px solid rgba(0,229,255,0.16);
    box-shadow:0 8px 22px rgba(0,0,0,0.5), inset 0 0 14px rgba(0,229,255,0.03);
    border-radius:6px;
    padding:18px;
  }

  /* -- écran 1 : dépôt de photos -- */
  .dropzone{
    flex:1; min-height:180px;
    border:2px dashed rgba(0,229,255,0.28);
    border-radius:8px;
    display:flex; flex-direction:column; align-items:center; justify-content:center;
    gap:12px; text-align:center; padding:20px;
    transition:all .15s;
    background:rgba(0,229,255,0.02);
  }
  .dropzone.survol{ border-color:var(--cyan); background:rgba(0,229,255,0.06); box-shadow:0 0 30px rgba(0,229,255,0.15) inset; }
  .dropzone .icone{ font-size:34px; opacity:.7; }
  .dropzone .consigne{ color:var(--text-dim); font-size:13px; }

  .vignettes{ display:flex; flex-wrap:wrap; gap:10px; margin-top:4px; }
  .vignette{
    position:relative; width:74px; height:74px; border-radius:6px; overflow:hidden;
    border:1px solid rgba(0,229,255,0.3); box-shadow:0 4px 10px rgba(0,0,0,0.5);
  }
  .vignette img{ width:100%; height:100%; object-fit:cover; display:block; }
  .vignette .retirer{
    position:absolute; top:2px; right:2px; width:18px; height:18px; border-radius:50%;
    background:rgba(255,59,48,0.85); color:#fff; font-size:11px; line-height:18px; text-align:center;
    cursor:pointer;
  }

  label.champ-label{ font-size:11px; letter-spacing:1.5px; color:var(--text-dim); text-transform:uppercase; display:block; margin-bottom:6px; }
  input[type=text], textarea{
    width:100%; background:rgba(255,255,255,0.03); border:1px solid rgba(0,229,255,0.25);
    border-radius:5px; color:var(--text); padding:10px 12px; font-size:13px; font-family:inherit;
    outline:none; transition:border-color .15s, box-shadow .15s;
  }
  input[type=text]:focus, textarea:focus{ border-color:var(--cyan); box-shadow:0 0 14px rgba(0,229,255,0.25); }
  textarea{ resize:vertical; min-height:64px; }

  /* -- boutons -- */
  .btn{
    cursor:pointer; border-radius:6px; padding:11px 22px; font-size:13px; font-weight:600;
    letter-spacing:0.5px; border:1px solid transparent; transition:all .15s;
    display:inline-flex; align-items:center; justify-content:center; gap:8px;
  }
  .btn:disabled{ opacity:.35; cursor:not-allowed; }
  .btn-cyan{
    background:rgba(0,229,255,0.08); border-color:var(--cyan); color:var(--cyan);
    box-shadow:0 4px 14px rgba(0,229,255,0.08);
  }
  .btn-cyan:hover:not(:disabled){ background:var(--cyan); color:#001217; box-shadow:0 0 24px rgba(0,229,255,0.55); transform:translateY(-1px); }
  .btn-green{
    background:rgba(0,255,136,0.08); border-color:var(--green); color:var(--green);
    box-shadow:0 4px 14px rgba(0,255,136,0.08);
  }
  .btn-green:hover:not(:disabled){ background:var(--green); color:#00190d; box-shadow:0 0 26px rgba(0,255,136,0.55); transform:translateY(-1px); }
  .btn-red{
    background:rgba(255,59,48,0.08); border-color:var(--red); color:var(--red);
    box-shadow:0 4px 14px rgba(255,59,48,0.08);
  }
  .btn-red:hover:not(:disabled){ background:var(--red); color:#1a0000; box-shadow:0 0 26px rgba(255,59,48,0.5); transform:translateY(-1px); }
  .btn-ghost{ background:transparent; border-color:rgba(255,255,255,0.15); color:var(--text-dim); }
  .btn-ghost:hover:not(:disabled){ border-color:var(--cyan); color:var(--cyan); }
  .btn-large{ padding:15px 26px; font-size:14px; }

  .rangee-boutons{ display:flex; gap:12px; flex-wrap:wrap; }
  .rangee-boutons.droite{ justify-content:flex-end; }

  /* -- écran 2 : chat -- */
  .fil-chat{ flex:1; min-height:0; overflow-y:auto; display:flex; flex-direction:column; gap:12px; padding-right:4px; }
  .msg{ max-width:78%; padding:11px 14px; border-radius:8px; font-size:13px; line-height:1.5; animation:apparition .2s ease-out; }
  @keyframes apparition{ from{ opacity:0; transform:translateY(6px);} to{ opacity:1; transform:translateY(0);} }
  .msg .role{ font-family:'Courier New', monospace; font-size:9px; letter-spacing:2px; opacity:.65; display:block; margin-bottom:5px; text-transform:uppercase; }
  .msg.ia{
    align-self:flex-start; background:var(--panel2); border-left:3px solid var(--cyan);
    box-shadow:0 4px 14px rgba(0,0,0,0.4);
  }
  .msg.user{
    align-self:flex-end; background:rgba(0,229,255,0.1); border:1px solid rgba(0,229,255,0.25);
    text-align:right;
  }
  .msg.erreur{ align-self:flex-start; background:rgba(255,59,48,0.1); border-left:3px solid var(--red); color:#ffb3ad; }

  .zone-reponse{ display:flex; flex-direction:column; gap:10px; }
  .choix-etats{ display:flex; flex-wrap:wrap; gap:10px; }
  .pilule{
    cursor:pointer; padding:9px 18px; border-radius:999px; font-size:12.5px;
    border:1px solid var(--cyan-dim); color:var(--cyan); background:rgba(0,229,255,0.04);
    transition:all .15s;
  }
  .pilule:hover{ background:var(--cyan); color:#001217; box-shadow:0 0 18px rgba(0,229,255,0.4); transform:translateY(-1px); }
  .ligne-saisie{ display:flex; gap:10px; }
  .ligne-saisie input{ flex:1; }

  /* -- écran 3 : récapitulatif -- */
  .fiche-recap{ display:flex; flex-direction:column; gap:0; }
  .ligne-fiche{ display:flex; padding:10px 0; border-bottom:1px solid rgba(255,255,255,0.06); }
  .ligne-fiche:last-child{ border-bottom:none; }
  .ligne-fiche .cle{ width:150px; flex-shrink:0; font-family:'Courier New', monospace; font-size:11px; letter-spacing:1.5px; color:var(--text-dim); text-transform:uppercase; padding-top:2px; }
  .ligne-fiche .valeur{ flex:1; font-size:14px; color:var(--text); }
  .ligne-fiche .valeur.titre{ font-weight:700; color:var(--cyan); font-size:16px; }
  .ligne-fiche .valeur.prix{ font-weight:700; color:var(--green); font-size:16px; }

  .formulaire-correction{ display:none; flex-direction:column; gap:10px; }
  .formulaire-correction.actif{ display:flex; }

  /* -- écran 4 : export -- */
  .export-ok{ display:flex; flex-direction:column; align-items:center; justify-content:center; gap:16px; flex:1; text-align:center; }
  .export-ok .coche{ font-size:44px; color:var(--green); text-shadow:0 0 22px rgba(0,255,136,0.6); }
  .chemin-fichier{ font-family:'Courier New', monospace; font-size:11.5px; color:var(--text-dim); background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.08); border-radius:5px; padding:8px 12px; word-break:break-all; }

  /* -- overlay erreur clé API -- */
  #overlay-erreur{
    position:fixed; inset:0; background:rgba(2,2,4,0.92); display:none;
    align-items:center; justify-content:center; z-index:999; text-align:center; padding:40px;
  }
  #overlay-erreur.actif{ display:flex; }
  #overlay-erreur .boite{ max-width:440px; }
  #overlay-erreur .titre-err{ color:var(--red); font-family:'Courier New', monospace; letter-spacing:2px; font-size:13px; margin-bottom:10px; text-transform:uppercase; }
  #overlay-erreur p{ color:var(--text-dim); font-size:13px; line-height:1.6; }

  ::-webkit-scrollbar{ width:8px; }
  ::-webkit-scrollbar-thumb{ background:rgba(0,229,255,0.25); border-radius:4px; }
  ::-webkit-scrollbar-track{ background:transparent; }
</style>
</head>
<body>

  <div id="overlay-erreur">
    <div class="boite">
      <div class="titre-err">⚠ Clé API Gemini manquante</div>
      <p id="texte-erreur-init">Définis la variable d'environnement GEMINI_API_KEY (dans le .env de J.A.R.V.I.S) puis relance ce module.</p>
    </div>
  </div>

  <div class="app-frame">
    <div class="corner tl"></div><div class="corner tr"></div>
    <div class="corner bl"></div><div class="corner br"></div>

    <div class="titlebar">
      <div>
        <h1>Générateur d'annonces Leboncoin</h1>
        <div class="sous-titre">J.A.R.V.I.S — analyse par photo, ne publie rien automatiquement</div>
      </div>
      <div class="btn-fermer" onclick="fermerFenetre()">✕</div>
    </div>

    <div class="contenu">

      <!-- ÉCRAN 1 : dépôt / sélection de photos -->
      <div class="ecran actif" id="ecran-photos">
        <h2 class="titre-etape">Étape 1 — Photos de l'article</h2>
        <div class="dropzone" id="dropzone">
          <div class="icone">📷</div>
          <div class="consigne">Glisse-dépose une ou plusieurs photos ici,<br>ou utilise le bouton ci-dessous.</div>
          <button class="btn btn-cyan" onclick="choisirPhotos()">Parcourir mes fichiers</button>
        </div>
        <div class="vignettes" id="vignettes"></div>

        <div>
          <label class="champ-label">Note complémentaire (facultatif)</label>
          <input type="text" id="texte-complementaire" placeholder="ex : je le vends 15 euros, très peu servi...">
        </div>

        <div class="rangee-boutons droite">
          <button class="btn btn-cyan btn-large" id="btn-analyser" onclick="lancerAnalyse()" disabled>Analyser les photos →</button>
        </div>
      </div>

      <!-- ÉCRAN 2 : conversation -->
      <div class="ecran" id="ecran-chat">
        <h2 class="titre-etape">Étape 2 — Quelques précisions</h2>
        <div class="fil-chat" id="fil-chat"></div>
        <div class="zone-reponse" id="zone-reponse"></div>
      </div>

      <!-- ÉCRAN 3 : récapitulatif -->
      <div class="ecran" id="ecran-recap">
        <h2 class="titre-etape">Étape 3 — Vérifie la fiche</h2>
        <div class="panneau fiche-recap" id="fiche-recap"></div>

        <div class="formulaire-correction panneau" id="formulaire-correction">
          <label class="champ-label">Qu'est-ce qui doit changer ?</label>
          <textarea id="texte-correction" placeholder="ex : le prix c'est plutôt 25€, et précise que c'est fait main"></textarea>
          <div class="rangee-boutons droite">
            <button class="btn btn-ghost" onclick="annulerCorrection()">Annuler</button>
            <button class="btn btn-cyan" onclick="envoyerCorrection()">Envoyer la correction</button>
          </div>
        </div>

        <div class="rangee-boutons droite" id="boutons-recap">
          <button class="btn btn-red btn-large" onclick="ouvrirCorrection()">✎ Modifier</button>
          <button class="btn btn-green btn-large" onclick="valider()">✓ Valider</button>
        </div>
      </div>

      <!-- ÉCRAN 4 : confirmation export -->
      <div class="ecran" id="ecran-export">
        <div class="export-ok">
          <div class="coche">✓</div>
          <div>Fiche enregistrée localement. Rien n'a été publié sur Leboncoin.</div>
          <div class="chemin-fichier" id="chemin-json"></div>
          <div class="chemin-fichier" id="chemin-txt"></div>
          <div class="rangee-boutons">
            <button class="btn btn-ghost" onclick="fermerFenetre()">Fermer</button>
            <button class="btn btn-cyan" onclick="nouvelleAnnonce()">+ Nouvelle annonce</button>
          </div>
        </div>
      </div>

    </div>
  </div>

<script>
  let photosChoisies = [];   // chemins locaux (strings)
  let enAttente = false;

  function cheminVersFileUrl(chemin){
    let p = chemin.replace(/\\/g, '/');
    if (!p.startsWith('/')) p = '/' + p;
    return 'file://' + p.split('/').map(encodeURIComponent).join('/');
  }

  function afficherEcran(id){
    document.querySelectorAll('.ecran').forEach(e => e.classList.remove('actif'));
    document.getElementById(id).classList.add('actif');
  }

  // -- Étape 1 : photos --------------------------------------------------

  function rafraichirVignettes(){
    const zone = document.getElementById('vignettes');
    zone.innerHTML = '';
    photosChoisies.forEach((chemin, i) => {
      const v = document.createElement('div');
      v.className = 'vignette';
      v.innerHTML = `<img src="${cheminVersFileUrl(chemin)}"><div class="retirer" onclick="retirerPhoto(${i})">✕</div>`;
      zone.appendChild(v);
    });
    document.getElementById('btn-analyser').disabled = photosChoisies.length === 0;
  }

  function retirerPhoto(i){
    photosChoisies.splice(i, 1);
    rafraichirVignettes();
  }

  async function choisirPhotos(){
    const chemins = await window.pywebview.api.choisir_photos();
    if (chemins && chemins.length){
      photosChoisies = photosChoisies.concat(chemins);
      rafraichirVignettes();
    }
  }

  const dropzone = document.getElementById('dropzone');
  ['dragenter','dragover'].forEach(evt => dropzone.addEventListener(evt, e => {
    e.preventDefault(); dropzone.classList.add('survol');
  }));
  ['dragleave','drop'].forEach(evt => dropzone.addEventListener(evt, e => {
    e.preventDefault(); dropzone.classList.remove('survol');
  }));
  dropzone.addEventListener('drop', e => {
    const fichiers = Array.from(e.dataTransfer.files || []);
    const chemins = fichiers.map(f => f.path).filter(Boolean);
    if (chemins.length){
      photosChoisies = photosChoisies.concat(chemins);
      rafraichirVignettes();
    } else if (fichiers.length){
      // Backend pywebview qui n'expose pas le chemin réel au drop : fallback fiable.
      choisirPhotos();
    }
  });

  async function lancerAnalyse(){
    if (enAttente || !photosChoisies.length) return;
    enAttente = true;
    document.getElementById('btn-analyser').disabled = true;
    document.getElementById('btn-analyser').textContent = 'Analyse en cours…';
    const texte = document.getElementById('texte-complementaire').value.trim();

    document.getElementById('fil-chat').innerHTML = '';
    afficherEcran('ecran-chat');
    ajouterMessage('ia', 'Analyse des photos en cours…');

    const resultat = await window.pywebview.api.analyser_photos(photosChoisies, texte);
    document.getElementById('fil-chat').innerHTML = '';
    traiterReponseAgent(resultat);
    enAttente = false;
  }

  // -- Étape 2 : chat -------------------------------------------------

  function ajouterMessage(role, texte){
    const fil = document.getElementById('fil-chat');
    const div = document.createElement('div');
    div.className = 'msg ' + (role === 'ia' ? 'ia' : role === 'erreur' ? 'erreur' : 'user');
    const label = role === 'ia' ? 'Jarvis' : role === 'erreur' ? 'Erreur' : 'Toi';
    div.innerHTML = `<span class="role">${label}</span>${texte.replace(/</g,'&lt;')}`;
    fil.appendChild(div);
    fil.scrollTop = fil.scrollHeight;
  }

  function viderZoneReponse(){
    document.getElementById('zone-reponse').innerHTML = '';
  }

  function afficherChoixEtats(etats){
    const zone = document.getElementById('zone-reponse');
    zone.innerHTML = '<div class="choix-etats" id="choix-etats"></div>';
    const conteneur = document.getElementById('choix-etats');
    etats.forEach(etat => {
      const p = document.createElement('div');
      p.className = 'pilule';
      p.textContent = etat;
      p.onclick = () => envoyerReponse(etat);
      conteneur.appendChild(p);
    });
  }

  function afficherChampLibre(champ){
    const zone = document.getElementById('zone-reponse');
    const estimationRapide = champ === 'prix';
    zone.innerHTML = `
      <div class="ligne-saisie">
        <input type="text" id="reponse-libre" placeholder="Tape ta réponse ici…">
        <button class="btn btn-cyan" onclick="envoyerChampLibre()">Envoyer</button>
      </div>
      ${estimationRapide ? '<div class="rangee-boutons"><div class="pilule" onclick="envoyerReponse(\'estime-le\')">💡 Laisse Jarvis estimer un prix</div></div>' : ''}
    `;
    const input = document.getElementById('reponse-libre');
    input.focus();
    input.addEventListener('keydown', e => { if (e.key === 'Enter') envoyerChampLibre(); });
  }

  function envoyerChampLibre(){
    const input = document.getElementById('reponse-libre');
    const val = input.value.trim();
    if (!val) return;
    envoyerReponse(val);
  }

  async function envoyerReponse(texte){
    if (enAttente) return;
    enAttente = true;
    ajouterMessage('user', texte);
    viderZoneReponse();
    const resultat = await window.pywebview.api.envoyer_message(texte);
    traiterReponseAgent(resultat);
    enAttente = false;
  }

  function traiterReponseAgent(resultat){
    if (!resultat || resultat.status === 'erreur'){
      ajouterMessage('erreur', (resultat && resultat.message) || "Une erreur inattendue s'est produite.");
      afficherChampLibre(null);
      return;
    }
    if (resultat.status === 'question'){
      afficherEcran('ecran-chat');
      ajouterMessage('ia', resultat.question);
      if (resultat.champ_prioritaire === 'etat'){
        afficherChoixEtats(resultat.etats_possibles || []);
      } else {
        afficherChampLibre(resultat.champ_prioritaire);
      }
      return;
    }
    if (resultat.status === 'recap'){
      afficherRecap(resultat.fiche);
    }
  }

  // -- Étape 3 : récapitulatif -----------------------------------------

  function ligneFiche(cle, valeur, classeValeur){
    return `<div class="ligne-fiche"><div class="cle">${cle}</div><div class="valeur ${classeValeur||''}">${valeur || '—'}</div></div>`;
  }

  function afficherRecap(fiche){
    document.getElementById('formulaire-correction').classList.remove('actif');
    document.getElementById('boutons-recap').style.display = 'flex';
    const cat = [fiche.categorie, fiche.sous_categorie].filter(Boolean).join(' / ');
    const prix = (fiche.prix !== null && fiche.prix !== undefined) ? fiche.prix + ' €' : null;
    document.getElementById('fiche-recap').innerHTML =
      ligneFiche('Titre', fiche.titre, 'titre') +
      ligneFiche('Catégorie', cat) +
      ligneFiche('Marque', fiche.marque) +
      ligneFiche('État', fiche.etat) +
      ligneFiche('Prix', prix, 'prix') +
      ligneFiche('Description', fiche.description);
    afficherEcran('ecran-recap');
  }

  function ouvrirCorrection(){
    document.getElementById('formulaire-correction').classList.add('actif');
    document.getElementById('boutons-recap').style.display = 'none';
    document.getElementById('texte-correction').value = '';
    document.getElementById('texte-correction').focus();
  }

  function annulerCorrection(){
    document.getElementById('formulaire-correction').classList.remove('actif');
    document.getElementById('boutons-recap').style.display = 'flex';
  }

  async function envoyerCorrection(){
    if (enAttente) return;
    const texte = document.getElementById('texte-correction').value.trim();
    if (!texte) return;
    enAttente = true;
    const resultat = await window.pywebview.api.corriger(texte);
    enAttente = false;
    if (!resultat || resultat.status === 'erreur'){
      alert((resultat && resultat.message) || 'Correction impossible.');
      return;
    }
    if (resultat.status === 'question'){
      // La correction a rendu la fiche incomplète -> retour au fil de chat.
      document.getElementById('fil-chat').innerHTML = '';
      afficherEcran('ecran-chat');
      ajouterMessage('ia', resultat.question);
      if (resultat.champ_prioritaire === 'etat'){
        afficherChoixEtats(resultat.etats_possibles || []);
      } else {
        afficherChampLibre(resultat.champ_prioritaire);
      }
      return;
    }
    afficherRecap(resultat.fiche);
  }

  // -- Étape 4 : validation / export ------------------------------------

  async function valider(){
    const resultat = await window.pywebview.api.valider();
    if (!resultat || !resultat.ok){
      alert('Impossible d\'enregistrer la fiche : ' + ((resultat && resultat.erreur) || 'erreur inconnue'));
      return;
    }
    document.getElementById('chemin-json').textContent = resultat.json;
    document.getElementById('chemin-txt').textContent = resultat.txt;
    afficherEcran('ecran-export');
  }

  async function nouvelleAnnonce(){
    await window.pywebview.api.nouvelle_annonce();
    photosChoisies = [];
    rafraichirVignettes();
    document.getElementById('texte-complementaire').value = '';
    document.getElementById('btn-analyser').disabled = true;
    document.getElementById('btn-analyser').textContent = "Analyser les photos →";
    afficherEcran('ecran-photos');
  }

  function fermerFenetre(){
    window.pywebview.api.fermer();
  }

  // -- Initialisation ------------------------------------------------

  window.addEventListener('pywebviewready', async () => {
    const statut = await window.pywebview.api.pret();
    if (!statut.ok){
      document.getElementById('texte-erreur-init').textContent = statut.erreur;
      document.getElementById('overlay-erreur').classList.add('actif');
    }
  });
</script>
</body>
</html>
"""


if __name__ == "__main__":
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(APP_DIR, ".env"))
    except ImportError:
        pass

    trigger_leboncoin_gui()
    webview.start(debug=False)
