/* J.A.R.V.I.S Launcher — interface */
"use strict";

const S = {
  state: {}, releases: [], launcherUpdate: null, busy: false, page: "home",
  heroTag: null, pickTag: null, files: [], deletions: [], changesEdited: false,
  workspace: null, lastPct: 0,
};
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function api(name, ...args) {
  if (!window.pywebview || !window.pywebview.api) return Promise.reject("pywebview indisponible");
  return window.pywebview.api[name](...args);
}

/* ---------------- navigation ---------------- */
function show(page) {
  S.page = page;
  document.querySelectorAll(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + page));
  document.querySelectorAll(".nav").forEach((n) => n.classList.toggle("active", n.dataset.page === page
    || (page === "product" && n.dataset.page === "library")));
  $("main").scrollTop = 0;
  if (page === "admin") renderAdmin();
  if (page === "supervision") startSup(); else stopSup();
}
document.querySelectorAll(".nav").forEach((n) => n.addEventListener("click", () => show(n.dataset.page)));
$("mini-dl").addEventListener("click", () => show("downloads"));
function openProduct() { hideMenu(); show("product"); }

/* ---------------- utilitaires ---------------- */
function toast(msg, kind = "") {
  const t = document.createElement("div");
  t.className = "toast " + kind;
  t.innerHTML = msg;
  $("toasts").appendChild(t);
  setTimeout(() => t.remove(), kind === "error" ? 9000 : 5000);
}
function modal(html) { $("modal-content").innerHTML = html; $("modal").classList.remove("hidden"); }
function closeModal() { $("modal").classList.add("hidden"); }
$("modal").addEventListener("mousedown", (e) => { if (e.target.id === "modal") closeModal(); });

function confirmBox(title, html, okLabel = "Confirmer", danger = false) {
  return new Promise((resolve) => {
    modal(`<h2>${title}</h2><div>${html}</div><div class="modal-actions">
      <button class="btn ghost" id="m-no">Annuler</button>
      <button class="btn ${danger ? "danger" : "primary"}" id="m-ok">${okLabel}</button></div>`);
    $("m-no").onclick = () => { closeModal(); resolve(false); };
    $("m-ok").onclick = () => { closeModal(); resolve(true); };
  });
}

function md(text) {
  const lines = esc(text).split(/\r?\n/);
  let html = "", inList = false;
  const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>").replace(/\*([^*\s][^*]*?)\*/g, "<i>$1</i>")
    .replace(/\[x\]/gi, "☑").replace(/\[ \]/g, "☐");
  for (const l of lines) {
    const li = l.match(/^\s*[-*]\s+(.*)/);
    if (li) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${inline(li[1])}</li>`; continue; }
    if (inList) { html += "</ul>"; inList = false; }
    if (/^\s*###\s/.test(l)) html += `<h3>${inline(l.replace(/^\s*###\s/, ""))}</h3>`;
    else if (/^\s*##\s/.test(l)) html += `<h2>${inline(l.replace(/^\s*##\s/, ""))}</h2>`;
    else if (l.trim()) html += `<p>${inline(l)}</p>`;
  }
  return html + (inList ? "</ul>" : "");
}
function summary(body) {
  const m = (body || "").match(/### Ce qui a change\s*\n([\s\S]*?)(\n###|$)/);
  const t = (m ? m[1] : (body || "").replace(/^##.*$/m, "")).replace(/[#*`>-]/g, " ").replace(/\s+/g, " ").trim();
  return t.length > 160 ? t.slice(0, 157) + "…" : t;
}
const fmtSize = (n) => n < 1024 ? n + " o" : n < 1048576 ? (n / 1024).toFixed(1) + " Ko" : (n / 1048576).toFixed(1) + " Mo";

/* ---------------- donnees ---------------- */
const visible = () => S.releases.filter((r) => !r.retired && (!r.beta || S.state.beta));
const latest = () => visible()[0] || null;
const byTag = (t) => S.releases.find((r) => r.tag === t);

function target() {
  return (S.pickTag && byTag(S.pickTag)) || latest();
}

function status() {
  const st = S.state, t = target();
  if (S.busy) return { label: "EN COURS…", text: "Opération en cours", pill: "blue" };
  if (!st.installed) return { label: "INSTALLER", text: "Non installé", pill: "" };
  if (t && st.installed_version !== t.tag) {
    return { label: "METTRE À JOUR", text: `Mise à jour disponible : ${t.tag}`, pill: "orange" };
  }
  return { label: "LANCER", text: st.installed_version ? `Installé · ${st.installed_version}` : "Installé", pill: "green" };
}

async function refresh(auto = false) {
  S.state = await api("get_state");
  render();
  const r = await api("get_releases");
  if (!r.ok) { $("tb-status").textContent = "Hors ligne"; toast(esc(r.error), "error"); render(); return; }
  S.releases = r.releases;
  S.launcherUpdate = r.launcher_update;
  $("tb-status").textContent = `Synchronisé à ${new Date().toLocaleTimeString().slice(0, 5)}`;
  render();
  const t = latest();
  if (auto && t && S.state.auto_update && S.state.installed && S.state.installed_version
      && S.state.installed_version !== t.tag && !S.busy) {
    toast(`Mise à jour automatique vers <b>${esc(t.tag)}</b>…`);
    install(t.tag);
  }
}

/* ---------------- rendu ---------------- */
function render() {
  const st = S.state, s = status(), L = latest();
  // compte
  const admin = st.admin;
  $("acc-name").textContent = admin || "Invité";
  $("acc-role").textContent = admin ? "Administrateur" : "Utilisateur";
  $("avatar").textContent = (admin || "?").slice(0, 1).toUpperCase();

  // boutons principaux
  for (const id of ["hero-btn", "side-btn", "tile-btn"]) { $(id).textContent = s.label; $(id).disabled = S.busy; }
  $("tile-status").textContent = s.text;
  $("side-badge").innerHTML = `<span class="pill ${s.pill}">${esc(s.text)}</span>`;

  // hero + carrousel
  const hero = byTag(S.heroTag) || L;
  if (hero) {
    $("hero-eyebrow").textContent = hero === L ? "DERNIÈRE VERSION" : hero.tag.toUpperCase();
    $("hero-name").textContent = `${hero.name} · ${hero.tag}`;
    $("hero-desc").textContent = summary(hero.body);
  } else {
    $("hero-name").textContent = S.releases.length ? "Aucune version publique" : "Connexion à GitHub…";
    $("hero-desc").textContent = "";
  }
  $("carousel").innerHTML = visible().slice(0, 5).map((r) => `
    <div class="car-item ${hero && r.tag === hero.tag ? "active" : ""}" data-tag="${esc(r.tag)}">
      <div class="car-thumb hero-art"><svg><use href="#orb"/></svg></div>
      <div><b>${esc(r.name)}</b><small>${esc(r.tag)} · ${esc(r.date)}</small>
      ${r.tag === st.installed_version ? '<br><span class="pill green">Installée</span>' : ""}
      ${r.beta ? '<br><span class="pill orange">Beta</span>' : ""}</div>
    </div>`).join("");
  document.querySelectorAll(".car-item").forEach((el) => el.onclick = () => { S.heroTag = el.dataset.tag; render(); });

  $("launcher-banner").classList.toggle("hidden", !S.launcherUpdate);
  $("launcher-new").textContent = S.launcherUpdate ? "v" + S.launcherUpdate : "";

  // cartes nouveautes
  const q = $("search").value.trim().toLowerCase();
  const match = (r) => !q || (r.tag + r.name + r.body).toLowerCase().includes(q);
  $("news-cards").innerHTML = visible().filter(match).slice(0, 6).map((r) => `
    <div class="card" data-tag="${esc(r.tag)}">
      <div class="card-art hero-art"><svg><use href="#orb"/></svg><span>${esc(r.tag)}</span></div>
      <div class="card-body"><b>${esc(r.name)}</b><small>${esc(r.date)} · par ${esc(r.author)}</small>
      <p>${esc(summary(r.body))}</p></div>
    </div>`).join("") || '<p class="muted">Aucune version.</p>';
  document.querySelectorAll(".card").forEach((el) => el.onclick = () => { S.pickTag = el.dataset.tag; openProduct(); render(); });

  // fiche produit
  const vs = $("version-select");
  vs.innerHTML = visible().map((r, i) => `<option value="${esc(r.tag)}">${esc(r.tag)} — ${esc(r.name)}${i === 0 ? " (dernière)" : ""}${r.beta ? " [beta]" : ""}</option>`).join("");
  if (target()) vs.value = target().tag;
  $("kv-installed").textContent = st.installed ? (st.installed_version || "inconnue") : "non installé";
  $("kv-latest").textContent = L ? L.tag : "—";
  $("kv-date").textContent = st.installed_at || "—";
  $("kv-repo").textContent = st.repo || "—";
  $("kv-repo").title = st.install_dir || "";
  $("timeline").innerHTML = S.releases.filter((r) => (!r.retired || st.admin) && (!r.beta || st.beta || st.admin)).filter(match).map((r) => `
    <div class="release">
      <div class="release-head"><h3>${esc(r.name)}</h3><span class="pill blue">${esc(r.tag)}</span>
        ${r.tag === st.installed_version ? '<span class="pill green">Installée</span>' : ""}
        ${r.beta ? '<span class="pill orange">Beta</span>' : ""}${r.retired ? '<span class="pill red">Retirée</span>' : ""}
        <span class="meta">${esc(r.date)} · ${esc(r.author)}</span></div>
      <div class="md">${md(r.body) || '<p class="muted">Pas de notes.</p>'}</div>
      ${r.retired || r.tag === st.installed_version ? "" : `<div class="actions"><button class="btn secondary sm" data-install="${esc(r.tag)}">Installer cette version</button></div>`}
    </div>`).join("") || '<p class="muted">Aucune version publiée pour le moment.</p>';
  document.querySelectorAll("[data-install]").forEach((b) => b.onclick = () => install(b.dataset.install));

  // parametres
  if (!$("s-repo").value) {
    $("s-repo").value = st.repo || ""; $("s-dir").value = st.install_dir || "";
    $("s-beta").checked = !!st.beta; $("s-auto").checked = st.auto_update !== false;
    $("s-token").value = st.has_token ? "********" : "";
    $("s-label").value = st.poste_label || ""; $("s-fleet-url").value = st.fleet_url || "";
    $("s-fleet-host").checked = st.fleet_host !== false;
  }
  $("about").textContent = `JARVIS Launcher v${st.launcher_version || "?"}`;
  if (S.page === "admin") renderAdminHeader();
}

function onVersionPick() { S.pickTag = $("version-select").value; render(); }
$("search").addEventListener("input", () => { if (!["home", "product"].includes(S.page)) show("product"); render(); });

/* ---------------- actions ---------------- */
async function mainAction() {
  if (S.busy) return show("downloads");
  const s = status(), t = target();
  if (s.label === "LANCER") {
    const r = await api("launch");
    r.ok ? toast("Lancement de JARVIS…", "ok") : toast(esc(r.error), "error");
    return;
  }
  if (!t) return toast("Aucune version disponible.", "error");
  install(t.tag);
}

async function install(tag) {
  const r = byTag(tag);
  const res = await api("install", tag, r ? r.name : "");
  if (!res.ok) toast(esc(res.error), "error");
}

function verify() {
  hideMenu();
  const st = S.state;
  const tag = (st.installed_version && byTag(st.installed_version) && !byTag(st.installed_version).retired)
    ? st.installed_version : (target() && target().tag);
  if (!tag) return toast("Aucune version disponible.", "error");
  install(tag);
}

async function updateLauncher() {
  const r = await api("update_launcher");
  if (!r.ok) toast(esc(r.error), "error");
}

function toggleMenu(e) {
  const m = $("tile-menu");
  m.style.left = e.clientX + "px"; m.style.top = e.clientY + "px";
  m.classList.toggle("hidden");
}
function hideMenu() { $("tile-menu").classList.add("hidden"); }
document.addEventListener("click", (e) => { if (!e.target.closest(".icon-btn")) hideMenu(); });

/* ---------------- parametres ---------------- */
async function chooseDir() { const d = await api("choose_dir"); if (d) $("s-dir").value = d; }
async function saveSettings() {
  const r = await api("save_settings", {
    repo: $("s-repo").value, install_dir: $("s-dir").value, beta: $("s-beta").checked,
    auto_update: $("s-auto").checked, token: $("s-token").value,
    poste_label: $("s-label").value, fleet_url: $("s-fleet-url").value, fleet_host: $("s-fleet-host").checked,
  });
  if (!r.ok) return toast(esc(r.error), "error");
  toast("Paramètres enregistrés.", "ok");
  refresh();
}

/* ---------------- evenements Python ---------------- */
window.onEvent = (ev) => {
  const d = ev.data;
  if (ev.kind === "log") {
    const log = $("log");
    log.textContent += d + "\n";
    if (log.textContent.length > 200000) log.textContent = log.textContent.slice(-150000);
    log.scrollTop = log.scrollHeight;
  } else if (ev.kind === "progress") {
    const pct = d.total ? Math.round((d.done / d.total) * 100) : 0;
    for (const id of ["dl-bar", "mini-bar"]) $(id).style.width = pct + "%";
    document.querySelector("#tile-progress i").style.width = pct + "%";
    $("dl-label").textContent = d.label; $("mini-label").textContent = d.label;
    $("dl-pct").textContent = pct + " %";
  } else if (ev.kind === "task") {
    if (d.state === "start") {
      S.busy = true;
      $("dl-title").textContent = d.title; $("mini-title").textContent = d.title;
      $("mini-dl").classList.remove("hidden"); $("nav-dl-dot").classList.remove("hidden");
      $("tile-progress").classList.remove("hidden");
    } else {
      S.busy = false;
      $("mini-dl").classList.add("hidden"); $("nav-dl-dot").classList.add("hidden");
      $("tile-progress").classList.add("hidden");
      if (d.state === "error") {
        $("dl-title").textContent = d.title + " — échec";
        toast(`<b>${esc(d.title)}</b><br>${esc(d.error)}`, "error");
      } else {
        $("dl-title").textContent = d.title + " — terminé";
        onTaskDone(d);
      }
      refresh();
    }
    render();
  } else if (ev.kind === "drop") {
    $("drop-overlay").classList.add("hidden");
    if (S.page === "admin" && S.state.admin) addPaths(d);
    else toast("Pour publier des fichiers, ouvrez <b>Administration</b>.");
  }
};

function onTaskDone(d) {
  const r = d.result || {};
  if (r.url) {
    toast(`Version <b>${esc(r.tag)}</b> publiée ✔`, "ok");
    resetPublishForm();
  } else if (r.folder) {
    S.workspace = r.folder;
    toast("Espace de travail prêt. Modifiez les fichiers puis cliquez sur <b>Analyser l'espace de travail</b>.", "ok");
    renderWorkspaceHint();
  } else if ("fixed" in r) {
    toast(r.fixed ? `${r.fixed} fichier(s) installé(s) ou réparé(s).` : "Tous les fichiers sont intacts ✔", "ok");
  }
}

/* glisser-deposer : surbrillance */
let dragDepth = 0;
document.addEventListener("dragenter", () => {
  dragDepth++;
  if (S.page === "admin" && S.state.admin) { $("drop-overlay").classList.remove("hidden"); $("dropzone").classList.add("over"); }
});
document.addEventListener("dragleave", () => {
  if (--dragDepth <= 0) { dragDepth = 0; $("drop-overlay").classList.add("hidden"); $("dropzone").classList.remove("over"); }
});
document.addEventListener("drop", () => { dragDepth = 0; $("drop-overlay").classList.add("hidden"); $("dropzone").classList.remove("over"); });

/* ================= ADMINISTRATION ================= */
const TPL_TESTS = "- [x] JARVIS démarre sans erreur\n- [ ] Commandes vocales testées\n- [ ] Testé sur un autre poste\n- [ ] Aucune clé API ni donnée personnelle dans les fichiers";
const TPL_RISKS = "Aucun risque connu.\nEn cas de problème : retirer cette version dans Administration > Versions publiées (les postes reviennent à la version précédente).";
const TPL_WHY = "Problème constaté / demande : ";

async function adminLogin() {
  const tok = $("admin-token").value.trim();
  if (!tok) return toast("Collez votre jeton GitHub.", "error");
  const r = await api("admin_login", tok);
  $("admin-token").value = "";
  if (!r.ok) return toast(esc(r.error), "error");
  toast(`Connecté en tant que <b>${esc(r.login)}</b>`, "ok");
  await refresh();
  renderAdmin();
}
async function adminLogout() { await api("admin_logout"); await refresh(); renderAdmin(); }

document.querySelectorAll("[data-atab]").forEach((t) => t.onclick = () => {
  document.querySelectorAll("[data-atab]").forEach((x) => x.classList.toggle("active", x === t));
  $("atab-publish").classList.toggle("hidden", t.dataset.atab !== "publish");
  $("atab-manage").classList.toggle("hidden", t.dataset.atab !== "manage");
});

function renderAdminHeader() {
  const admin = S.state.admin;
  $("admin-login").classList.toggle("hidden", !!admin);
  $("admin-panel").classList.toggle("hidden", !admin);
  if (!admin) return;
  $("admin-name").textContent = admin;
  const base = $("base-select"), cur = base.value;
  base.innerHTML = S.releases.map((r) => `<option value="${esc(r.tag)}">${esc(r.tag)} — ${esc(r.name)}${r.retired ? " [retirée]" : r.beta ? " [beta]" : ""}</option>`).join("");
  if (cur && byTag(cur)) base.value = cur;
  renderManage();
}

async function renderAdmin() {
  renderAdminHeader();
  if (!S.state.admin) return;
  if (!$("r-version").value) $("r-version").value = await api("admin_next_version");
  if (!$("r-tests").value) $("r-tests").value = TPL_TESTS;
  if (!$("r-risks").value) $("r-risks").value = TPL_RISKS;
  if (!$("r-why").value) $("r-why").value = TPL_WHY;
  if (!$("r-changes").value) prefillChanges();
}

/* ---- etape 1 : base / espace de travail ---- */
async function openWorkspace() {
  const base = $("base-select").value;
  if (!base) return;
  const r = await api("admin_workspace", base);
  if (!r.ok) toast(esc(r.error), "error");
}
function renderWorkspaceHint() {
  let el = $("ws-hint");
  if (!el) {
    el = document.createElement("div"); el.id = "ws-hint"; el.className = "row";
    $("base-select").parentElement.after(el);
  }
  el.innerHTML = `<span class="pill blue">Espace de travail</span><code>${esc(S.workspace)}</code>
    <button class="btn primary sm" id="ws-scan">Analyser l'espace de travail</button>
    <button class="btn ghost sm" id="ws-open">Ouvrir</button>`;
  $("ws-scan").onclick = () => addPaths([S.workspace]);
  $("ws-open").onclick = () => api("open_dir", S.workspace);
}

async function onBaseChange() {
  if (!S.files.length) return;
  const base = $("base-select").value;
  for (const f of S.files) Object.assign(f, { note: "" }, await api("admin_file_status", f.local, f.path, base));
  S.files.forEach((f) => { f.on = ["modifie", "nouveau"].includes(f.status); });
  renderFiles();
  toast("Statuts recalculés par rapport à " + esc(base));
}

/* ---- etape 2 : fichiers ---- */
async function pickFiles(folder) {
  const paths = await api("admin_pick", folder);
  if (paths && paths.length) addPaths(paths);
}

async function addPaths(paths) {
  const base = $("base-select").value;
  if (!base) return toast("Choisissez d'abord la version de départ.", "error");
  toast("Analyse des fichiers…");
  const r = await api("admin_resolve", paths, base);
  if (!r.ok) return toast(esc(r.error), "error");
  for (const it of r.items) {
    it.on = ["modifie", "nouveau"].includes(it.status);
    const i = S.files.findIndex((f) => f.path === it.path);
    if (i >= 0) S.files[i] = it; else S.files.push(it);
  }
  for (const d of r.deletions) if (!S.deletions.find((x) => x.path === d)) S.deletions.push({ path: d, on: false });
  const changed = r.items.filter((i) => i.on).length, same = r.items.filter((i) => i.status === "identique").length;
  toast(`${changed} fichier(s) à publier${same ? `, ${same} identique(s) ignoré(s)` : ""}.`, changed ? "ok" : "");
  renderFiles();
  if (!S.changesEdited) prefillChanges();
}

const STATUS_PILL = { modifie: ["orange", "Modifié"], nouveau: ["blue", "Nouveau"], identique: ["", "Identique"], bloque: ["red", "Bloqué"] };

function renderFiles() {
  const has = S.files.length || S.deletions.length;
  $("files-wrap").classList.toggle("hidden", !has);
  const tb = $("files-table").querySelector("tbody");
  tb.innerHTML = S.files.map((f, i) => {
    const [cls, lab] = STATUS_PILL[f.status] || ["", f.status];
    const can = ["modifie", "nouveau"].includes(f.status);
    return `<tr class="${f.on ? "" : "off"}">
      <td><input type="checkbox" data-i="${i}" class="f-on" ${f.on ? "checked" : ""} ${can ? "" : "disabled"}></td>
      <td><span class="pill ${cls}">${lab}</span>${f.note ? `<span class="note">${esc(f.note)}</span>` : ""}</td>
      <td><input type="text" data-i="${i}" class="f-path" value="${esc(f.path)}" title="${esc(f.local)}"></td>
      <td class="muted">${fmtSize(f.size)}</td>
      <td><button class="icon-btn f-del" data-i="${i}" title="Retirer"><svg><use href="#i-x"/></svg></button></td></tr>`;
  }).join("");
  tb.querySelectorAll(".f-on").forEach((c) => c.onchange = () => { S.files[c.dataset.i].on = c.checked; renderFiles(); if (!S.changesEdited) prefillChanges(); });
  tb.querySelectorAll(".f-del").forEach((b) => b.onclick = () => { S.files.splice(b.dataset.i, 1); renderFiles(); if (!S.changesEdited) prefillChanges(); });
  tb.querySelectorAll(".f-path").forEach((inp) => inp.onchange = async () => {
    const f = S.files[inp.dataset.i];
    f.path = inp.value.trim().replace(/\\/g, "/").replace(/^\/+/, "");
    Object.assign(f, { note: "" }, await api("admin_file_status", f.local, f.path, $("base-select").value));
    f.on = ["modifie", "nouveau"].includes(f.status);
    renderFiles(); if (!S.changesEdited) prefillChanges();
  });

  $("del-wrap").classList.toggle("hidden", !S.deletions.length);
  $("del-list").innerHTML = S.deletions.map((d, i) =>
    `<label><input type="checkbox" data-d="${i}" ${d.on ? "checked" : ""}> ${esc(d.path)}</label>`).join("");
  $("del-list").querySelectorAll("input").forEach((c) => c.onchange = () => { S.deletions[c.dataset.d].on = c.checked; if (!S.changesEdited) prefillChanges(); renderSummary(); });
  renderSummary();
}
function renderSummary() {
  const n = S.files.filter((f) => f.on).length, d = S.deletions.filter((x) => x.on).length;
  $("files-summary").textContent = `${n} fichier(s) à publier · ${d} suppression(s)`;
}
function clearFiles() { S.files = []; S.deletions = []; renderFiles(); if (!S.changesEdited) prefillChanges(); }

/* ---- etape 3 : rapport ---- */
function prefillChanges() {
  const on = S.files.filter((f) => f.on), del = S.deletions.filter((d) => d.on);
  const lines = [
    ...on.map((f) => `- ${f.path} : (décrivez la modification)`),
    ...del.map((d) => `- ${d.path} : supprimé`),
  ];
  $("r-changes").value = lines.length ? lines.join("\n") : "- (décrivez la modification)";
}
$("r-changes").addEventListener("input", () => { S.changesEdited = true; });

function reportFields() {
  return {
    name: $("r-name").value.trim(), type: $("r-type").value, changes: $("r-changes").value.trim(),
    why: $("r-why").value.trim() === TPL_WHY.trim() ? "" : $("r-why").value.trim(),
    tests: $("r-tests").value.trim(), risks: $("r-risks").value.trim(),
  };
}

function reportMarkdown() {
  const r = reportFields(), v = $("r-version").value.trim();
  let out = `## ${r.name || "(sans nom)"}\n\n**Type :** ${r.type}  \n**Version :** ${v} (basée sur ${$("base-select").value})  \n**Publiée par :** ${S.state.admin}\n\n`;
  for (const [k, t] of [["changes", "Ce qui a changé"], ["why", "Pourquoi"], ["tests", "Tests effectués"], ["risks", "Risques / points d'attention"]])
    if (r[k]) out += `### ${t}\n${r[k]}\n\n`;
  return out;
}
function previewReport() {
  modal(`<h2>Aperçu du rapport</h2><div class="md">${md(reportMarkdown())}</div>
    <div class="modal-actions"><button class="btn primary" onclick="closeModal()">Fermer</button></div>`);
}

function validate() {
  const r = reportFields(), errs = [];
  if (!S.files.some((f) => f.on) && !S.deletions.some((d) => d.on)) errs.push("Ajoutez au moins un fichier modifié.");
  if (S.files.some((f) => f.on && f.status === "bloque")) errs.push("Un fichier bloqué est sélectionné.");
  if (r.name.length < 4) errs.push("Donnez un nom à la mise à jour.");
  if (!/^v?\d+(\.\d+){0,3}(-[A-Za-z0-9.]+)?$/.test($("r-version").value.trim())) errs.push("Numéro de version invalide (ex : v1.2).");
  if (!r.changes || r.changes.includes("(décrivez la modification)")) errs.push("Complétez « Ce qui a changé » (remplacez les « (décrivez la modification) »).");
  if (!r.tests) errs.push("Indiquez les tests effectués.");
  return errs;
}

async function publish() {
  const errs = validate();
  if (errs.length) return toast("<b>Rapport incomplet</b><br>" + errs.map(esc).join("<br>"), "error");
  const files = S.files.filter((f) => f.on), dels = S.deletions.filter((d) => d.on).map((d) => d.path);
  const v = $("r-version").value.trim(), beta = $("r-beta").checked;
  const ok = await confirmBox("Publier " + esc(v) + " ?",
    `<p><b>${esc($("r-name").value)}</b> — basée sur ${esc($("base-select").value)}</p>
     <p>${files.length} fichier(s) envoyé(s), ${dels.length} suppression(s).</p>
     <p>${beta ? "Visible seulement par les <b>testeurs beta</b>." : "Tous les postes recevront cette mise à jour <b>automatiquement</b>."}</p>`,
    "Publier");
  if (!ok) return;
  const r = await api("admin_publish", {
    base: $("base-select").value, version: v, beta, report: reportFields(),
    files: files.map((f) => ({ local: f.local, path: f.path, status: f.status })), deletions: dels,
  });
  if (!r.ok) toast(esc(r.error), "error"); else show("downloads");
}

function resetPublishForm() {
  S.files = []; S.deletions = []; S.changesEdited = false;
  for (const id of ["r-name", "r-version", "r-changes", "r-why", "r-tests", "r-risks"]) $(id).value = "";
  $("r-beta").checked = false;
  renderFiles();
  if (S.page === "admin") renderAdmin();
}

/* ---- versions publiees ---- */
function renderManage() {
  const tb = $("manage-table").querySelector("tbody");
  tb.innerHTML = S.releases.map((r, i) => {
    const st = r.retired ? ["red", "Retirée"] : r.beta ? ["orange", "Beta"] : ["green", "Publique"];
    return `<tr><td><b>${esc(r.tag)}</b>${r.tag === S.state.installed_version ? ' <span class="pill blue">ici</span>' : ""}</td>
      <td>${esc(r.name)}</td><td class="muted">${esc(r.date)}</td><td class="muted">${esc(r.author)}</td>
      <td><span class="pill ${st[0]}">${st[1]}</span></td>
      <td><div class="acts">
        <button class="btn ghost sm" data-a="report" data-i="${i}">Rapport</button>
        ${r.retired || r.beta ? `<button class="btn secondary sm" data-a="public" data-i="${i}">Rendre publique</button>` : ""}
        ${!r.beta && !r.retired ? `<button class="btn secondary sm" data-a="beta" data-i="${i}">Passer en beta</button>` : ""}
        ${!r.retired ? `<button class="btn danger sm" data-a="retire" data-i="${i}">Retirer</button>` : ""}
        <button class="btn secondary sm" data-a="restore" data-i="${i}">Republier</button>
        <button class="btn ghost sm" data-a="work" data-i="${i}">Travailler dessus</button>
      </div></td></tr>`;
  }).join("") || '<tr><td colspan="6" class="muted">Aucune version.</td></tr>';
  tb.querySelectorAll("[data-a]").forEach((b) => b.onclick = () => manageAction(b.dataset.a, S.releases[b.dataset.i]));
}

async function manageAction(a, r) {
  if (a === "report") {
    return modal(`<h2>${esc(r.name)} <span class="pill blue">${esc(r.tag)}</span></h2><div class="md">${md(r.body)}</div>
      <div class="modal-actions"><button class="btn ghost" onclick="api('open_url','${esc(r.url)}')">Voir sur GitHub</button>
      <button class="btn primary" onclick="closeModal()">Fermer</button></div>`);
  }
  if (a === "work") {
    $("base-select").value = r.tag;
    document.querySelector('[data-atab="publish"]').click();
    return openWorkspace();
  }
  if (a === "restore") return restoreModal(r);
  const mode = a === "retire" ? "retiree" : a;
  const msgs = {
    retiree: `La version <b>${esc(r.tag)}</b> sera cachée. Les postes qui l'ont installée reviendront automatiquement à la version publique précédente.`,
    beta: `La version <b>${esc(r.tag)}</b> ne sera plus visible que par les testeurs beta.`,
    public: `La version <b>${esc(r.tag)}</b> sera visible par tout le monde.`,
  };
  if (!(await confirmBox("Changer la visibilité", msgs[mode], "Confirmer", mode === "retiree"))) return;
  const res = await api("admin_visibility", r.id, mode, r.body);
  if (!res.ok) return toast(esc(res.error), "error");
  toast("Visibilité mise à jour.", "ok");
  refresh();
}

async function restoreModal(r) {
  const next = await api("admin_next_version");
  modal(`<h2>Republier ${esc(r.tag)}</h2>
    <p class="muted">Le contenu exact de <b>${esc(r.tag)}</b> devient une nouvelle version officielle. Tous les postes s'y mettront à jour.</p>
    <div class="form">
      <div class="form-row"><label>Nouvelle version *<input id="rs-v" value="${esc(next)}"></label>
      <label>Nom *<input id="rs-name" value="Retour à ${esc(r.tag)}"></label></div>
      <label>Pourquoi revenir à cette version ? *<textarea id="rs-why" rows="3" placeholder="Ex : la ${esc(next)} faisait planter la reconnaissance vocale"></textarea></label>
      <label class="check"><input type="checkbox" id="rs-beta"> Publier en beta</label>
    </div>
    <div class="modal-actions"><button class="btn ghost" onclick="closeModal()">Annuler</button>
    <button class="btn primary" id="rs-ok">Republier</button></div>`);
  $("rs-ok").onclick = async () => {
    const why = $("rs-why").value.trim(), name = $("rs-name").value.trim();
    if (!why || !name) return toast("Le nom et la raison sont obligatoires.", "error");
    closeModal();
    const res = await api("admin_restore", {
      source: r.tag, version: $("rs-v").value.trim(), beta: $("rs-beta").checked,
      report: { name, type: "Retour arrière", changes: `- Retour au contenu de ${r.tag}`, why, tests: "", risks: "" },
    });
    if (!res.ok) toast(esc(res.error), "error"); else show("downloads");
  };
}

/* ================= SUPERVISION ================= */
let supTimer = null;
function startSup() { renderSupervision(); if (!supTimer) supTimer = setInterval(() => renderSupervision(), 4000); }
function stopSup() { if (supTimer) { clearInterval(supTimer); supTimer = null; } }

const gaugeColor = (v) => v == null ? "#3a3a42" : v < 60 ? "#3ecf6e" : v < 85 ? "#ffb020" : "#ff5a52";
function setGauge(id, v) {
  const g = $(id), col = gaugeColor(v), deg = (v || 0) * 3.6;
  g.style.background = `conic-gradient(${col} ${deg}deg, #2a2a30 0deg)`;
  $(id + "-v").textContent = v == null ? "—" : v + " %";
}
function fmtBytes(n) {
  if (!n) return "—";
  const u = ["o", "Ko", "Mo", "Go", "To"]; let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return n.toFixed(i >= 3 ? 1 : 0) + " " + u[i];
}
function seen(s) {
  if (s < 60) return "il y a " + s + " s";
  if (s < 3600) return "il y a " + Math.round(s / 60) + " min";
  if (s < 86400) return "il y a " + Math.round(s / 3600) + " h";
  return "il y a " + Math.round(s / 86400) + " j";
}
function dur(s) {
  if (s < 60) return s + " s";
  if (s < 3600) return Math.floor(s / 60) + " min";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h + " h" + (m ? " " + m : "");
}
const STATE_LABELS = { veille: "En veille", idle: "En veille", ecoute: "À l'écoute", listening: "À l'écoute",
  searching: "Recherche…", thinking: "Réflexion…", parle: "Parle", speaking: "Parle" };
const stateLabel = (s) => STATE_LABELS[s] || s || "—";

async function renderSupervision(manual) {
  let d;
  try { d = await api("get_supervision"); } catch (e) { return; }
  if (S.page !== "supervision") return;
  const me = d.self || {};
  $("self-label").textContent = me.label || "Ce poste";
  $("self-sub").textContent = `${me.host || ""} · ${me.user || ""}`;
  $("self-ver").textContent = me.jarvis_installed ? (me.jarvis_version || "inconnue") : "non installé";
  $("self-os").textContent = me.os || "—";
  $("self-user").textContent = me.user || "—";
  $("self-launcher").textContent = "v" + (me.launcher || "?");
  const run = $("self-run");
  run.textContent = me.jarvis_running ? "JARVIS en marche" : "JARVIS arrêté";
  run.className = "pill " + (me.jarvis_running ? "green" : "");
  setGauge("g-cpu", me.cpu); setGauge("g-ram", me.ram_pct); setGauge("g-disk", me.disk_pct);

  const jb = $("self-jarvis"), hasJ = me.jarvis_running && me.jarvis_clients != null;
  jb.classList.toggle("hidden", !hasJ);
  if (hasJ) {
    $("self-jstate").innerHTML = `<span class="state-dot"></span>${esc(stateLabel(me.jarvis_state))}`;
    $("self-jclients").textContent = `${me.jarvis_clients} (${me.jarvis_web || 0} web · ${me.jarvis_mobile || 0} mobile)`;
    $("self-jcmd").textContent = me.jarvis_last_command || "—";
    $("self-juptime").textContent = dur(me.jarvis_uptime_s || 0);
  }

  const n = d.online_count || 0;
  $("sup-count").textContent = `${n}/${d.total || 0}`;
  $("nav-sup-count").textContent = n;
  $("sup-sub").textContent = `${n} poste(s) en ligne sur ${d.total || 0} connu(s).`;
  const host = d.hosting ? "Ce poste héberge le serveur de parc." : "";
  $("server-line").innerHTML = d.server
    ? `<span class="pill ${d.server_ok ? "green" : "red"}">${d.server_ok ? "Serveur joignable" : "Serveur injoignable"}</span>
       <code>${esc(d.server)}</code> ${esc(host)}`
    : '<span class="muted">Aucun serveur de parc configuré (Paramètres).</span>';

  $("postes").innerHTML = (d.postes || []).map((p) => `
    <div class="poste ${p.is_self ? "self" : ""} ${p.online ? "" : "off"}">
      <div class="poste-head">
        <span class="statut ${p.online ? "on" : ""}"></span>
        <b>${esc(p.label || p.host || "Poste")}</b>
        ${p.is_self ? '<span class="pill blue" style="margin-left:auto">ce poste</span>' : ""}
      </div>
      <small>${esc(p.host || "")} · ${esc(p.user || "")}</small>
      <div class="poste-meta" style="margin-top:10px"><span>Processeur</span><b>${p.cpu == null ? "—" : p.cpu + " %"}</b></div>
      <div class="mbar"><i style="width:${p.cpu || 0}%;background:${gaugeColor(p.cpu)}"></i></div>
      <div class="poste-meta"><span>Mémoire ${p.ram_total ? "(" + fmtBytes(p.ram_used) + " / " + fmtBytes(p.ram_total) + ")" : ""}</span><b>${p.ram_pct == null ? "—" : p.ram_pct + " %"}</b></div>
      <div class="mbar"><i style="width:${p.ram_pct || 0}%;background:${gaugeColor(p.ram_pct)}"></i></div>
      <div class="poste-meta"><span>Disque</span><b>${p.disk_pct == null ? "—" : p.disk_pct + " %"}</b></div>
      <div class="mbar"><i style="width:${p.disk_pct || 0}%;background:${gaugeColor(p.disk_pct)}"></i></div>
      <div class="badges">
        <span class="pill ${p.jarvis_running ? "green" : ""}">${p.jarvis_running ? "JARVIS en marche" : "JARVIS arrêté"}</span>
        ${p.jarvis_running && p.jarvis_clients != null ? `<span class="pill blue">${p.jarvis_clients} client(s)</span>` : ""}
        ${p.jarvis_running && p.jarvis_state ? `<span class="pill">${esc(stateLabel(p.jarvis_state))}</span>` : ""}
        <span class="pill blue">${esc(p.jarvis_version || "—")}</span>
        ${p.admin ? `<span class="pill orange">admin : ${esc(p.admin)}</span>` : ""}
        <span class="pill">${esc(seen(p.seen_s || 0))}</span>
      </div>
      ${p.jarvis_running && p.jarvis_last_command ? `<small style="display:block;margin-top:8px">🗣️ ${esc(p.jarvis_last_command)}</small>` : ""}
    </div>`).join("") || '<p class="muted">Aucun poste pour le moment.</p>';
}

/* ---------------- demarrage ---------------- */
async function init() {
  show("home");
  await refresh(true);
  setInterval(() => { if (!S.busy) refresh(true); }, 10 * 60 * 1000);
  setInterval(async () => {  // compteur de postes en ligne, meme hors de la page
    if (S.page === "supervision") return;
    try { const d = await api("get_supervision"); $("nav-sup-count").textContent = d.online_count || 0; } catch (e) {}
  }, 30000);
}
window.addEventListener("pywebviewready", init);
