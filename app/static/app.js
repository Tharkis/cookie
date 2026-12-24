// Cooking mode: keep the screen awake and let the cook tap off ingredients/steps.
(function () {
  const toggle = document.getElementById("cook-mode");
  if (!toggle) return;
  let lock = null;

  async function requestLock() {
    try {
      if ("wakeLock" in navigator) lock = await navigator.wakeLock.request("screen");
    } catch (e) { /* not supported or denied; cooking mode still works */ }
  }

  toggle.addEventListener("change", async () => {
    document.body.classList.toggle("cooking", toggle.checked);
    if (toggle.checked) {
      await requestLock();
    } else {
      if (lock) { lock.release(); lock = null; }
      document.querySelectorAll(".tickable li.done").forEach(li => li.classList.remove("done"));
    }
  });

  // The browser drops the wake lock when the tab is hidden; take it back on return.
  document.addEventListener("visibilitychange", () => {
    if (toggle.checked && document.visibilityState === "visible") requestLock();
  });

  document.querySelectorAll(".tickable li:not(.subhead)").forEach(li => {
    li.addEventListener("click", (e) => {
      if (e.target.closest("a, button, form")) return;   // the add-to-list button
      if (document.body.classList.contains("cooking")) li.classList.toggle("done");
    });
  });
})();

// Print the ingredients even when the list is collapsed on screen.
window.addEventListener("beforeprint", () => {
  document.querySelectorAll("details.ing-section").forEach(d => {
    d.dataset.wasOpen = d.open; d.open = true;
  });
});
window.addEventListener("afterprint", () => {
  document.querySelectorAll("details.ing-section").forEach(d => {
    d.open = d.dataset.wasOpen === "true";
  });
});

// Show draft times ("saved 5 minutes ago") in the viewer's own time zone.
document.querySelectorAll("time[data-utc]").forEach(t => {
  const d = new Date(t.dataset.utc.replace(" ", "T") + "Z");
  if (isNaN(d)) return;
  const mins = Math.round((Date.now() - d) / 60000);
  if (mins < 1) t.textContent = "just now";
  else if (mins < 60) t.textContent = mins + (mins === 1 ? " minute ago" : " minutes ago");
  else t.textContent = d.toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
});
