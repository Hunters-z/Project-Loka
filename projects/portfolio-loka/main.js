// ============================================================
// Portfolio Loka Muse — main.js
// Vanilla JS, tanpa framework:
//  1. Reveal on scroll (IntersectionObserver)
//  2. Animasi angka statistik (count-up)
//  3. Menu navigasi mobile
//  4. Salin perintah install ke clipboard
// ============================================================
(function () {
  "use strict";

  // 1. Reveal on scroll — elemen .reveal jadi terlihat saat masuk viewport.
  //    Sekali terlihat, observer dilepas (tidak diulang-ulang).
  var revealEls = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window) {
    var revealObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          revealObserver.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    revealEls.forEach(function (el) { revealObserver.observe(el); });
  } else {
    // Fallback browser lama: tampilkan semua.
    revealEls.forEach(function (el) { el.classList.add("is-visible"); });
  }

  // 2. Count-up statistik — angka naik dari 0 ke target (data-count)
  //    saat blok statistik pertama kali terlihat.
  var stats = document.querySelector(".stats");
  var counted = false;
  function countUp() {
    if (counted || !stats) return;
    counted = true;
    document.querySelectorAll("[data-count]").forEach(function (el) {
      var target = parseInt(el.getAttribute("data-count"), 10) || 0;
      var start = null;
      var duration = 900;
      function tick(now) {
        if (start === null) start = now;
        var p = Math.min((now - start) / duration, 1);
        // Easing: cepat di awal, melambat di akhir.
        var eased = 1 - Math.pow(1 - p, 3);
        el.textContent = String(Math.round(target * eased));
        if (p < 1) requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });
  }
  if (stats && "IntersectionObserver" in window) {
    var statsObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) { countUp(); statsObserver.disconnect(); }
      });
    }, { threshold: 0.4 });
    statsObserver.observe(stats);
  } else {
    countUp();
  }

  // 3. Menu navigasi mobile.
  var toggle = document.getElementById("navToggle");
  var links = document.getElementById("navLinks");
  if (toggle && links) {
    toggle.addEventListener("click", function () {
      var open = links.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", open ? "Tutup menu" : "Buka menu");
    });
    links.addEventListener("click", function (e) {
      if (e.target.closest("a")) {
        links.classList.remove("is-open");
        toggle.setAttribute("aria-expanded", "false");
      }
    });
  }

  // 4. Salin perintah install — pakai Clipboard API, fallback ke
  //    execCommand buat browser lama / konteks non-HTTPS.
  var copyBtn = document.getElementById("copyBtn");
  var installCmd = document.getElementById("installCmd");
  if (copyBtn && installCmd) {
    copyBtn.addEventListener("click", function () {
      var text = installCmd.textContent.trim();
      var done = function () {
        var label = copyBtn.textContent;
        copyBtn.textContent = "Tersalin ✓";
        setTimeout(function () { copyBtn.textContent = label; }, 2000);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
      } else {
        fallbackCopy(text);
        done();
      }
    });
  }
  function fallbackCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) { /* abaikan */ }
    document.body.removeChild(ta);
  }
})();
