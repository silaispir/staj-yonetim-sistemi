// Staj Yönetim Sistemi — istemci betikleri (çerçevesiz, CSP uyumlu: satır içi betik yok)
(function () {
  "use strict";
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";

  // Mobil menü
  document.querySelectorAll("[data-toggle-nav]").forEach((b) =>
    b.addEventListener("click", () => document.getElementById("main-nav").classList.toggle("open")));

  // Aktif menü öğesi
  document.querySelectorAll(".nav a").forEach((a) => {
    const href = a.getAttribute("href");
    if (href === location.pathname || (href !== "/" && href.length > 1 && location.pathname.startsWith(href + "/"))) a.classList.add("active");
  });

  // Onay isteyen butonlar: data-confirm="Mesaj"
  document.addEventListener("submit", (e) => {
    const btn = e.submitter;
    const msg = (btn && btn.dataset.confirm) || e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // Tümünü seç kutusu: data-check-all="name"
  document.querySelectorAll("[data-check-all]").forEach((box) => {
    box.addEventListener("change", () => {
      document.querySelectorAll(`input[type=checkbox][name="${box.dataset.checkAll}"]`).forEach((c) => (c.checked = box.checked));
      updateSelected();
    });
  });
  function updateSelected() {
    document.querySelectorAll("[data-selected-count]").forEach((el) => {
      const n = document.querySelectorAll(`input[type=checkbox][name="${el.dataset.selectedCount}"]:checked`).length;
      el.textContent = n;
      el.closest("form")?.querySelectorAll("[data-needs-selection]").forEach((b) => (b.disabled = n === 0));
    });
  }
  document.addEventListener("change", (e) => { if (e.target.matches("input[type=checkbox]")) updateSelected(); });
  updateSelected();

  // Ücretli staj seçilince Ek-2 alanını göster
  const paid = document.getElementById("paid");
  const ek2 = document.getElementById("ek2-field");
  if (paid && ek2) {
    const sync = () => (ek2.hidden = !paid.checked);
    paid.addEventListener("change", sync);
    sync();
  }

  // --- Chat ---------------------------------------------------------------
  const panel = document.getElementById("chat-panel");
  const body = document.getElementById("chat-body");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  document.querySelectorAll("[data-chat-toggle]").forEach((b) =>
    b.addEventListener("click", () => { panel.classList.toggle("open"); if (panel.classList.contains("open")) input.focus(); }));

  function add(text, cls) {
    const div = document.createElement("div");
    div.className = "msg " + cls;
    div.textContent = text; // XSS'e karşı textContent
    body.appendChild(div);
    body.scrollTop = body.scrollHeight;
    return div;
  }

  async function ask(q) {
    add(q, "me");
    const typing = add("Yazıyor…", "bot typing");
    try {
      const r = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, Accept: "application/json" },
        body: JSON.stringify({ question: q }),
      });
      const data = await r.json();
      typing.remove();
      if (!r.ok) { add(data.detail || "Bir hata oluştu.", "bot offtopic"); return; }
      const cls = data.status === "yanit_bekliyor" ? "bot pending" : data.status === "konu_disi" ? "bot offtopic" : "bot";
      add(data.answer, cls);
    } catch (err) {
      typing.remove();
      add("Bağlantı hatası, lütfen tekrar deneyin.", "bot offtopic");
    }
  }

  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (q.length < 2) return;
    input.value = "";
    ask(q);
  });
  document.querySelectorAll("#chat-suggest button").forEach((b) => b.addEventListener("click", () => ask(b.textContent)));

  // --- PWA ------------------------------------------------------------------
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }
})();
