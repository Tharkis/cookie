// Autosave for the add/edit recipe form.
// Every change is copied to this device right away and sent to the server a moment later,
// so a half-written recipe survives a closed tab, a dead battery or a phone call.
(function () {
  const form = document.querySelector("form[data-autosave]");
  if (!form) return;

  const key = form.dataset.draftKey;
  const saveUrl = form.dataset.draftUrl;
  const discardUrl = form.dataset.discardUrl;
  const localKey = "recipe-draft:" + key;
  const statusEl = document.getElementById("autosave-status");
  const banner = document.getElementById("draft-banner");
  const SKIP = new Set(["draft_key", "remove_photo", "photo"]);

  function collect() {
    const fields = { categories: [] };
    for (const el of form.elements) {
      if (!el.name || SKIP.has(el.name) || el.type === "file") continue;
      if (el.type === "checkbox") {
        if (el.name === "categories" && el.checked) fields.categories.push(el.value);
      } else if (el.type === "radio") {
        if (el.checked) fields[el.name] = el.value;
      } else {
        fields[el.name] = el.value;
      }
    }
    return fields;
  }

  function apply(fields) {
    const cats = fields.categories || [];
    const known = new Set();
    for (const el of form.elements) {
      if (!el.name || SKIP.has(el.name) || el.type === "file") continue;
      if (el.type === "checkbox" && el.name === "categories") {
        el.checked = cats.includes(el.value);
        known.add(el.value);
      } else if (el.type === "radio") {
        el.checked = String(fields[el.name]) === el.value;
      } else if (el.name in fields) {
        el.value = fields[el.name];
      }
    }
    // A category picked in the draft that has since been removed: keep it by adding it back as text.
    const missing = cats.filter(c => !known.has(c));
    if (missing.length && form.elements.new_categories) {
      const extra = form.elements.new_categories;
      extra.value = [extra.value, ...missing].filter(Boolean).join(", ");
    }
  }

  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  function readLocal() {
    try { return JSON.parse(localStorage.getItem(localKey)); } catch (e) { return null; }
  }
  function writeLocal(entry) {
    try { localStorage.setItem(localKey, JSON.stringify(entry)); } catch (e) { /* storage off */ }
  }
  function clearLocal() {
    try { localStorage.removeItem(localKey); } catch (e) { /* storage off */ }
  }

  function ago(ms) {
    const s = Math.round((Date.now() - ms) / 1000);
    if (s < 60) return "just now";
    const m = Math.round(s / 60);
    if (m < 60) return m + (m === 1 ? " minute ago" : " minutes ago");
    const d = new Date(ms);
    const today = new Date().toDateString() === d.toDateString();
    return (today ? "today at " : d.toLocaleDateString() + " at ") +
      d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }

  function setStatus(text, warn) {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.classList.toggle("warn", !!warn);
  }

  // ---- what to offer when the page opens
  const initial = collect();
  let serverDraft = null;
  try { serverDraft = JSON.parse(document.getElementById("server-draft").textContent); } catch (e) {}
  if (serverDraft && !serverDraft.fields) serverDraft = null;

  let local = readLocal();
  if (local && local.submittedAt && local.submittedAt >= (local.savedAt || 0) && !serverDraft) {
    clearLocal(); // that version was saved as the real recipe
    local = null;
  }

  let candidate = null;
  for (const d of [serverDraft, local]) {
    if (d && d.fields && (!candidate || (d.savedAt || 0) > (candidate.savedAt || 0))) candidate = d;
  }
  if (candidate && same(candidate.fields, initial)) candidate = null;

  let lastSent = initial;     // what the server already has (or the untouched form)
  let pending = false;        // changes not yet confirmed by the server

  function discard() {
    clearLocal();
    fetch(discardUrl, { method: "POST", headers: { "X-Requested-With": "fetch" }, keepalive: true }).catch(() => {});
  }

  if (candidate) {
    if (form.dataset.resume) {
      apply(candidate.fields);
      lastSent = collect();
      setStatus("Picked up where you left off (saved " + ago(candidate.savedAt || Date.now()) + ")");
    } else if (banner) {
      document.getElementById("draft-banner-text").textContent =
        "You have unsaved changes from " + ago(candidate.savedAt || Date.now()) + ".";
      banner.hidden = false;
      document.getElementById("draft-restore").onclick = () => {
        apply(candidate.fields);
        lastSent = collect();
        banner.hidden = true;
        setStatus("Changes restored");
      };
      document.getElementById("draft-discard").onclick = () => {
        banner.hidden = true;
        discard();
        setStatus("");
      };
    }
  }

  // ---- saving
  let timer = null;

  function payload() {
    return { fields: collect(), savedAt: Date.now() };
  }

  async function sendToServer() {
    timer = null;
    const p = payload();
    if (same(p.fields, lastSent)) { pending = false; return; }
    setStatus("Saving…");
    try {
      const res = await fetch(saveUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(p),
        keepalive: true,
      });
      if (!res.ok) throw new Error(res.status);
      lastSent = p.fields;
      if (same(collect(), lastSent)) pending = false;
      setStatus("Draft saved " + new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));
    } catch (e) {
      setStatus("Can't reach the server. Your changes are kept on this device.", true);
      timer = setTimeout(sendToServer, 10000);
    }
  }

  function onChange() {
    if (banner && !banner.hidden) banner.hidden = true; // she started typing; keep what's on screen
    const p = payload();
    if (same(p.fields, lastSent)) return;
    pending = true;
    writeLocal(p);
    clearTimeout(timer);
    timer = setTimeout(sendToServer, 1500);
  }

  form.addEventListener("input", onChange);
  form.addEventListener("change", onChange);

  // Phones often kill a page without warning once it's in the background, so flush right away.
  function flushNow() {
    if (!pending) return;
    const p = payload();
    if (same(p.fields, lastSent)) return;
    writeLocal(p);
    try {
      navigator.sendBeacon(saveUrl, new Blob([JSON.stringify(p)], { type: "application/json" }));
    } catch (e) { /* the local copy still has it */ }
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") flushNow();
  });
  window.addEventListener("pagehide", flushNow);

  let submitting = false;
  form.addEventListener("submit", () => {
    submitting = true;
    const p = payload();
    writeLocal({ ...p, submittedAt: p.savedAt });
  });

  // Cancel means she doesn't want these changes, so throw the draft away too.
  const cancel = form.querySelector("[data-cancel]");
  if (cancel) {
    cancel.addEventListener("click", (e) => {
      const changed = !same(collect(), initial);
      if (changed && !confirm("Throw away the changes you made?")) {
        e.preventDefault();
        return;
      }
      pending = false;
      clearTimeout(timer);
      discard();
    });
  }
})();
