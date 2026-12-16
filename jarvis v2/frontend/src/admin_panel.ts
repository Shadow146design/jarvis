// ═══════════════════════════════════════════════════════════════════════════
// PANNEAU ADMIN — onglets « Erreurs de commandes » et « Logs »
// Accès protégé par un code admin vérifié côté serveur (main2.py).
// Le serveur n'envoie les logs/erreurs qu'aux websockets authentifiés.
// ═══════════════════════════════════════════════════════════════════════════

type LogLevel = "info" | "warning" | "error";

interface AdminLog {
  id: number;
  ts: string;
  level: LogLevel;
  msg: string;
}

interface AdminCmdError {
  id: number;
  cmd_id: string;
  ts: string;
  commande: string;
  source: string;
  message: string;
  details: string[];
  traceback: string;
}

interface AdminClient {
  id: string;
  ip: string;
  local: boolean;
  user_agent: string;
  connecte_depuis: string;
  type: string;
  systeme: string;
  modele: string;
  navigateur: string;
  admin: boolean;
}

interface AdminUpdateInfo {
  version_actuelle: string;
  depot: string;
  jeton_defini: boolean;
  dossier_source: string;
  version_source: string;
  version_suggeree: string;
  derniere_publiee: { version: string; changelog: string; date: string } | null;
  erreur: string;
}

type AdminTab = "errors" | "logs" | "clients" | "updates";

const MAX_LOGS = 2000;

let _ws: WebSocket | null = null;
let _panel: HTMLDivElement | null = null;
let _authenticated = false;
let _currentTab: AdminTab = "errors";
let _logs: AdminLog[] = [];
let _errors: AdminCmdError[] = [];
let _clients: AdminClient[] = [];
let _myClientId: string | null = null;
let _levelFilter: "all" | LogLevel = "all";
let _search = "";
let _autoScroll = true;
let _updateInfo: AdminUpdateInfo | null = null;
let _publishing = false;

export function updateAdminWS(ws: WebSocket | null): void {
  _ws = ws;
}

/** À appeler à la (re)connexion : l'authentification est perdue côté serveur. */
export function onAdminSocketOpen(): void {
  _authenticated = false;
  if (isOpen()) send({ type: "admin_status" });
}

function send(msg: Record<string, unknown>): boolean {
  if (_ws && _ws.readyState === WebSocket.OPEN) {
    _ws.send(JSON.stringify(msg));
    return true;
  }
  return false;
}

function isOpen(): boolean {
  return !!_panel && _panel.style.display !== "none";
}

function $(sel: string): HTMLElement {
  return _panel!.querySelector(sel) as HTMLElement;
}

function fmtTime(ts: string): string {
  const d = new Date(ts);
  if (isNaN(d.getTime())) return ts;
  return d.toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

// ── Construction du DOM ─────────────────────────────────────────────────────
function buildPanel(): HTMLDivElement {
  const style = document.createElement("style");
  style.textContent = `
    #admin-panel { display:none; position:fixed; inset:0; z-index:520; pointer-events:auto; font-family:'Courier New',monospace; }
    #admin-panel .adm-overlay { position:absolute; inset:0; background:rgba(0,0,0,0.85); backdrop-filter:blur(12px); }
    #admin-panel .adm-box { position:relative; z-index:1; width:92%; max-width:1200px; height:88vh; margin:6vh auto;
      background:rgba(5,8,15,0.96); border:1px solid rgba(0,229,255,0.3); border-radius:6px;
      box-shadow:0 0 60px rgba(0,229,255,0.15); display:flex; flex-direction:column; overflow:hidden; color:#cfefff; }
    #admin-panel .adm-header { display:flex; justify-content:space-between; align-items:center; padding:16px 22px;
      border-bottom:1px solid rgba(0,229,255,0.2); color:#00e5ff; letter-spacing:4px; font-size:13px; }
    #admin-panel .adm-header-actions { display:flex; gap:14px; align-items:center; }
    #admin-panel .adm-close { cursor:pointer; font-size:22px; color:rgba(0,229,255,0.6); }
    #admin-panel .adm-close:hover { color:#00e5ff; }
    #admin-panel button.adm-btn { background:rgba(0,229,255,0.06); border:1px solid rgba(0,229,255,0.35); color:#00e5ff;
      font-family:inherit; font-size:11px; letter-spacing:2px; padding:6px 12px; cursor:pointer; border-radius:3px; }
    #admin-panel button.adm-btn:hover { background:rgba(0,229,255,0.15); }
    #admin-panel button.adm-btn.danger { border-color:rgba(255,80,110,0.5); color:#ff5a7a; background:rgba(255,80,110,0.06); }
    #admin-panel .adm-login { margin:auto; text-align:center; max-width:380px; padding:30px; }
    #admin-panel .adm-login p { font-size:12px; color:rgba(207,239,255,0.75); line-height:1.6; }
    #admin-panel .adm-login input { width:100%; box-sizing:border-box; margin:14px 0; padding:10px; background:rgba(0,229,255,0.05);
      border:none; border-bottom:2px solid rgba(0,229,255,0.35); color:#00e5ff; font-family:inherit; font-size:18px;
      text-align:center; letter-spacing:6px; outline:none; }
    #admin-panel .adm-login-error { color:#ff5a7a; font-size:12px; min-height:16px; }
    #admin-panel .adm-tabs { display:flex; gap:4px; padding:0 22px; border-bottom:1px solid rgba(0,229,255,0.15); }
    #admin-panel .adm-tab { background:none; border:none; border-bottom:2px solid transparent; color:rgba(0,229,255,0.55);
      font-family:inherit; font-size:12px; letter-spacing:2px; padding:12px 16px; cursor:pointer; }
    #admin-panel .adm-tab.active { color:#00e5ff; border-bottom-color:#00e5ff; }
    #admin-panel .adm-count { display:inline-block; margin-left:6px; padding:1px 7px; border-radius:10px; font-size:10px;
      background:rgba(0,229,255,0.15); }
    #admin-panel .adm-tab[data-tab="errors"] .adm-count.has { background:#ff3366; color:#fff; }
    #admin-panel .adm-toolbar { display:flex; gap:10px; align-items:center; padding:10px 22px; flex-wrap:wrap;
      border-bottom:1px solid rgba(0,229,255,0.08); font-size:11px; }
    #admin-panel .adm-toolbar input[type=text], #admin-panel .adm-toolbar select { background:rgba(0,229,255,0.05);
      border:1px solid rgba(0,229,255,0.25); color:#00e5ff; font-family:inherit; font-size:11px; padding:6px 8px; outline:none; }
    #admin-panel .adm-toolbar input[type=text] { flex:1; min-width:160px; }
    #admin-panel .adm-spacer { flex:1; }
    #admin-panel .adm-body { flex:1; overflow-y:auto; padding:10px 22px; }
    #admin-panel .adm-empty { text-align:center; padding:40px; color:rgba(207,239,255,0.45); font-size:12px; letter-spacing:2px; }
    #admin-panel .adm-log { font-size:11.5px; line-height:1.5; white-space:pre-wrap; word-break:break-word; padding:1px 0;
      border-bottom:1px solid rgba(255,255,255,0.03); }
    #admin-panel .adm-log .t { color:rgba(0,229,255,0.45); margin-right:8px; }
    #admin-panel .adm-log.warning { color:#ffc24a; }
    #admin-panel .adm-log.error { color:#ff5a7a; }
    #admin-panel .adm-err { border:1px solid rgba(255,80,110,0.3); border-left:3px solid #ff3366; background:rgba(255,51,102,0.05);
      border-radius:4px; padding:10px 14px; margin-bottom:10px; font-size:12px; }
    #admin-panel .adm-err-head { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-bottom:6px; }
    #admin-panel .adm-err-cmd { color:#fff; font-weight:bold; }
    #admin-panel .adm-badge { font-size:9px; letter-spacing:1px; padding:2px 6px; border-radius:3px;
      background:rgba(0,229,255,0.15); color:#00e5ff; text-transform:uppercase; }
    #admin-panel .adm-err-msg { color:#ff8fa5; white-space:pre-wrap; word-break:break-word; }
    #admin-panel .adm-err ul { margin:6px 0 0 0; padding-left:18px; color:rgba(255,190,200,0.8); }
    #admin-panel .adm-err details { margin-top:6px; }
    #admin-panel .adm-err summary { cursor:pointer; color:rgba(0,229,255,0.7); font-size:11px; }
    #admin-panel button.adm-emergency { background:#c4002b; border-color:#ff3366; color:#fff; font-weight:bold;
      box-shadow:0 0 14px rgba(255,51,102,0.55); }
    #admin-panel button.adm-emergency:hover { background:#ff1744; }
    #admin-panel button.adm-emergency:disabled { opacity:0.6; cursor:wait; }
    #jarvis-emergency-screen { position:fixed; inset:0; z-index:99999; background:#0a0003; display:flex; flex-direction:column;
      align-items:center; justify-content:center; gap:14px; font-family:'Courier New',monospace; color:#ff3366; text-align:center; }
    #jarvis-emergency-screen .big { font-size:28px; letter-spacing:6px; font-weight:bold; }
    #jarvis-emergency-screen .small { font-size:13px; color:rgba(255,190,200,0.75); letter-spacing:2px; }
    #admin-panel table.adm-clients { width:100%; border-collapse:collapse; font-size:12px; }
    #admin-panel table.adm-clients th { text-align:left; color:rgba(0,229,255,0.6); font-weight:normal; letter-spacing:2px;
      font-size:10px; padding:8px 10px; border-bottom:1px solid rgba(0,229,255,0.2); }
    #admin-panel table.adm-clients td { padding:9px 10px; border-bottom:1px solid rgba(255,255,255,0.05); vertical-align:top; }
    #admin-panel table.adm-clients tr.me td { background:rgba(0,229,255,0.05); }
    #admin-panel .adm-ip { color:#fff; font-weight:bold; }
    #admin-panel .adm-sub { color:rgba(207,239,255,0.5); font-size:10.5px; margin-top:2px; word-break:break-all; }
    #admin-panel .adm-badge.admin { background:rgba(255,194,74,0.18); color:#ffc24a; }
    #admin-panel .adm-badge.me { background:rgba(0,229,255,0.25); color:#fff; }
    #admin-panel .adm-err pre { white-space:pre-wrap; font-size:11px; color:rgba(207,239,255,0.75);
      background:rgba(0,0,0,0.35); padding:8px; border-radius:3px; max-height:260px; overflow:auto; }
    #admin-panel .adm-upd-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin:8px 0 18px; }
    #admin-panel .adm-upd-card { border:1px solid rgba(0,229,255,0.2); border-radius:4px; padding:12px 14px; background:rgba(0,229,255,0.03); }
    #admin-panel .adm-upd-card .k { font-size:10px; letter-spacing:2px; color:rgba(0,229,255,0.55); }
    #admin-panel .adm-upd-card .v { font-size:18px; color:#fff; margin-top:6px; word-break:break-all; }
    #admin-panel .adm-upd-card .v.small { font-size:12px; }
    #admin-panel .adm-upd-section { border:1px solid rgba(0,229,255,0.15); border-radius:4px; padding:14px 16px; margin-bottom:16px; }
    #admin-panel .adm-upd-section h4 { margin:0 0 10px; font-size:11px; letter-spacing:3px; color:#00e5ff; font-weight:normal; }
    #admin-panel .adm-upd-section p { font-size:11.5px; color:rgba(207,239,255,0.65); line-height:1.6; margin:0 0 10px; }
    #admin-panel .adm-upd-section label { display:block; font-size:10px; letter-spacing:2px; color:rgba(0,229,255,0.6); margin:10px 0 4px; }
    #admin-panel .adm-upd-section input, #admin-panel .adm-upd-section textarea { width:100%; box-sizing:border-box;
      background:rgba(0,229,255,0.05); border:1px solid rgba(0,229,255,0.25); color:#cfefff; font-family:inherit;
      font-size:12px; padding:8px 10px; outline:none; border-radius:3px; }
    #admin-panel .adm-upd-section textarea { min-height:90px; resize:vertical; }
    #admin-panel .adm-upd-section a { color:#00e5ff; }
    #admin-panel button.adm-publish { width:100%; margin-top:14px; padding:12px; font-size:13px; font-weight:bold;
      background:rgba(0,229,255,0.15); border-color:#00e5ff; }
    #admin-panel button.adm-publish:disabled { opacity:0.5; cursor:wait; }
    #admin-panel .adm-upd-log { font-size:11.5px; line-height:1.6; white-space:pre-wrap; background:rgba(0,0,0,0.35);
      border-radius:3px; padding:10px; margin-top:12px; max-height:200px; overflow:auto; display:none; }
    #admin-panel .adm-upd-log .ok { color:#39ff9f; }
    #admin-panel .adm-upd-log .ko { color:#ff5a7a; }
    #admin-panel .adm-upd-warn { color:#ffc24a; font-size:11.5px; margin-top:8px; }
  `;
  document.head.appendChild(style);

  const panel = document.createElement("div");
  panel.id = "admin-panel";
  panel.innerHTML = `
    <div class="adm-overlay"></div>
    <div class="adm-box">
      <div class="adm-header">
        <span>◈ JARVIS // CONSOLE ADMINISTRATEUR</span>
        <div class="adm-header-actions">
          <button class="adm-btn danger adm-emergency" id="adm-emergency" style="display:none"
            title="Coupe immédiatement les commandes et le micro, puis éteint complètement JARVIS">⛔ ARRÊT D'URGENCE</button>
          <button class="adm-btn" id="adm-logout" style="display:none">🔒 VERROUILLER</button>
          <span class="adm-close" id="adm-close">✕</span>
        </div>
      </div>

      <div class="adm-login" id="adm-login">
        <div style="font-size:34px">🔐</div>
        <p id="adm-login-text">Accès réservé aux administrateurs.</p>
        <input type="password" id="adm-pin" autocomplete="off" placeholder="CODE ADMIN">
        <div class="adm-login-error" id="adm-login-error"></div>
        <button class="adm-btn" id="adm-login-btn" style="margin-top:10px;width:100%">DÉVERROUILLER</button>
      </div>

      <div id="adm-main" style="display:none;flex:1;flex-direction:column;min-height:0">
        <div class="adm-tabs">
          <button class="adm-tab active" data-tab="errors">⚠ ERREURS DE COMMANDES<span class="adm-count" id="adm-count-errors">0</span></button>
          <button class="adm-tab" data-tab="logs">📜 LOGS<span class="adm-count" id="adm-count-logs">0</span></button>
          <button class="adm-tab" data-tab="clients">👥 APPAREILS CONNECTÉS<span class="adm-count" id="adm-count-clients">0</span></button>
          <button class="adm-tab" data-tab="updates">🚀 MISES À JOUR</button>
        </div>
        <div class="adm-toolbar" id="adm-toolbar-updates" style="display:none">
          <span style="color:rgba(207,239,255,0.6)">Publie une nouvelle version : tous les JARVIS installés la recevront automatiquement.</span>
          <span class="adm-spacer"></span>
          <button class="adm-btn" id="adm-upd-refresh">↻ ACTUALISER</button>
        </div>
        <div class="adm-toolbar" id="adm-toolbar-clients" style="display:none">
          <span style="color:rgba(207,239,255,0.6)">Appareils actuellement connectés à JARVIS (mise à jour en temps réel).</span>
        </div>
        <div class="adm-toolbar" id="adm-toolbar-errors">
          <span style="color:rgba(207,239,255,0.6)">Commandes ayant échoué (exceptions, erreurs loggées, réponses d'échec).</span>
          <span class="adm-spacer"></span>
          <button class="adm-btn danger" id="adm-clear-errors">VIDER</button>
        </div>
        <div class="adm-toolbar" id="adm-toolbar-logs" style="display:none">
          <input type="text" id="adm-search" placeholder="🔍 Filtrer les logs...">
          <select id="adm-level">
            <option value="all">TOUS NIVEAUX</option>
            <option value="info">INFO</option>
            <option value="warning">AVERTISSEMENTS</option>
            <option value="error">ERREURS</option>
          </select>
          <label style="display:flex;align-items:center;gap:5px;cursor:pointer;color:#00e5ff">
            <input type="checkbox" id="adm-autoscroll" checked> DÉFILEMENT AUTO
          </label>
          <button class="adm-btn" id="adm-export">EXPORTER</button>
          <button class="adm-btn danger" id="adm-clear-logs">VIDER</button>
        </div>
        <div class="adm-body" id="adm-body-errors"></div>
        <div class="adm-body" id="adm-body-logs" style="display:none"></div>
        <div class="adm-body" id="adm-body-clients" style="display:none"></div>
        <div class="adm-body" id="adm-body-updates" style="display:none">
          <div class="adm-upd-grid">
            <div class="adm-upd-card"><div class="k">VERSION DE CE PC</div><div class="v" id="adm-upd-cur">—</div></div>
            <div class="adm-upd-card"><div class="k">DERNIÈRE VERSION PUBLIÉE</div><div class="v" id="adm-upd-last">—</div></div>
            <div class="adm-upd-card"><div class="k">SERVEUR DE MISE À JOUR</div><div class="v small" id="adm-upd-repo">—</div></div>
          </div>
          <div class="adm-upd-warn" id="adm-upd-err"></div>

          <div class="adm-upd-section">
            <h4>🚀 PUBLIER UNE MISE À JOUR</h4>
            <p>Le code du dossier source est envoyé (sans tes clés API ni tes réglages). Chaque JARVIS la télécharge
              tout seul : au prochain démarrage, ou via le bandeau « Mise à jour disponible » s'il est allumé.</p>
            <label>NUMÉRO DE VERSION</label>
            <input type="text" id="adm-upd-version" placeholder="ex. 8.6">
            <label>QUOI DE NEUF ? (affiché aux utilisateurs)</label>
            <textarea id="adm-upd-changelog" placeholder="- Nouveau panneau admin&#10;- Correction du micro"></textarea>
            <button class="adm-btn adm-publish" id="adm-upd-publish">🚀 PUBLIER POUR TOUS LES JARVIS</button>
            <div class="adm-upd-log" id="adm-upd-log"></div>
          </div>

          <div class="adm-upd-section">
            <h4>⚙ CONFIGURATION (une seule fois, sur ton PC)</h4>
            <p>GitHub sert uniquement de stockage : les utilisateurs n'y vont jamais.
              1) Crée un dépôt <b>public</b> sur <a href="https://github.com/new" target="_blank">github.com/new</a>.
              2) Crée un jeton sur <a href="https://github.com/settings/personal-access-tokens/new" target="_blank">github.com/settings/personal-access-tokens</a>
              (accès au dépôt seulement, permission <b>Contents : Read and write</b>).
              Le jeton reste sur ce PC (fichier .env) et n'est jamais envoyé aux autres.</p>
            <label>DÉPÔT GITHUB (pseudo/nom-du-depot ou lien)</label>
            <input type="text" id="adm-upd-cfg-repo" placeholder="monpseudo/jarvis-updates">
            <label>JETON GITHUB</label>
            <input type="password" id="adm-upd-cfg-token" autocomplete="off" placeholder="github_pat_…">
            <label>DOSSIER SOURCE (le code à publier)</label>
            <input type="text" id="adm-upd-cfg-src" placeholder="C:\\Users\\...\\jarvis-main">
            <button class="adm-btn" id="adm-upd-save" style="margin-top:12px">💾 ENREGISTRER</button>
          </div>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(panel);
  return panel;
}

// ── Rendu ───────────────────────────────────────────────────────────────────
function showAuthState(): void {
  if (!_panel) return;
  $("#adm-login").style.display = _authenticated ? "none" : "block";
  $("#adm-main").style.display = _authenticated ? "flex" : "none";
  $("#adm-logout").style.display = _authenticated ? "inline-block" : "none";
  $("#adm-emergency").style.display = _authenticated ? "inline-block" : "none";
  if (!_authenticated) setTimeout(() => ($("#adm-pin") as HTMLInputElement).focus(), 100);
}

function switchTab(tab: AdminTab): void {
  _currentTab = tab;
  _panel!.querySelectorAll(".adm-tab").forEach(b =>
    b.classList.toggle("active", (b as HTMLElement).dataset.tab === tab));
  $("#adm-toolbar-errors").style.display = tab === "errors" ? "flex" : "none";
  $("#adm-body-errors").style.display = tab === "errors" ? "block" : "none";
  $("#adm-toolbar-logs").style.display = tab === "logs" ? "flex" : "none";
  $("#adm-body-logs").style.display = tab === "logs" ? "block" : "none";
  $("#adm-toolbar-clients").style.display = tab === "clients" ? "flex" : "none";
  $("#adm-body-clients").style.display = tab === "clients" ? "block" : "none";
  $("#adm-toolbar-updates").style.display = tab === "updates" ? "flex" : "none";
  $("#adm-body-updates").style.display = tab === "updates" ? "block" : "none";
  if (tab === "logs") scrollLogsToBottom();
  if (tab === "updates" && _authenticated) send({ type: "admin_update_status" });
}

// ── Mises à jour ────────────────────────────────────────────────────────────
function renderUpdateInfo(): void {
  if (!_panel || !_updateInfo) return;
  const u = _updateInfo;
  $("#adm-upd-cur").textContent = "v" + u.version_actuelle;
  $("#adm-upd-last").textContent = u.derniere_publiee ? "v" + u.derniere_publiee.version : (u.depot ? "aucune" : "—");
  $("#adm-upd-repo").textContent = u.depot
    ? `${u.depot}${u.jeton_defini ? " · jeton ✔" : " · jeton manquant"}`
    : "non configuré";
  $("#adm-upd-err").textContent = u.erreur || "";

  const ver = $("#adm-upd-version") as HTMLInputElement;
  if (!ver.value || ver.dataset.auto === "1") {
    ver.value = u.version_suggeree;
    ver.dataset.auto = "1";
  }
  const repo = $("#adm-upd-cfg-repo") as HTMLInputElement;
  if (document.activeElement !== repo) repo.value = u.depot || "";
  const tok = $("#adm-upd-cfg-token") as HTMLInputElement;
  tok.placeholder = u.jeton_defini ? "●●●●●● (déjà enregistré — laisser vide pour garder)" : "github_pat_…";
  const src = $("#adm-upd-cfg-src") as HTMLInputElement;
  if (document.activeElement !== src) src.value = u.dossier_source || "";

  const btn = $("#adm-upd-publish") as HTMLButtonElement;
  btn.disabled = _publishing || !u.depot || !u.jeton_defini;
  btn.title = !u.depot || !u.jeton_defini ? "Configure d'abord le dépôt et le jeton GitHub (en bas)." : "";
}

function updLog(msg: string, cls = ""): void {
  const box = $("#adm-upd-log");
  box.style.display = "block";
  const line = document.createElement("div");
  if (cls) line.className = cls;
  line.textContent = msg;
  box.appendChild(line);
  box.scrollTop = box.scrollHeight;
}

function publishUpdate(): void {
  const version = ($("#adm-upd-version") as HTMLInputElement).value.trim();
  const changelog = ($("#adm-upd-changelog") as HTMLTextAreaElement).value.trim();
  if (!version) { alert("Indique un numéro de version."); return; }
  if (!confirm(`Publier JARVIS v${version} pour TOUS les utilisateurs ?\n\n` +
    `Le code de :\n${_updateInfo?.dossier_source}\nsera envoyé (sans tes clés API ni tes réglages).`)) return;
  $("#adm-upd-log").innerHTML = "";
  if (!send({ type: "admin_update_publish", version, changelog })) {
    updLog("Pas de connexion au serveur JARVIS.", "ko");
    return;
  }
  _publishing = true;
  ($("#adm-upd-publish") as HTMLButtonElement).disabled = true;
  ($("#adm-upd-publish") as HTMLButtonElement).textContent = "⏳ PUBLICATION EN COURS…";
}

function saveUpdateConfig(): void {
  const msg: Record<string, unknown> = {
    type: "admin_update_config",
    depot: ($("#adm-upd-cfg-repo") as HTMLInputElement).value.trim(),
    dossier_source: ($("#adm-upd-cfg-src") as HTMLInputElement).value.trim(),
  };
  const tok = ($("#adm-upd-cfg-token") as HTMLInputElement).value.trim();
  if (tok) msg.jeton = tok;
  if (send(msg)) {
    ($("#adm-upd-cfg-token") as HTMLInputElement).value = "";
    $("#adm-upd-log").innerHTML = "";
    updLog("Configuration enregistrée.", "ok");
  }
}

function updateCounts(): void {
  if (!_panel) return;
  const ce = $("#adm-count-errors");
  ce.textContent = String(_errors.length);
  ce.classList.toggle("has", _errors.length > 0);
  $("#adm-count-logs").textContent = String(_logs.length);
  $("#adm-count-clients").textContent = String(_clients.length);
}

function deviceIcon(type: string): string {
  if (type === "Mobile") return "📱";
  if (type === "Tablette") return "📲";
  if (type === "PC") return "🖥";
  return "❔";
}

function renderClients(): void {
  if (!_panel) return;
  const body = $("#adm-body-clients");
  body.innerHTML = "";
  if (!_clients.length) {
    body.innerHTML = `<div class="adm-empty">AUCUN APPAREIL CONNECTÉ</div>`;
    return;
  }
  const table = document.createElement("table");
  table.className = "adm-clients";
  table.innerHTML = `<thead><tr><th>ADRESSE IP</th><th>APPAREIL</th><th>SYSTÈME</th><th>NAVIGATEUR</th><th>CONNECTÉ DEPUIS</th></tr></thead>`;
  const tbody = document.createElement("tbody");
  _clients.forEach(c => {
    const tr = document.createElement("tr");
    const isMe = !!_myClientId && c.id === _myClientId;
    if (isMe) tr.className = "me";

    // IP (+ badges)
    const tdIp = document.createElement("td");
    const ip = document.createElement("div");
    ip.className = "adm-ip";
    ip.textContent = c.ip + (c.local ? " (ce PC)" : "");
    tdIp.appendChild(ip);
    const badges = document.createElement("div");
    badges.style.cssText = "display:flex;gap:5px;margin-top:4px;flex-wrap:wrap";
    if (isMe) { const b = document.createElement("span"); b.className = "adm-badge me"; b.textContent = "VOUS"; badges.appendChild(b); }
    if (c.admin) { const b = document.createElement("span"); b.className = "adm-badge admin"; b.textContent = "ADMIN"; badges.appendChild(b); }
    if (badges.childElementCount) tdIp.appendChild(badges);

    // Appareil (+ modèle)
    const tdDev = document.createElement("td");
    tdDev.textContent = `${deviceIcon(c.type)} ${c.type}`;
    if (c.modele) {
      const s = document.createElement("div");
      s.className = "adm-sub";
      s.textContent = c.modele;
      tdDev.appendChild(s);
    }

    const tdOs = document.createElement("td");
    tdOs.textContent = c.systeme;

    // Navigateur (+ User-Agent complet en infobulle)
    const tdNav = document.createElement("td");
    tdNav.textContent = c.navigateur;
    tdNav.title = c.user_agent || "(aucun User-Agent)";

    const tdTime = document.createElement("td");
    tdTime.textContent = fmtTime(c.connecte_depuis);

    tr.append(tdIp, tdDev, tdOs, tdNav, tdTime);
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  body.appendChild(table);
}

function logMatches(l: AdminLog): boolean {
  if (_levelFilter !== "all" && l.level !== _levelFilter) return false;
  if (_search && !l.msg.toLowerCase().includes(_search)) return false;
  return true;
}

function makeLogRow(l: AdminLog): HTMLDivElement {
  const row = document.createElement("div");
  row.className = `adm-log ${l.level}`;
  const t = document.createElement("span");
  t.className = "t";
  t.textContent = fmtTime(l.ts);
  row.appendChild(t);
  row.appendChild(document.createTextNode(l.msg));
  return row;
}

function renderLogs(): void {
  if (!_panel) return;
  const body = $("#adm-body-logs");
  body.innerHTML = "";
  const visibles = _logs.filter(logMatches);
  if (!visibles.length) {
    body.innerHTML = `<div class="adm-empty">AUCUN LOG</div>`;
    return;
  }
  const frag = document.createDocumentFragment();
  visibles.forEach(l => frag.appendChild(makeLogRow(l)));
  body.appendChild(frag);
  scrollLogsToBottom();
}

function scrollLogsToBottom(): void {
  if (!_autoScroll || !_panel) return;
  const body = $("#adm-body-logs");
  body.scrollTop = body.scrollHeight;
}

function appendLog(l: AdminLog): void {
  _logs.push(l);
  if (_logs.length > MAX_LOGS) _logs.splice(0, _logs.length - MAX_LOGS);
  updateCounts();
  if (!isOpen() || !logMatches(l)) return;
  const body = $("#adm-body-logs");
  const empty = body.querySelector(".adm-empty");
  if (empty) empty.remove();
  body.appendChild(makeLogRow(l));
  while (body.childElementCount > MAX_LOGS) body.firstElementChild?.remove();
  scrollLogsToBottom();
}

function makeErrorCard(e: AdminCmdError): HTMLDivElement {
  const card = document.createElement("div");
  card.className = "adm-err";
  card.dataset.cmdId = e.cmd_id;

  const head = document.createElement("div");
  head.className = "adm-err-head";
  const time = document.createElement("span");
  time.style.color = "rgba(0,229,255,0.55)";
  time.textContent = fmtTime(e.ts);
  const badge = document.createElement("span");
  badge.className = "adm-badge";
  badge.textContent = e.source === "mobile" ? "📱 MOBILE" : "🖥 PC";
  const cmd = document.createElement("span");
  cmd.className = "adm-err-cmd";
  cmd.textContent = `« ${e.commande || "(commande vide)"} »`;
  head.append(time, badge, cmd);

  const msg = document.createElement("div");
  msg.className = "adm-err-msg";
  msg.textContent = e.message;
  card.append(head, msg);

  if (e.details && e.details.length) {
    const ul = document.createElement("ul");
    e.details.forEach(d => {
      const li = document.createElement("li");
      li.textContent = d;
      ul.appendChild(li);
    });
    card.appendChild(ul);
  }
  if (e.traceback) {
    const det = document.createElement("details");
    const sum = document.createElement("summary");
    sum.textContent = "Traceback";
    const pre = document.createElement("pre");
    pre.textContent = e.traceback;
    det.append(sum, pre);
    card.appendChild(det);
  }
  return card;
}

function renderErrors(): void {
  if (!_panel) return;
  const body = $("#adm-body-errors");
  body.innerHTML = "";
  if (!_errors.length) {
    body.innerHTML = `<div class="adm-empty">✔ AUCUNE ERREUR DE COMMANDE</div>`;
    return;
  }
  const frag = document.createDocumentFragment();
  [..._errors].reverse().forEach(e => frag.appendChild(makeErrorCard(e)));
  body.appendChild(frag);
}

function upsertError(e: AdminCmdError): void {
  const idx = _errors.findIndex(x => x.cmd_id === e.cmd_id);
  if (idx >= 0) _errors[idx] = e;
  else _errors.push(e);
  updateCounts();
  if (isOpen()) renderErrors();
}

function exportLogs(): void {
  const txt = _logs.map(l => `${l.ts} [${l.level.toUpperCase()}] ${l.msg}`).join("\n");
  const blob = new Blob([txt], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `jarvis_logs_${new Date().toISOString().replace(/[:.]/g, "-")}.txt`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ── Ouverture / fermeture ───────────────────────────────────────────────────
export function openAdminPanel(): void {
  if (!_panel) return;
  _panel.style.display = "block";
  // Ferme le menu JARVIS (sinon il reste affiché par-dessus le panneau)
  document.getElementById("jarvis-menu-dropdown")?.classList.add("hidden");
  showAuthState();
  send({ type: "admin_status" });
  if (_authenticated) send({ type: "admin_get_data" });
}

function closeAdminPanel(): void {
  if (_panel) _panel.style.display = "none";
}

function submitPin(): void {
  const input = $("#adm-pin") as HTMLInputElement;
  const pin = input.value.trim();
  const err = $("#adm-login-error");
  if (!pin) {
    err.textContent = "Tapez d'abord un code dans le champ (4 caractères minimum).";
    input.focus();
    return;
  }
  if (pin.length < 4) {
    err.textContent = "Le code admin doit contenir au moins 4 caractères.";
    input.focus();
    return;
  }
  if (!send({ type: "admin_login", pin })) {
    err.textContent = "Pas de connexion au serveur JARVIS. Réessayez dans quelques secondes.";
    return;
  }
  err.textContent = "";
  input.value = "";
}

// ── Arrêt d'urgence ─────────────────────────────────────────────────────────
function triggerEmergencyStop(): void {
  const ok = confirm(
    "⛔ ARRÊT D'URGENCE\n\n" +
    "Cela va immédiatement :\n" +
    " • couper toutes les commandes en cours\n" +
    " • couper le micro et la voix\n" +
    " • éteindre complètement JARVIS (sur tous les appareils)\n\n" +
    "Il faudra relancer DEMARRER_JARVIS.bat pour le redémarrer.\n\nConfirmer ?"
  );
  if (!ok) return;
  const btn = $("#adm-emergency") as HTMLButtonElement;
  if (!send({ type: "admin_emergency_stop" })) {
    alert("Pas de connexion au serveur JARVIS : impossible d'envoyer l'arrêt d'urgence.");
    return;
  }
  btn.disabled = true;
  btn.textContent = "⛔ EXTINCTION...";
}

function showEmergencyScreen(par?: string): void {
  if (document.getElementById("jarvis-emergency-screen")) return;
  const s = document.createElement("div");
  s.id = "jarvis-emergency-screen";
  const big = document.createElement("div");
  big.className = "big";
  big.textContent = "⛔ ARRÊT D'URGENCE";
  const small = document.createElement("div");
  small.className = "small";
  small.textContent = "Commandes et micro coupés — JARVIS est éteint." + (par ? ` (déclenché depuis ${par})` : "");
  const small2 = document.createElement("div");
  small2.className = "small";
  small2.textContent = "Relancez DEMARRER_JARVIS.bat pour le redémarrer.";
  s.append(big, small, small2);
  document.body.appendChild(s);
}

// ── Messages serveur ────────────────────────────────────────────────────────
/** Retourne true si le message a été consommé par le panneau admin. */
export function handleAdminMessage(data: any): boolean {
  if (!data || typeof data.type !== "string" || !data.type.startsWith("admin_")) return false;
  switch (data.type) {
    case "admin_status": {
      _authenticated = !!data.authenticated;
      if (_panel) {
        const txt = $("#adm-login-text");
        const btn = $("#adm-login-btn");
        if (!data.pin_defined && data.is_local) {
          txt.textContent = "Aucun code admin défini. Choisissez un code (4 caractères minimum) pour protéger les logs.";
          btn.textContent = "DÉFINIR LE CODE ADMIN";
        } else if (!data.pin_defined) {
          txt.textContent = "Aucun code admin défini. Il doit être créé depuis le PC hôte de JARVIS.";
          btn.textContent = "DÉVERROUILLER";
        } else {
          txt.textContent = "Accès réservé aux administrateurs. Entrez le code admin.";
          btn.textContent = "DÉVERROUILLER";
        }
        showAuthState();
      }
      if (!_authenticated) { _logs = []; _errors = []; _clients = []; }
      return true;
    }
    case "admin_auth_result": {
      _authenticated = !!data.success;
      if (!_authenticated && _panel) $("#adm-login-error").textContent = data.error || "Accès refusé.";
      showAuthState();
      return true;
    }
    case "admin_data": {
      _authenticated = true;
      _logs = (data.logs || []).slice(-MAX_LOGS);
      _errors = data.errors || [];
      _clients = data.clients || [];
      if (data.my_client_id) _myClientId = data.my_client_id;
      updateCounts();
      renderErrors();
      renderLogs();
      renderClients();
      showAuthState();
      if (_currentTab === "updates") send({ type: "admin_update_status" });
      return true;
    }
    case "admin_emergency_shutdown":
      // Envoyé à TOUS les clients : on affiche l'écran d'arrêt partout
      closeAdminPanel();
      showEmergencyScreen(data.par);
      return true;
    case "admin_clients":
      if (_authenticated) {
        _clients = data.clients || [];
        updateCounts();
        renderClients();
      }
      return true;
    case "admin_log":
      if (_authenticated && data.entry) appendLog(data.entry);
      return true;
    case "admin_cmd_error":
      if (_authenticated && data.entry) upsertError(data.entry);
      return true;
    case "admin_update_info":
      _updateInfo = data as AdminUpdateInfo;
      renderUpdateInfo();
      return true;
    case "admin_update_progress":
      if (_panel) updLog(String(data.msg || ""), String(data.msg || "").startsWith("✔") ? "ok" : "");
      return true;
    case "admin_update_done": {
      if (!_panel) return true;
      if (_publishing) {
        _publishing = false;
        ($("#adm-upd-publish") as HTMLButtonElement).textContent = "🚀 PUBLIER POUR TOUS LES JARVIS";
        if (data.success) {
          ($("#adm-upd-changelog") as HTMLTextAreaElement).value = "";
          ($("#adm-upd-version") as HTMLInputElement).dataset.auto = "1";
        }
      }
      if (data.success) updLog(`✔ JARVIS v${data.version} est en ligne pour tout le monde.`, "ok");
      else updLog("✖ " + (data.error || "Échec."), "ko");
      renderUpdateInfo();
      return true;
    }
  }
  return true;
}

// ── Initialisation ──────────────────────────────────────────────────────────
export function initAdminPanel(): void {
  if (_panel) return;
  _panel = buildPanel();

  document.getElementById("admin-btn")?.addEventListener("click", openAdminPanel);
  $("#adm-close").addEventListener("click", closeAdminPanel);
  _panel.querySelector(".adm-overlay")!.addEventListener("click", closeAdminPanel);
  document.addEventListener("keydown", ev => {
    if (ev.key === "Escape" && isOpen()) closeAdminPanel();
  });

  $("#adm-login-btn").addEventListener("click", submitPin);
  $("#adm-pin").addEventListener("keydown", ev => {
    if ((ev as KeyboardEvent).key === "Enter") submitPin();
    ev.stopPropagation(); // ne pas déclencher les raccourcis globaux du HUD
  });
  $("#adm-emergency").addEventListener("click", triggerEmergencyStop);
  $("#adm-logout").addEventListener("click", () => {
    send({ type: "admin_logout" });
    _authenticated = false;
    _logs = [];
    _errors = [];
    _clients = [];
    renderErrors();
    renderLogs();
    renderClients();
    showAuthState();
  });

  _panel.querySelectorAll(".adm-tab").forEach(b =>
    b.addEventListener("click", () => switchTab((b as HTMLElement).dataset.tab as AdminTab)));

  $("#adm-clear-errors").addEventListener("click", () => {
    if (confirm("Vider la liste des erreurs de commandes ?")) send({ type: "admin_clear_errors" });
  });
  $("#adm-clear-logs").addEventListener("click", () => {
    if (confirm("Vider les logs ?")) send({ type: "admin_clear_logs" });
  });
  $("#adm-export").addEventListener("click", exportLogs);

  $("#adm-upd-refresh").addEventListener("click", () => send({ type: "admin_update_status" }));
  $("#adm-upd-publish").addEventListener("click", publishUpdate);
  $("#adm-upd-save").addEventListener("click", saveUpdateConfig);
  $("#adm-upd-version").addEventListener("input", () => {
    ($("#adm-upd-version") as HTMLInputElement).dataset.auto = "0";
  });
  // Les champs de saisie ne doivent pas déclencher les raccourcis globaux du HUD
  _panel.querySelectorAll("#adm-body-updates input, #adm-body-updates textarea").forEach(el =>
    el.addEventListener("keydown", ev => ev.stopPropagation()));

  const search = $("#adm-search") as HTMLInputElement;
  search.addEventListener("input", () => { _search = search.value.trim().toLowerCase(); renderLogs(); });
  search.addEventListener("keydown", ev => ev.stopPropagation());
  const level = $("#adm-level") as HTMLSelectElement;
  level.addEventListener("change", () => { _levelFilter = level.value as any; renderLogs(); });
  const auto = $("#adm-autoscroll") as HTMLInputElement;
  auto.addEventListener("change", () => { _autoScroll = auto.checked; scrollLogsToBottom(); });

  switchTab(_currentTab);
  renderErrors();
  renderLogs();
  renderClients();
}
