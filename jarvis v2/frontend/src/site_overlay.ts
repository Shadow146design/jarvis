/**
 * Overlay d'affichage des sites générés par J.A.R.V.I.S (generateur_site_gemini.py)
 * ET du navigateur de fichiers intégré au kiosque (file_browser_overlay.py).
 * Les deux s'affichent DANS la fenêtre webview du kiosque (iframe sandbox pour
 * les sites, liste DOM pour les fichiers), jamais dans une fenêtre externe —
 * même mécanisme que globe.ts : l'orbe principal se réduit dans un coin
 * (.minimized, cf. style.css) et reste le seul indicateur JARVIS visible en
 * permanence, y compris par-dessus le contenu affiché.
 */

interface FichierEntree {
  nom: string;
  type: "dossier" | "fichier";
  ext: string;
  taille: string;
  maj: string;
  apercu: "image" | "texte" | null;
}

const overlay = document.getElementById("site-genere-overlay") as HTMLDivElement | null;
const frame = document.getElementById("site-genere-frame") as HTMLIFrameElement | null;
const label = document.getElementById("site-genere-label") as HTMLSpanElement | null;
const closeBtn = document.getElementById("site-genere-close") as HTMLButtonElement | null;
const orbCanvas = document.getElementById("orb-canvas") as HTMLCanvasElement | null;

const fichiersPanel = document.getElementById("fichiers-genere-panel") as HTMLDivElement | null;
const fichiersChemin = document.getElementById("fichiers-genere-chemin") as HTMLDivElement | null;
const fichiersListe = document.getElementById("fichiers-genere-liste") as HTMLUListElement | null;
const fichiersApercu = document.getElementById("fichiers-genere-apercu") as HTMLDivElement | null;

let _ws: WebSocket | null = null;
let _modeFichiers = false;

export function updateFileBrowserWS(ws: WebSocket | null): void {
  _ws = ws;
}

function envoyer(msg: object): void {
  if (_ws && _ws.readyState === WebSocket.OPEN) {
    _ws.send(JSON.stringify(msg));
  }
}

function afficherOverlay(): void {
  if (!overlay) return;
  overlay.style.display = "flex";
  orbCanvas?.classList.add("minimized");
  requestAnimationFrame(() => {
    overlay.style.opacity = "1";
  });
}

export function showGeneratedSite(url: string, nomFichier?: string): void {
  if (!overlay || !frame) {
    console.error("[SITE_GEN] #site-genere-overlay / #site-genere-frame introuvables dans le DOM — impossible d'afficher le site généré.");
    return;
  }
  console.log("[SITE_GEN] Affichage du site généré dans l'overlay :", url);
  _modeFichiers = false;
  if (fichiersPanel) fichiersPanel.style.display = "none";
  frame.style.display = "block";
  frame.src = url;
  if (label) label.textContent = nomFichier || "SITE GÉNÉRÉ";
  afficherOverlay();
}

export function hideGeneratedSite(): void {
  if (!overlay || !frame) return;
  overlay.style.opacity = "0";
  orbCanvas?.classList.remove("minimized");
  setTimeout(() => {
    overlay.style.display = "none";
    // Coupe tout JS/audio/vidéo en cours dans la page générée
    frame.src = "about:blank";
  }, 600);
}

function creerElementListe(entree: FichierEntree): HTMLLIElement {
  const li = document.createElement("li");
  li.style.cssText =
    "cursor:pointer;padding:14px 12px;background:rgba(0,20,35,.5);border:1px solid rgba(0,229,255,.18);" +
    "border-radius:4px;color:rgba(210,245,255,.9);font-family:'Courier New',monospace;font-size:12px;" +
    "text-align:center;word-break:break-word;transition:background .15s,border-color .15s;";
  li.onmouseenter = () => { li.style.background = "rgba(0,229,255,.12)"; li.style.borderColor = "rgba(0,229,255,.5)"; };
  li.onmouseleave = () => { li.style.background = "rgba(0,20,35,.5)"; li.style.borderColor = "rgba(0,229,255,.18)"; };

  const icone = document.createElement("div");
  icone.style.cssText = "font-size:26px;margin-bottom:8px;";
  icone.textContent = entree.type === "dossier" ? "📁" : entree.apercu === "image" ? "🖼️" : entree.apercu === "texte" ? "📄" : "📦";
  li.appendChild(icone);

  const nom = document.createElement("div");
  nom.textContent = entree.nom;
  nom.style.cssText = "color:#00e5ff;letter-spacing:.5px;";
  li.appendChild(nom);

  if (entree.type === "fichier") {
    const meta = document.createElement("div");
    meta.textContent = entree.taille;
    meta.style.cssText = "opacity:.5;font-size:10px;margin-top:4px;";
    li.appendChild(meta);
  }

  li.addEventListener("click", () => envoyer({ type: "fichiers_ouvrir", cible: entree.nom }));
  return li;
}

export function updateFileList(payload: { chemin_affiche?: string; peut_remonter?: boolean; entrees?: FichierEntree[] }): void {
  if (!overlay || !fichiersPanel || !fichiersListe) {
    console.error("[FICHIERS] DOM du navigateur de fichiers introuvable — impossible d'afficher la liste.");
    return;
  }
  console.log("[FICHIERS] Liste reçue :", payload.chemin_affiche, payload.entrees?.length, "élément(s)");
  _modeFichiers = true;
  if (frame) frame.style.display = "none";
  fichiersPanel.style.display = "block";
  if (fichiersApercu) fichiersApercu.style.display = "none";
  if (label) label.textContent = "NAVIGATEUR DE FICHIERS";

  if (fichiersChemin) {
    fichiersChemin.textContent = "";
    if (payload.peut_remonter) {
      const remonter = document.createElement("span");
      remonter.textContent = "◀ DOSSIER PARENT";
      remonter.style.cssText = "cursor:pointer;color:#00e5ff;margin-right:14px;";
      remonter.addEventListener("click", () => envoyer({ type: "fichiers_remonter" }));
      fichiersChemin.appendChild(remonter);
    }
    fichiersChemin.appendChild(document.createTextNode(payload.chemin_affiche || "/"));
  }

  fichiersListe.innerHTML = "";
  (payload.entrees || []).forEach((entree) => fichiersListe.appendChild(creerElementListe(entree)));

  afficherOverlay();
}

export function showFilePreview(payload: { nom?: string; type?: "image" | "texte"; url?: string; contenu?: string }): void {
  if (!fichiersApercu) return;
  fichiersApercu.innerHTML = "";
  fichiersApercu.style.display = "block";

  const titre = document.createElement("div");
  titre.textContent = payload.nom || "";
  titre.style.cssText = "color:#00e5ff;font-family:'Courier New',monospace;font-size:12px;letter-spacing:1px;margin-bottom:12px;";
  fichiersApercu.appendChild(titre);

  if (payload.type === "image" && payload.url) {
    const img = document.createElement("img");
    img.src = payload.url;
    img.style.cssText = "max-width:100%;max-height:50vh;display:block;margin:0 auto;border-radius:4px;";
    fichiersApercu.appendChild(img);
  } else if (payload.type === "texte") {
    const pre = document.createElement("pre");
    pre.textContent = payload.contenu || "";
    pre.style.cssText = "color:rgba(210,245,255,.85);font-family:'Courier New',monospace;font-size:11px;white-space:pre-wrap;word-break:break-word;margin:0;";
    fichiersApercu.appendChild(pre);
  }

  fichiersApercu.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

export function hideFileBrowser(): void {
  if (!overlay) return;
  overlay.style.opacity = "0";
  orbCanvas?.classList.remove("minimized");
  setTimeout(() => {
    overlay.style.display = "none";
    if (fichiersPanel) fichiersPanel.style.display = "none";
    if (fichiersListe) fichiersListe.innerHTML = "";
    if (fichiersApercu) { fichiersApercu.innerHTML = ""; fichiersApercu.style.display = "none"; }
    _modeFichiers = false;
  }, 600);
}

closeBtn?.addEventListener("click", () => {
  if (_modeFichiers) {
    envoyer({ type: "fichiers_fermer" });
    hideFileBrowser();
  } else {
    envoyer({ type: "site_ferme" });
    hideGeneratedSite();
  }
});
