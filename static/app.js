/* ScriptCut editor client */
let selected = new Set();
document.addEventListener('click', e => {
  const w = e.target.closest('.word');
  if (!w) return;
  const i = +w.dataset.i;
  if (e.shiftKey) { selected.add(i); }
  else { selected = new Set([i]); }
  document.querySelectorAll('.word').forEach(el =>
    el.classList.toggle('selected', selected.has(+el.dataset.i)));
  const s = document.getElementById('timeStart'), en = document.getElementById('timeEnd');
  if (s) { s.value = w.dataset.start; en.value = w.dataset.end; }
});
document.addEventListener('dblclick', e => {
  const w = e.target.closest('.word');
  if (!w) return;
  const t = prompt('Correct this word:', w.textContent.trim());
  if (t) apiEdit('correct', {index: +w.dataset.i, text: t});
});
async function apiEdit(action, extra = {}) {
  const r = await fetch(`/project/${PID}/edit`, {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({action, ...extra})});
  const j = await r.json();
  if (j.ok) location.reload(); else alert(j.error || 'Edit failed');
}
function selAction(a) { apiEdit(a, {indices: [...selected]}); }
function doUndo() { apiEdit('undo'); }
function doRedo() { apiEdit('redo'); }
function correctSelected() {
  const t = document.getElementById('correctText').value.trim();
  if (!t || !selected.size) return alert('Select a word and type the correction.');
  apiEdit('correct', {index: [...selected][0], text: t});
}
function findReplace() {
  apiEdit('find_replace', {find: document.getElementById('findText').value,
    replace: document.getElementById('replaceText').value});
}
function setTiming() {
  apiEdit('timing', {index: [...selected][0],
    start: +document.getElementById('timeStart').value,
    end: +document.getElementById('timeEnd').value});
}
async function previewTool(tool) {
  const r = await fetch(`/project/${PID}/cleanup`, {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({tool, preview: true})});
  document.getElementById('preview').textContent = JSON.stringify(await r.json(), null, 2);
}
async function applyTool(tool) {
  const r = await fetch(`/project/${PID}/cleanup`, {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({tool, preview: false})});
  const j = await r.json();
  document.getElementById('preview').textContent = JSON.stringify(j, null, 2);
  if (j.ok) setTimeout(() => location.reload(), 600);
}
async function doExport() { await exportReq('mp4'); }
async function doExportAudio() { await exportReq('mp3'); }
async function exportReq(fmt) {
  const log = document.getElementById('exportLog');
  log.textContent = 'Rendering with ffmpeg… (this is real, please wait)';
  const r = await fetch(`/project/${PID}/export`, {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({format: fmt,
      studio_sound: document.getElementById('studioSound').checked,
      burn_captions: document.getElementById('burnCaptions').checked,
      smooth_cuts: document.getElementById('smoothCuts').checked,
      preset: document.getElementById('preset').value})});
  const j = await r.json();
  log.textContent = JSON.stringify(j, null, 2);
  if (j.ok) { const a = document.createElement('a'); a.href = j.file; a.textContent = 'Download export'; log.appendChild(document.createElement('br')); log.appendChild(a); }
}
async function regenerate() {
  const r = await fetch(`/project/${PID}/regenerate`, {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text: document.getElementById('regenText').value,
      index: [...selected][0] || 0})});
  document.getElementById('regenLog').textContent = JSON.stringify(await r.json(), null, 2);
}
async function askUnderlord() { await runUnderlord(document.getElementById('underlordText').value); }
async function runSkill(s) { await runUnderlord(s); }
async function runUnderlord(instruction) {
  const r = await fetch(`/project/${PID}/underlord`, {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({instruction, mode: document.getElementById('underlordMode').value})});
  document.getElementById('underlordOut').textContent = JSON.stringify(await r.json(), null, 2);
  setTimeout(() => location.reload(), 800);
}
async function genCaptions() {
  const r = await fetch(`/project/${PID}/captions`, {method: 'POST'});
  alert(JSON.stringify(await r.json())); location.reload();
}
async function autoChapters() {
  const r = await fetch(`/project/${PID}/chapters`, {method: 'POST',
    headers: {'Content-Type': 'application/json'}, body: '{}'});
  alert(JSON.stringify(await r.json())); location.reload();
}
async function addComment() {
  const r = await fetch(`/project/${PID}/comments`, {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({author: document.getElementById('cAuthor').value,
      at: +document.getElementById('cTime').value || 0,
      text: document.getElementById('cText').value})});
  if ((await r.json()).ok) location.reload();
}
async function publishText() {
  const r = await fetch(`/project/${PID}/publish-text`);
  document.getElementById('publishOut').textContent = JSON.stringify(await r.json(), null, 2);
}
let scenes = [];
async function addScene() {
  scenes.push({layout: document.getElementById('sceneLayout').value,
    start: +document.getElementById('sceneStart').value || 0});
  const r = await fetch(`/project/${PID}/scenes`, {method: 'POST',
    headers: {'Content-Type': 'application/json'}, body: JSON.stringify({scenes})});
  if ((await r.json()).ok) location.reload();
}
const uf = document.getElementById('uploadForm');
if (uf) uf.onsubmit = async e => {
  e.preventDefault();
  const r = await fetch(`/project/${PID}/upload`, {method: 'POST', body: new FormData(uf)});
  const j = await r.json(); alert(JSON.stringify(j)); if (j.ok) location.reload();
};
const tf = document.getElementById('transcribeForm');
if (tf) tf.onsubmit = async e => {
  e.preventDefault();
  const r = await fetch(`/project/${PID}/transcribe`, {method: 'POST', body: new FormData(tf)});
  const j = await r.json(); alert(JSON.stringify(j)); if (j.ok) location.reload();
};
document.addEventListener('keydown', e => {
  if (e.key.toLowerCase() === 'z' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.shiftKey ? doRedo() : doUndo(); }
  if (e.key === 'Delete' && selected.size) selAction('delete');
});
// Karaoke-style word highlight synced to playback (animate-text, editor-side)
const media = document.getElementById('media');
if (media) media.addEventListener('timeupdate', () => {
  const t = media.currentTime;
  document.querySelectorAll('.word').forEach(el => {
    el.classList.toggle('playing', t >= +el.dataset.start && t < +el.dataset.end);
  });
});
