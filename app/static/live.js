// Live updates for the Meals and Shopping pages.
//
// Forms marked class="live" are sent in the background and the page is swapped in place, so
// tapping − / +, ticking items off or adding things doesn't reload the page or lose your
// scroll position. Links marked data-live do the same for navigation, and data-modal links
// open their page in a sheet (a popup on PC, a panel from the bottom on phones).
// Without JavaScript every one of these still works as a normal form or link.
(function () {
  if (!window.fetch || !window.DOMParser) return;
  const parser = new DOMParser();
  const sheet = document.getElementById("sheet");
  let queue = Promise.resolve();
  let pending = 0;

  const parse = html => parser.parseFromString(html, "text/html");

  function swap(doc, url, { keepScroll = true, push = false } = {}) {
    const y = window.scrollY;
    for (const sel of ["main", ".appnav", ".botnav", "#toasts"]) {
      const cur = document.querySelector(sel), next = doc.querySelector(sel);
      if (cur && next) cur.replaceWith(next);
    }
    document.title = doc.title;
    if (url) {
      const u = new URL(url, location.href);
      const target = u.pathname + u.search + u.hash;
      if (push) history.pushState({ live: true }, "", target);
      else history.replaceState({ live: true }, "", target);
    }
    if (keepScroll) window.scrollTo(0, y);
    else if (url && new URL(url, location.href).hash) document.getElementById(new URL(url, location.href).hash.slice(1))?.scrollIntoView();
    else window.scrollTo(0, 0);
    startToasts();
  }

  async function get(url) {
    const res = await fetch(url, { credentials: "same-origin" });
    return { res, doc: parse(await res.text()) };
  }

  async function send(form, body, opt) {
    const res = await fetch(form.action, { method: "POST", body, credentials: "same-origin" });
    if (res.status >= 500) throw new Error("server error");
    const doc = parse(await res.text());
    if (--pending > 0) return;              // more taps on the way; show the final result only
    const samePage = new URL(res.url).pathname === location.pathname;
    if (opt.inSheet) {
      sheet.close();
      // The recipe page has its own scripts (cooking mode); keep it and just show the toast.
      if (samePage && location.pathname.startsWith("/recipe/")) {
        for (const sel of [".appnav", ".botnav", "#toasts"]) {
          const cur = document.querySelector(sel), next = doc.querySelector(sel);
          if (cur && next) cur.replaceWith(next);
        }
        startToasts();
        return;
      }
    }
    swap(doc, res.url, { keepScroll: samePage, push: !samePage });
    if (opt.refocus) document.querySelector(`[data-refocus="${opt.refocus}"] input[name=name]`)?.focus();
  }

  document.addEventListener("submit", e => {
    const form = e.target;
    if (form.dataset.confirm && !confirm(form.dataset.confirm)) { e.preventDefault(); return; }
    if (!form.classList.contains("live")) return;
    e.preventDefault();
    const body = new FormData(form);
    if (e.submitter && e.submitter.name) body.set(e.submitter.name, e.submitter.value);
    const opt = { inSheet: sheet && sheet.contains(form), refocus: form.dataset.refocus };

    // Change the number straight away; the server's answer follows a moment later.
    const dir = +form.dataset.step || 0;
    if (dir) {
      const box = form.closest(".step"), n = box && box.querySelector(".n");
      if (n) n.textContent = Math.max(+(box.dataset.min || 0), (+n.textContent || 0) + dir);
    }
    if (form.querySelector(".chk")) form.querySelector(".chk").classList.toggle("on");
    if (form.querySelector(".cart:not(.on)")) form.querySelector(".cart").classList.add("on");

    pending++;
    queue = queue.then(() => send(form, body, opt)).catch(() => location.reload());
  });

  document.addEventListener("click", e => {
    const a = e.target.closest("a[data-live], a[data-modal], [data-close]");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button > 0) return;
    if (a.hasAttribute("data-close")) {
      if (sheet && sheet.open && sheet.contains(a)) { e.preventDefault(); sheet.close(); }
      return;
    }
    e.preventDefault();
    if (a.hasAttribute("data-modal")) openSheet(a.href);
    else get(a.href).then(({ res, doc }) => swap(doc, res.url, { keepScroll: true, push: true }))
                    .catch(() => { location.href = a.href; });
  });

  async function openSheet(href) {
    try {
      const { doc } = await get(href);
      const body = doc.querySelector(".sheet-page");
      if (!body) { location.href = href; return; }
      sheet.innerHTML = '<div class="sheet-grab" aria-hidden="true"></div>';
      sheet.append(...body.childNodes);
      sheet.showModal();
    } catch (err) {
      location.href = href;
    }
  }
  if (sheet) {
    // Tap the dimmed background to close.
    sheet.addEventListener("click", e => { if (e.target === sheet) sheet.close(); });
    sheet.addEventListener("close", () => { sheet.innerHTML = ""; });
  }

  window.addEventListener("popstate", e => { if (e.state && e.state.live) location.reload(); });

  function startToasts() {
    document.querySelectorAll("#toasts .toast:not([data-timer])").forEach(t => {
      t.dataset.timer = "1";
      setTimeout(() => { t.classList.add("bye"); setTimeout(() => t.remove(), 400); }, 6000);
    });
  }
  startToasts();
})();
