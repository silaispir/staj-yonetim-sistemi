// Staj Yönetim Sistemi — istemci betikleri (çerçevesiz, CSP uyumlu: satır içi betik yok).
// Her parça sayfada ilgili öğe yoksa sessizce atlanır; JS kapalıyken sayfalar çalışmaya devam eder.
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const csrf = $('meta[name="csrf-token"]')?.content || "";
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const svg = (id, cls = "icon") => `<svg class="${cls}"><use href="#${id}"/></svg>`;

  // --- Tema ------------------------------------------------------------------------
  const themeMeta = $('meta[name="theme-color"]');
  const syncThemeMeta = () => themeMeta && (themeMeta.content = document.documentElement.dataset.theme === "light" ? "#fafafa" : "#0a0a0a");
  syncThemeMeta();
  $$("[data-theme-toggle]").forEach((b) => b.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    const apply = () => { document.documentElement.dataset.theme = next; syncThemeMeta(); };
    try { localStorage.setItem("staj-tema", next); } catch (e) { /* gizli mod */ }
    if (document.startViewTransition && !calm) document.startViewTransition(apply); else apply();
  }));

  // --- Menü: aktif öğe + kayan gösterge (Fluid Tabs) ----------------------------------
  const nav = $("#main-nav");
  const ind = $(".nav-ind");
  let active = null;
  // En uzun eşleşen bağlantı aktif sayılır (/komisyon ile /komisyon/basvurular aynı anda yanmasın)
  $$(".nav a").forEach((a) => {
    const href = a.getAttribute("href");
    const hit = href === location.pathname || (href.length > 1 && location.pathname.startsWith(href + "/"));
    if (hit && (!active || href.length > active.getAttribute("href").length)) active = a;
  });
  active?.classList.add("active");
  function moveInd(a, instant) {
    if (!ind) return;
    if (!a) { ind.classList.remove("ready"); return; }
    if (instant) ind.style.transition = "none";
    ind.style.width = a.offsetWidth + "px";
    ind.style.transform = `translateX(${a.offsetLeft - 4}px)`;
    ind.classList.add("ready");
    if (instant) requestAnimationFrame(() => requestAnimationFrame(() => (ind.style.transition = "")));
  }
  if (nav && ind) {
    moveInd(active, true);
    $$("a", nav).forEach((a) => a.addEventListener("mouseenter", () => moveInd(a)));
    nav.addEventListener("mouseleave", () => moveInd(active));
    window.addEventListener("resize", () => moveInd(active, true));
    document.fonts?.ready.then(() => moveInd(active, true));
  }
  $$("[data-toggle-nav]").forEach((b) => b.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    b.setAttribute("aria-expanded", open);
  }));

  // --- Onay isteyen butonlar: data-confirm="Mesaj" -------------------------------------
  document.addEventListener("submit", (e) => {
    const btn = e.submitter;
    const msg = (btn && btn.dataset.confirm) || e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // --- Toplu seçim ---------------------------------------------------------------------
  $$("[data-check-all]").forEach((box) => box.addEventListener("change", () => {
    $$(`input[type=checkbox][name="${box.dataset.checkAll}"]`).forEach((c) => (c.checked = box.checked));
    updateSelected();
  }));
  function updateSelected() {
    $$("[data-selected-count]").forEach((el) => {
      const n = $$(`input[type=checkbox][name="${el.dataset.selectedCount}"]:checked`).length;
      el.textContent = n;
      el.closest("form")?.querySelectorAll("[data-needs-selection]").forEach((b) => (b.disabled = n === 0));
    });
  }
  document.addEventListener("change", (e) => { if (e.target.matches("input[type=checkbox]")) updateSelected(); });
  updateSelected();

  // Ücretli staj seçilince Ek-2 alanını göster
  const paid = $("#paid"), ek2 = $("#ek2-field");
  if (paid && ek2) { const sync = () => (ek2.hidden = !paid.checked); paid.addEventListener("change", sync); sync(); }

  // --- Kademeli animasyon sırası ve görünür olunca oynatma ---------------------------------
  $$(".ticks, [data-stagger], .j-list, .suggest").forEach((box) => Array.from(box.children).forEach((c, i) => c.style.setProperty("--i", i)));
  const io = "IntersectionObserver" in window ? new IntersectionObserver((entries) => entries.forEach((en) => {
    if (!en.isIntersecting) return;
    en.target.classList.add("in");
    if (en.target.dataset.count !== undefined) countUp(en.target);
    io.unobserve(en.target);
  }), { threshold: 0.3 }) : null;
  $$("[data-reveal], [data-count]").forEach((el) => (io ? io.observe(el) : el.classList.add("in")));

  function countUp(el) {
    const to = parseInt(el.dataset.count, 10) || 0;
    if (calm || to === 0) { el.textContent = to; return; }
    const t0 = performance.now(), dur = 900;
    const step = (t) => {
      const p = Math.min(1, (t - t0) / dur);
      el.textContent = Math.round(to * (1 - Math.pow(1 - p, 3)));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  // --- Toast bildirimleri ----------------------------------------------------------------
  function dismiss(t) { if (t.classList.contains("leaving")) return; t.classList.add("leaving"); t.addEventListener("animationend", () => t.remove(), { once: true }); setTimeout(() => t.remove(), 400); }
  $$("[data-toast]").forEach((t) => {
    $("[data-toast-close]", t)?.addEventListener("click", () => dismiss(t));
    $(".t-bar", t)?.addEventListener("animationend", () => dismiss(t));
  });

  // --- Dosya yükleme alanı (sürükle-bırak) ----------------------------------------------------
  const kb = (n) => (n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB");
  $$('input[type="file"]').forEach((inp) => {
    if (inp.closest(".drop")) return;
    const kind = (inp.accept || "").includes("pdf") ? "PDF" : (inp.accept || "").includes("xlsx") ? "Excel (XLSX)" : "Dosya";
    const wrap = document.createElement("div");
    wrap.className = "drop";
    wrap.innerHTML = `<span class="drop-ic">${svg("i-cloud")}</span><span><span class="drop-t"></span><span class="drop-s"></span></span>`;
    const t = $(".drop-t", wrap), s = $(".drop-s", wrap);
    const idle = () => { t.textContent = `${kind} dosyasını sürükleyin ya da seçin`; s.textContent = inp.required ? "Zorunlu" : "İsteğe bağlı"; };
    idle();
    inp.parentNode.insertBefore(wrap, inp);
    wrap.appendChild(inp);
    inp.addEventListener("change", () => {
      const f = inp.files && inp.files[0];
      wrap.classList.toggle("has-file", !!f);
      $(".drop-ic", wrap).innerHTML = svg(f ? "i-ok" : "i-cloud");
      if (f) { t.textContent = f.name; s.textContent = `${kb(f.size)} · değiştirmek için tıklayın`; } else idle();
    });
    ["dragenter", "dragover"].forEach((ev) => inp.addEventListener(ev, () => wrap.classList.add("is-over")));
    ["dragleave", "drop"].forEach((ev) => inp.addEventListener(ev, () => wrap.classList.remove("is-over")));
  });

  // --- Başvuru formu adım göstergesi (Step Indicator) ----------------------------------------
  const fsteps = $("[data-fsteps]");
  if (fsteps) {
    const form = fsteps.closest("form") || $("form.split");
    const sets = $$("fieldset", form);
    const bars = $(".bars", fsteps), labels = $(".labels", fsteps), tip = $(".tip", fsteps);
    sets.forEach((fs, i) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "bar"; b.setAttribute("aria-label", fs.querySelector("legend")?.textContent || `Adım ${i + 1}`);
      b.addEventListener("click", () => { fs.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" }); fs.querySelector("input:not([disabled]),select,textarea")?.focus({ preventScroll: true }); });
      bars.appendChild(b);
      const l = document.createElement("span"); l.textContent = fs.querySelector("legend")?.textContent || ""; labels.appendChild(l);
    });
    let cur = 0;
    const okOf = (fs) => $$("input,select,textarea", fs).filter((x) => !x.disabled && x.type !== "hidden").every((x) => x.checkValidity());
    function paint() {
      const bs = $$(".bar", bars), ls = $$("span", labels);
      sets.forEach((fs, i) => { const ok = okOf(fs); bs[i].classList.toggle("ok", ok); ls[i].classList.toggle("ok", ok); bs[i].classList.toggle("active", i === cur); });
      const b = bs[cur], ok = b.classList.contains("ok");
      tip.innerHTML = `${svg(ok ? "i-ok" : "i-pen")}<span></span>`;
      tip.lastChild.textContent = ls[cur].textContent;
      const x = Math.max(0, Math.min(b.offsetLeft + b.offsetWidth / 2 - tip.offsetWidth / 2, fsteps.clientWidth - tip.offsetWidth));
      tip.style.transform = `translateX(${x}px)`;
    }
    form.addEventListener("input", paint);
    form.addEventListener("change", paint);
    form.addEventListener("focusin", (e) => { const i = sets.indexOf(e.target.closest("fieldset")); if (i >= 0 && i !== cur) { cur = i; paint(); } });
    window.addEventListener("resize", paint);
    // Kaydırırken ekranın ortasındaki bölüm etkin sayılır
    let ticking = false;
    window.addEventListener("scroll", () => {
      if (ticking) return; ticking = true;
      requestAnimationFrame(() => {
        ticking = false;
        const mid = window.innerHeight * 0.45;
        let i = 0;
        sets.forEach((fs, k) => { if (fs.getBoundingClientRect().top < mid) i = k; });
        if (i !== cur) { cur = i; paint(); }
      });
    }, { passive: true });
    document.fonts?.ready.then(paint);
    paint();
  }

  // --- Sekmeler (komisyon başvuru ayrıntısı). JS yoksa sekme çubuğu gizli kalır, bölümler alt alta görünür ---
  $$("[data-tabs]").forEach((bar) => {
    const btns = $$("[data-tab]", bar);
    const panels = btns.map((b) => document.getElementById("bolum-" + b.dataset.tab));
    if (btns.length < 2 || panels.some((p) => !p)) return;
    const names = btns.map((b) => b.dataset.tab);
    const show = (name, byUser) => {
      btns.forEach((b, i) => {
        const on = b.dataset.tab === name;
        b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; panels[i].hidden = !on;
        if (on && bar.scrollWidth > bar.clientWidth) bar.scrollLeft = b.offsetLeft - 8;  // dar ekranda seçili sekme görünsün
      });
      if (byUser) { try { history.replaceState(null, "", "#" + name); } catch (e) { /* dosya:// vb. */ } }
    };
    btns.forEach((b, i) => {
      b.addEventListener("click", () => show(b.dataset.tab, true));
      b.addEventListener("keydown", (e) => {
        const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (!d) return;
        e.preventDefault();
        const next = btns[(i + d + btns.length) % btns.length];
        show(next.dataset.tab, true); next.focus();
      });
    });
    const wanted = location.hash.slice(1);
    bar.hidden = false;
    show(names.includes(wanted) ? wanted : (names.includes(bar.dataset.tabs) ? bar.dataset.tabs : names[0]), false);
  });

  // --- Ana sayfa: canlı ön kontrol gösterimi --------------------------------------------------
  const scan = $("[data-scan]");
  if (scan) {
    const src = $$("[data-scan-src] li", scan).map((li) => ({ t: li.textContent, g: li.dataset.g, s: li.dataset.s }));
    const ticks = $(".scan-meter .ticks", scan), feed = $(".scan-feed", scan), count = $(".scan-count", scan), state = $(".f-state", scan);
    ticks.innerHTML = src.map(() => "<i></i>").join("");
    const tk = $$("i", ticks);
    const markOf = { gecti: "✓", kaldi: "✕", belirsiz: "?" };
    let timer = null, running = false;
    function row(c) {
      const li = document.createElement("li");
      li.innerHTML = `<span class="mark mark-${c.s}">${markOf[c.s]}</span><span></span><span class="g"></span>`;
      li.children[1].textContent = c.t; li.children[2].textContent = c.g;
      feed.prepend(li);
      while (feed.children.length > 5) feed.lastChild.remove();
    }
    function finish() {
      scan.classList.add("done");
      state.className = "f-state badge badge-green"; state.textContent = "Tamamlandı";
      count.textContent = `${src.length}/${src.length}`;
    }
    function reset() {
      scan.classList.remove("done"); feed.innerHTML = ""; tk.forEach((t) => (t.className = ""));
      state.className = "f-state badge badge-amber"; state.textContent = "Kontrol ediliyor"; count.textContent = `0/${src.length}`;
    }
    function run() {
      if (running) return; running = true; reset();
      let i = 0;
      const tick = () => {
        if (!running) return;
        if (i >= src.length) { finish(); timer = setTimeout(() => { running = false; run(); }, 5200); return; }
        const c = src[i];
        tk[i].className = c.s + " hit";
        const prev = tk[i]; setTimeout(() => prev.classList.remove("hit"), 260);
        row(c); count.textContent = `${i + 1}/${src.length}`;
        i += 1; timer = setTimeout(tick, i < 4 ? 260 : 150);
      };
      timer = setTimeout(tick, 500);
    }
    if (calm) { src.forEach((c, i) => (tk[i].className = c.s)); src.slice(-5).forEach(row); finish(); }
    else if (io) new IntersectionObserver((en) => { if (en[0].isIntersecting) run(); else { running = false; clearTimeout(timer); } }).observe(scan);
    else run();
  }

  // --- Sohbet asistanı ---------------------------------------------------------------------
  const panel = $("#chat-panel");
  if (panel) {
    const fab = $(".chat-fab");
    const body = $("#chat-body"), form = $("#chat-form"), input = $("#chat-input");
    const send = $(".send", form), counter = $("#chat-count"), welcome = $("#chat-welcome");
    const loggedIn = panel.dataset.user === "1";
    const botTpl = $("#bot-tpl");
    const face = () => botTpl.content.firstElementChild.cloneNode(true);  // asistanın yüzü: her yanıtın yanında
    // Geçmiş yalnızca bu sekmede ve yalnızca aynı kullanıcı için tutulur; çıkışta silinir (KVKK, ortak bilgisayar)
    const PREFIX = "staj-sohbet-v1:";
    const KEY = PREFIX + (panel.dataset.owner || "misafir");
    try { Object.keys(sessionStorage).filter((k) => k.startsWith("staj-sohbet") && k !== KEY).forEach((k) => sessionStorage.removeItem(k)); } catch (e) { /* erişim yok */ }
    $$('a[href="/cikis"]').forEach((a) => a.addEventListener("click", () => { try { sessionStorage.removeItem(KEY); } catch (e) { /* erişim yok */ } }));
    const STATUS = {
      yz_yanitladi: "Yönerge ve SSS'ye göre yanıtlandı",
      dogrulandi: "Komisyon doğruladı",
      yanitlandi: "Komisyon yanıtladı",
      yanit_bekliyor: "Komisyona iletildi",
      konu_disi: "Konu dışı",
      hata: "Gönderilemedi",
    };
    const CLS = { yanit_bekliyor: "pending", konu_disi: "offtopic", hata: "offtopic" };
    let history = [];
    try { history = JSON.parse(sessionStorage.getItem(KEY) || "[]"); } catch (e) { history = []; }
    const save = () => { try { sessionStorage.setItem(KEY, JSON.stringify(history.slice(-40))); } catch (e) { /* kota */ } };

    function setOpen(open) {
      panel.classList.toggle("open", open);
      fab.classList.toggle("open", open);
      panel.inert = !open;
      fab.setAttribute("aria-expanded", open);
      fab.setAttribute("aria-label", open ? "Staj asistanını kapat" : "Staj asistanını aç");
      // Sohbet varsa son mesaja, yoksa karşılama ekranının başına (asistanın yüzü görünsün)
      if (open) { setTimeout(() => input.focus(), 120); body.scrollTop = welcome.hidden ? body.scrollHeight : 0; } else if (panel.contains(document.activeElement)) fab.focus();
    }
    $$("[data-chat-toggle]").forEach((b) => b.addEventListener("click", () => setOpen(!panel.classList.contains("open"))));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && panel.classList.contains("open")) setOpen(false); });
    $("[data-chat-wide]")?.addEventListener("click", () => panel.classList.toggle("wide"));
    $("[data-chat-reset]")?.addEventListener("click", () => {
      history = []; save();
      $$(".msg", body).forEach((m) => m.remove());
      welcome.hidden = false; welcome.style.animation = "none"; void welcome.offsetWidth; welcome.style.animation = "";
      input.focus();
    });

    // Yanıttaki "Madde 11" ve tarihleri vurgula — yalnızca metin düğümleriyle (XSS'e karşı innerHTML yok)
    const AYLAR = "Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık";
    const RX = new RegExp(`(Madde\\s+\\d+(?:\\s*\\(\\d+\\))?)|(\\d{1,2}\\s+(?:${AYLAR})\\s+\\d{4}(?:\\s+(?:Pazartesi|Salı|Çarşamba|Perşembe|Cuma|Cumartesi|Pazar))?)`, "g");
    function fill(el, text) {
      let last = 0, m;
      RX.lastIndex = 0;
      while ((m = RX.exec(text))) {
        if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
        const span = document.createElement(m[1] ? "span" : "strong");
        if (m[1]) span.className = "ref";
        span.textContent = m[0];
        el.appendChild(span);
        last = m.index + m[0].length;
      }
      if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
    }

    function addMsg(role, text, status) {
      welcome.hidden = true;
      const wrap = document.createElement("div");
      wrap.className = `msg ${role === "me" ? "me" : "bot"} ${CLS[status] || ""}`;
      const b = document.createElement("div");
      b.className = "bubble";
      if (role === "me") b.textContent = text; else { fill(b, text); wrap.appendChild(face()); }
      wrap.appendChild(b);
      if (role !== "me") {
        const meta = document.createElement("div");
        meta.className = "meta";
        const st = document.createElement("span");
        st.className = "st"; st.textContent = STATUS[status] || "";
        meta.appendChild(st);
        if (status === "yanit_bekliyor" && loggedIn) {
          const a = document.createElement("a"); a.href = "/sorularim"; a.textContent = "Sorularım";
          meta.append(" · ", a);
        }
        if (status !== "hata") {
          const c = document.createElement("button");
          c.type = "button"; c.className = "copy"; c.title = "Yanıtı kopyala"; c.setAttribute("aria-label", "Yanıtı kopyala");
          c.innerHTML = svg("i-copy", "icon i-cp") + svg("i-ok", "icon i-ok");
          c.addEventListener("click", async () => {
            try { await navigator.clipboard.writeText(text); c.classList.add("copied"); setTimeout(() => c.classList.remove("copied"), 1600); } catch (e) { /* izin yok */ }
          });
          meta.appendChild(c);
        }
        wrap.appendChild(meta);
      }
      body.appendChild(wrap);
      body.scrollTop = body.scrollHeight;
      return wrap;
    }
    history.forEach((h) => addMsg(h.role, h.text, h.status));

    function typing() {
      const t = document.createElement("div");
      t.className = "msg bot typing"; t.setAttribute("aria-label", "Yanıt hazırlanıyor");
      t.innerHTML = '<div class="bubble"><i></i><i></i><i></i></div>';
      t.prepend(face());
      body.appendChild(t); body.scrollTop = body.scrollHeight;
      return t;
    }

    async function ask(q) {
      addMsg("me", q); history.push({ role: "me", text: q }); save();
      const t = typing();
      panel.classList.add("busy"); send.disabled = true;
      let text, status;
      try {
        const r = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, Accept: "application/json" },
          body: JSON.stringify({ question: q }),
        });
        const data = await r.json().catch(() => ({}));
        if (r.ok) { text = data.answer || "Yanıt alınamadı."; status = data.status; }
        else { text = (typeof data.detail === "string" && data.detail) || "Bir hata oluştu, lütfen tekrar deneyin."; status = "hata"; }
      } catch (err) {
        text = "Bağlantı kurulamadı. İnternet bağlantınızı kontrol edip tekrar deneyin."; status = "hata";
      }
      t.remove(); panel.classList.remove("busy");
      addMsg("bot", text, status);
      if (status !== "hata") { history.push({ role: "bot", text, status }); save(); }
      refresh();
    }

    function refresh() {
      const n = input.value.length;
      counter.textContent = `${n}/2000`;
      form.classList.toggle("has-text", n > 0);
      send.disabled = input.value.trim().length < 2 || panel.classList.contains("busy");
      input.style.height = "auto";
      input.style.height = Math.min(input.scrollHeight, 132) + "px";
      input.style.overflowY = input.scrollHeight > 132 ? "auto" : "hidden";
    }
    refresh();
    input.addEventListener("input", refresh);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const q = input.value.trim();
      if (q.length < 2 || panel.classList.contains("busy")) return;
      input.value = ""; refresh();
      ask(q);
    });
    $$("#chat-suggest button").forEach((b) => b.addEventListener("click", () => ask(b.dataset.q || b.textContent.trim())));
  }

  // --- PWA ------------------------------------------------------------------
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }
})();
