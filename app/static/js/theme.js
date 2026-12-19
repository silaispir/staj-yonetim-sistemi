// Tema ilk boyamadan önce uygulanır (yanıp sönmeyi önler). Satır içi betik yok: CSP script-src 'self'.
(function () {
  var t = null;
  try { t = localStorage.getItem("staj-tema"); } catch (e) { /* gizli mod */ }
  if (t !== "light" && t !== "dark") t = "dark";
  var root = document.documentElement;
  root.setAttribute("data-theme", t);
  root.classList.add("js");
})();
