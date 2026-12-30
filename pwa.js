/* ClipiT PWA: service-worker registration + install prompt.
   Android/Chrome: native beforeinstallprompt. iOS Safari: no prompt API,
   so show Share -> Add to Home Screen instructions instead. */
(function () {
  "use strict";
  var standalone =
    window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
  if (standalone) return; // already installed — no banner
  try {
    if (sessionStorage.getItem("clipit-install-dismissed")) return;
  } catch (e) {}

  var deferredPrompt = null;
  var isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
  var isSafari = /^((?!chrome|android|crios|fxios).)*safari/i.test(navigator.userAgent);

  var bar = document.createElement("div");
  bar.setAttribute("role", "region");
  bar.setAttribute("aria-label", "Install ClipiT");
  bar.style.cssText =
    "position:fixed;left:12px;right:12px;bottom:calc(12px + env(safe-area-inset-bottom));z-index:9999;" +
    "display:none;align-items:center;gap:12px;max-width:520px;margin:0 auto;padding:12px 14px;" +
    "background:#12121e;border:1px solid #2c2c47;border-radius:18px;color:#fff;" +
    "box-shadow:0 10px 40px rgba(0,0,0,.55),0 0 24px rgba(0,229,255,.18);" +
    "font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif";
  bar.innerHTML =
    '<img src="/assets/icon-192.png" alt="ClipiT" width="48" height="48" ' +
    'style="border-radius:12px;flex:0 0 auto">' +
    '<div style="flex:1;min-width:0">' +
    '<div style="font-weight:800;font-size:15px">Get the ClipiT app</div>' +
    '<div id="clipit-install-sub" style="color:#a7a7bd;font-size:13px;line-height:1.35">' +
    "Free · no watermark · opens full-screen from your home screen</div></div>" +
    '<button id="clipit-install-btn" style="flex:0 0 auto;border:0;cursor:pointer;font-weight:800;' +
    "font-size:14px;padding:11px 16px;border-radius:999px;color:#05050d;" +
    'background:linear-gradient(90deg,#00e5ff,#ff2ea6)">Install</button>' +
    '<button id="clipit-install-x" aria-label="Dismiss" style="flex:0 0 auto;border:0;cursor:pointer;' +
    'background:transparent;color:#a7a7bd;font-size:20px;line-height:1;padding:4px">×</button>';

  function show() { bar.style.display = "flex"; }
  function hide() { bar.style.display = "none"; }

  document.addEventListener("DOMContentLoaded", function () {
    document.body.appendChild(bar);
    document.getElementById("clipit-install-x").addEventListener("click", function () {
      hide();
      try { sessionStorage.setItem("clipit-install-dismissed", "1"); } catch (e) {}
    });
    document.getElementById("clipit-install-btn").addEventListener("click", function () {
      if (deferredPrompt) {
        deferredPrompt.prompt();
        deferredPrompt.userChoice.then(function () {
          deferredPrompt = null;
          hide();
        });
      } else if (isIOS) {
        document.getElementById("clipit-install-sub").innerHTML =
          "Tap <b>Share</b> ⤴ at the bottom of Safari, then <b>Add to Home Screen</b>, then <b>Add</b>.";
        document.getElementById("clipit-install-btn").textContent = "Got it";
        deferredPrompt = null;
        this.onclick = hide;
      } else {
        document.getElementById("clipit-install-sub").innerHTML =
          "Open your browser menu <b>⋮</b>, then tap <b>Install app</b> / <b>Add to Home screen</b>.";
        document.getElementById("clipit-install-btn").textContent = "Got it";
        this.onclick = hide;
      }
    });
    // iOS never fires beforeinstallprompt — show instructions banner there.
    // Everywhere else, wait for the native prompt so Install actually installs.
    if (isIOS && isSafari) setTimeout(show, 1200);
  });

  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    deferredPrompt = e;
    show();
  });
  window.addEventListener("appinstalled", hide);
})();
