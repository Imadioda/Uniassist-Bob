"use strict";
const el = id => document.getElementById(id);
const panel = el("panel"), bubble = el("bubble"), feed = el("feed");
const input = el("question"), statusLine = el("status");
let session = "", token = "", pending = false, lastOpener = bubble;
async function connect() {
  const response = await fetch("/api/config");
  if (!response.ok) throw new Error("Le serveur local ne répond pas.");
  const config = await response.json();
  token = config.token;
  el("mode").hidden = config.online;
  el("privateMode").hidden = !config.online || !config.localSwitch;
  if (!config.online) el("mode").textContent = "Aide aux étudiants · Mode local";

}
async function post(route, data, retry=true) {
  if (route === "/api/chat") data.local = data.local ?? el("localOnly").checked;
  if (!token) await connect();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 90000);
  try {
    const res = await fetch(route, {
      method: "POST", headers: {"Content-Type":"application/json", "X-UniAssist":token},
      body: JSON.stringify({...data, session}), signal: controller.signal
    });
    if (res.status === 403 && retry) {
      await connect();
      return post(route, data, false);
    }
    if (res.status === 403) throw new Error("Accès refusé. Recharge la page.");
    const result = await res.json();
    if (!res.ok) throw new Error(result.error || "Connexion interrompue. Vérifiez le terminal.");
    return result;
  } catch (error) {
    if (error.name === "AbortError") throw new Error("Le serveur local n’a pas répondu en 90 s. Consultez le terminal avant de réessayer.");
    throw error;
  } finally { clearTimeout(timer); }
}
function lock(value) {
  pending = value;
  el("send").disabled = value || !input.value.trim();
  el("fresh").disabled = value;
  el("localOnly").disabled = value;
  document.querySelectorAll("[data-q], .follow button").forEach(b => b.disabled = value);
}
function studentText(text) {
  if (!/gemini/i.test(text)) return text;
  const start = text.search(/Extraits du catalogue|Catalogue extracts/i);
  return "Le service de réponse est momentanément indisponible." +
    (start >= 0 ? "\n\n" + text.slice(start).replace(/gemini/gi, "assistant") : " Réessaie dans un instant.");
}
function message(text, mine=false) {
  const entry = document.createElement("div");
  entry.className = mine ? "message mine" : "message";
  entry.textContent = text;
  const row = document.createElement("article");
  row.className = mine ? "turn user-turn" : "turn";
  const label = document.createElement("div");
  label.className = "byline";
  if (!mine) {
    const avatar = document.createElement("img");
    avatar.src = "/bob.png"; avatar.alt = "";
    label.append(avatar);
  }
  const time = document.createElement("time");
  const now = new Date();
  time.dateTime = now.toISOString();
  time.textContent = now.toLocaleTimeString("fr-FR", {hour:"2-digit", minute:"2-digit"});
  label.append(mine ? "Toi" : "Bob", time);
  row.append(label, entry); feed.append(row);
  feed.scrollTop = feed.scrollHeight;
  return entry;
}
function welcome() {
  feed.replaceChildren();
  const hello = message("Bonjour, moi c’est Bob ! Tu prépares ton entrée à Paris Cité ou tu y étudies déjà ? Dis-moi ce que tu cherches.");
  choices(hello, ["Trouver une formation", "Voir les cours", "Mes démarches", "Vie étudiante", "PASS et LAS"]);
}
function choices(entry, items) {
  if (!items.length) return;
  const group = document.createElement("div");
  group.className = "follow";
  for (const word of items) {
    const button = document.createElement("button");
    button.textContent = word;
    button.addEventListener("click", () => ask(word));
    group.append(button);
  }
  entry.append(group);
}
function options(entry, text) {
  const lines = text.split("\n");
  if (!lines.some(line => /^\s*1\. /.test(line))) return;
  entry.replaceChildren();
  for (const line of lines) {
    const option = line.match(/^\s*(\d+)\. (.+)/);
    if (!option) {
      entry.append(line + "\n");
      continue;
    }
    const button = document.createElement("button");
    button.className = "option";
    button.textContent = line.trim();
    button.addEventListener("click", () => ask(option[1], line.trim()));
    entry.append(button);
  }
}
function openChat(trigger) {
  lastOpener = trigger;
  panel.hidden = false;
  bubble.hidden = true;
  bubble.setAttribute("aria-expanded", "true");
  if (el("feedback").hidden) { resizeInput(); input.focus(); } else el("kind").focus();
}
function closeChat() {
  panel.hidden = true;
  bubble.hidden = false;
  bubble.setAttribute("aria-expanded", "false");
  (lastOpener.disabled ? bubble : lastOpener).focus();
}
function sourceURL(value) {
  try {
    const url = new URL(value);
    if (url.protocol === "https:" && !url.username && !url.password) return url;
  } catch {}
  return null;
}
function sources(entry, urls) {
  const details = document.createElement("details"), summary = document.createElement("summary");
  summary.textContent = "Voir les sources";
  details.append(summary);
  for (const value of new Set(urls)) {
    const url = sourceURL(value);
    if (!url) continue;
    const link = document.createElement("a");
    link.href = url.href; link.target = "_blank"; link.rel = "noopener noreferrer";
    const segment = url.pathname.split("/").filter(Boolean).pop() || url.hostname;
    link.textContent = segment.replace(/\.html?$/, "").replace(/-[A-Z0-9]{6,}$/, "").replaceAll("-", " ");
    if (segment !== url.hostname) link.textContent += " · " + url.hostname;
    details.append(link);
  }
  if (details.childElementCount === 2) {
    const link = details.lastElementChild;
    link.className = "singleSource";
    entry.append(link);
  } else if (details.childElementCount > 2) {
    summary.textContent = "Voir les sources (" + (details.childElementCount - 1) + ")";
    entry.append(details);
  }
}
async function ask(text, label=text) {
  text = text.trim();
  if (!text || pending) return;
  const previous = [...feed.querySelectorAll(".option:enabled")];
  const suggestions = [...feed.querySelectorAll(".follow")];
  previous.forEach(b => b.disabled = true);
  if (input.value.trim() === text) input.value = "";
  resizeInput();
  lock(true); const sent = message(label, true);
  statusLine.textContent = "Bob consulte les sources…";
  const start = Date.now();
  const timer = setInterval(() => {
    const seconds = Math.floor((Date.now() - start) / 1000);
    statusLine.textContent = "Recherche en cours · " + seconds + " s";
  }, 2000);
  try {
    const reply = await post("/api/chat", {question:text});
    if (reply.expired) {
      session = "";
      suggestions.forEach(group => group.remove());
      sent.parentElement.remove();
      statusLine.textContent = "La session a expiré. Précise la formation dans ta prochaine question.";
      if (!input.value) input.value = label;
      resizeInput();
      return;
    }
    session = reply.session;
    suggestions.forEach(group => group.remove());
    const entry = message(studentText(reply.answer));
    if (reply.menu) options(entry, reply.answer);
    if (reply.sources.includes(reply.answer) && sourceURL(reply.answer)) {
      const link = document.createElement("a");
      link.href = reply.answer;
      link.textContent = "Ouvrir la fiche officielle";
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      entry.replaceChildren(link);
    } else if (reply.sources.length) {
      sources(entry, reply.sources);
    }
    choices(entry, reply.choices || []);
    statusLine.textContent = "";
    feed.scrollTop = entry.parentElement.offsetTop - feed.offsetTop - 8;
  } catch (error) {
    sent.parentElement.remove();
    previous.forEach(b => b.disabled = false);
    statusLine.textContent = error instanceof TypeError ? "Connexion impossible. Vérifie que le serveur est ouvert." : studentText(error.message);
    if (!input.value) input.value = text;
    resizeInput();
  } finally {
    clearInterval(timer);
    lock(false);
    if (!panel.hidden && el("feedback").hidden && !input.value) input.focus();
  }
}
el("composer").addEventListener("submit", e => { e.preventDefault(); ask(input.value); });
input.addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(input.value); }
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !panel.hidden) {
    if (!el("feedback").hidden) showFeedback(false);
    else closeChat();
  }
});
function resizeInput() {
  input.style.height = "auto";
  input.style.height = input.scrollHeight + "px";
  el("send").disabled = pending || !input.value.trim();
}
input.addEventListener("input", resizeInput);
el("expand").addEventListener("click", () => {
  const large = panel.classList.toggle("large");
  el("expand").setAttribute("aria-pressed", String(large));
  el("expand").setAttribute("aria-label", large ? "Réduire la largeur" : "Agrandir le chat");
  positionBob();
});
document.querySelectorAll(".opener,#bubble").forEach(b => b.addEventListener("click", () => openChat(b)));
document.querySelectorAll("[data-q]").forEach(b => b.addEventListener("click", () => { openChat(b); ask(b.dataset.q); }));
el("close").addEventListener("click", closeChat);
el("fresh").addEventListener("click", async () => {
  if (pending) return;
  lock(true);
  try {
    if (session) await post("/api/reset", {});
    session = ""; input.value = ""; statusLine.textContent = ""; welcome(); resizeInput(); input.focus();
  } catch (err) { statusLine.textContent = studentText(err.message); }
  finally { lock(false); }
});
welcome();
connect().catch(() => statusLine.textContent = "Ouvrez la page depuis le serveur local UniAssist.");
