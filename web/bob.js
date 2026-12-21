"use strict";
const positionKey = "uniassist.bob.position";
let anchor;
try {
  const saved = JSON.parse(localStorage.getItem(positionKey));
  if (Array.isArray(saved) && saved.length === 2 && saved.every(Number.isFinite)) anchor = saved;
} catch {}
function clamp(n, low, high) { return Math.max(low, Math.min(n, high)); }
function positionBob() {
  const margin = 8, size = 62;
  const dx = Math.max(0, innerWidth - size - 2*margin);
  const dy = Math.max(0, innerHeight - size - 2*margin);
  const x = anchor ? margin + clamp(anchor[0],0,1)*dx : Math.max(margin,dx - 6);
  const y = anchor ? margin + clamp(anchor[1],0,1)*dy : Math.max(margin,dy - 6);
  bubble.style.left = x + "px"; bubble.style.top = y + "px";
  if (!panel.hidden) {
    panel.style.left = clamp(x + size/2 - panel.offsetWidth/2, margin, innerWidth-panel.offsetWidth-margin) + "px";
    panel.style.top = clamp(y + size/2 - panel.offsetHeight/2, margin, innerHeight-panel.offsetHeight-margin) + "px";
  }
}
function moveBob(x,y) {
  anchor = [clamp((x-8)/Math.max(1,innerWidth-78),0,1),clamp((y-8)/Math.max(1,innerHeight-78),0,1)];
  positionBob();
}
function savePosition() { try { localStorage.setItem(positionKey, JSON.stringify(anchor)); } catch {} }
let drag = null, preventOpen = false;
bubble.addEventListener("pointerdown", e => {
  if (!e.isPrimary || e.button !== 0) return;
  preventOpen = false;
  const box = bubble.getBoundingClientRect();
  drag = {id:e.pointerId,x:e.clientX,y:e.clientY,left:box.left,top:box.top,moved:false};
  bubble.setPointerCapture(e.pointerId);
});
bubble.addEventListener("pointermove", e => {
  if (!drag || e.pointerId !== drag.id) return;
  const dx = e.clientX-drag.x, dy = e.clientY-drag.y;
  if (!drag.moved && Math.hypot(dx,dy)<5) return;
  drag.moved = true;
  moveBob(drag.left+dx,drag.top+dy);
});
function endDrag(e) {
  if (!drag || e.pointerId !== drag.id) return;
  preventOpen = drag.moved;
  if (drag.moved) savePosition();
  drag = null;
}
bubble.addEventListener("pointerup",endDrag);
bubble.addEventListener("pointercancel",endDrag);
bubble.addEventListener("click", e => {
  if (e.detail && preventOpen) { e.stopImmediatePropagation(); preventOpen=false; }
},true);
bubble.addEventListener("keydown", e => {
  const directions = {ArrowLeft:[-24,0],ArrowRight:[24,0],ArrowUp:[0,-24],ArrowDown:[0,24]};
  if (!directions[e.key]) return;
  e.preventDefault();
  const box = bubble.getBoundingClientRect(), [dx,dy] = directions[e.key];
  moveBob(box.left+dx,box.top+dy); savePosition();
});
new MutationObserver(positionBob).observe(panel,{attributes:true,attributeFilter:["hidden"]});
window.addEventListener("resize",positionBob); positionBob();

const form = el("feedback"), review = el("review"), note = el("note");
function showFeedback(visible) {
  form.hidden = !visible;
  for (const id of ["composer","status","feed","chattools","fresh"]) el(id).hidden = visible;
  if (visible) el("kind").focus(); else review.focus();
}
review.addEventListener("click", () => { el("fstatus").textContent=""; showFeedback(true); });
el("back").addEventListener("click", () => showFeedback(false));
form.addEventListener("submit", async e => {
  e.preventDefault();
  if (!note.value.trim() || el("submit-feedback").disabled) return;
  const controls = [el("submit-feedback"),el("kind"),note,el("back")];
  controls.forEach(c => c.disabled=true);
  el("fstatus").textContent="Enregistrement…";
  try {
    await post("/api/feedback",{type:el("kind").value,texte:note.value.trim()});
    note.value=""; el("fstatus").textContent="Merci, ton retour a été enregistré.";
  } catch (error) {
    el("fstatus").textContent=error instanceof TypeError ? "Enregistrement impossible. Ton message reste ici." : error.message;
  } finally { controls.forEach(c => c.disabled=false); }
});
