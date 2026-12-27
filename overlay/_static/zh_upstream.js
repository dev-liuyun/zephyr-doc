/* Chinese <-> English original section-level jump helpers for Zephyr Chinese Docs */
(function () {
  var meta = document.querySelector('meta[name="zh-upstream-page"]');
  if (!meta) return;
  var baseUrl = (meta.getAttribute("content") || "").trim();
  if (!baseUrl) return;

  var isSpecialPage = /\/(index|genindex|search)\.html$/.test(baseUrl) &&
    /(genindex|search|404)/.test(window.location.pathname);

  function getSections() {
    return Array.prototype.slice.call(
      document.querySelectorAll('.rst-content section[id], .rst-content div.section[id]')
    );
  }

  function getActiveSectionId() {
    if (isSpecialPage) return "";
    var rawHash = (window.location.hash || "").replace(/^#/, "");
    if (rawHash) {
      var target = document.getElementById(rawHash);
      if (target) {
        var r = target.getBoundingClientRect();
        if (r.top >= -120 && r.top <= window.innerHeight * 0.65) {
          return rawHash;
        }
      }
    }
    var sections = getSections();
    var active = "";
    for (var i = 0; i < sections.length; i++) {
      var sec = sections[i];
      if (!sec.id) continue;
      // Skip top-level page wrapper section (first h1) so top of page jumps cleanly without hash
      if (i === 0 && sec.querySelector(":scope > h1")) continue;
      var rect = sec.getBoundingClientRect();
      if (rect.top <= 120) {
        active = sec.id;
      } else {
        break;
      }
    }
    return active || rawHash;
  }

  function buildTargetUrl(sectionId) {
    if (!sectionId || isSpecialPage) return baseUrl;
    return baseUrl + "#" + encodeURIComponent(sectionId);
  }

  function syncUpstreamLinks() {
    var secId = getActiveSectionId();
    var url = buildTargetUrl(secId);
    var links = document.querySelectorAll("[data-zh-upstream-link]");
    for (var i = 0; i < links.length; i++) {
      links[i].setAttribute("href", url);
    }
    return url;
  }

  function injectHeadingEnglishLinks() {
    if (isSpecialPage) return;
    var headings = document.querySelectorAll(
      ".rst-content section[id] > h1, .rst-content section[id] > h2, " +
      ".rst-content section[id] > h3, .rst-content section[id] > h4"
    );
    for (var i = 0; i < headings.length; i++) {
      var h = headings[i];
      if (h.querySelector(".zh-en-anchor")) continue;
      var sec = h.parentElement;
      if (!sec || !sec.id) continue;
      var headerlink = h.querySelector("a.headerlink");
      var href = h.tagName === "H1" ? baseUrl : buildTargetUrl(sec.id);
      var a = document.createElement("a");
      a.className = "zh-en-anchor";
      a.href = href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.title = "查看本节英文原版";
      a.setAttribute("aria-label", "查看本节英文原版");
      a.textContent = "EN ↗";
      if (headerlink && headerlink.parentNode === h) {
        h.insertBefore(a, headerlink.nextSibling);
      } else {
        h.appendChild(a);
      }
    }
  }

  function injectMobileTopbarLink() {
    var navTop = document.querySelector(".wy-nav-top");
    if (!navTop || navTop.querySelector(".zh-mobile-en-link")) return;
    var a = document.createElement("a");
    a.className = "zh-mobile-en-link";
    a.href = baseUrl;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.setAttribute("data-zh-upstream-link", "1");
    a.title = "查看当前页英文原版";
    a.textContent = "EN ↗";
    navTop.appendChild(a);
  }

  function injectFloatingLink() {
    if (document.getElementById("zh-floating-en-btn")) return;
    var a = document.createElement("a");
    a.id = "zh-floating-en-btn";
    a.className = "zh-floating-en-btn";
    a.href = baseUrl;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.setAttribute("data-zh-upstream-link", "1");
    a.setAttribute("data-nosnippet", "");
    a.title = "查看当前小节英文原版 (Alt+E)";
    a.textContent = "英文原版 ↗";
    a.hidden = true;
    document.body.appendChild(a);

    var ticking = false;
    function updateFloating() {
      ticking = false;
      var show = window.scrollY > 300;
      a.hidden = !show;
      if (show) syncUpstreamLinks();
    }
    window.addEventListener(
      "scroll",
      function () {
        if (!ticking) {
          ticking = true;
          window.requestAnimationFrame(updateFloating);
        }
      },
      { passive: true }
    );
  }

  function init() {
    injectHeadingEnglishLinks();
    injectMobileTopbarLink();
    injectFloatingLink();
    syncUpstreamLinks();

    window.addEventListener("hashchange", syncUpstreamLinks);

    document.addEventListener("click", function (e) {
      var link = e.target && e.target.closest ? e.target.closest("[data-zh-upstream-link]") : null;
      if (link) {
        link.setAttribute("href", syncUpstreamLinks());
      }
    });

    document.addEventListener("keydown", function (e) {
      if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      if ((e.key || "").toLowerCase() !== "e") return;
      var tag = document.activeElement ? document.activeElement.tagName : "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" ||
          (document.activeElement && document.activeElement.isContentEditable)) {
        return;
      }
      var modal = document.getElementById("zh-pagefind-modal");
      if (modal && !modal.hidden) return;
      e.preventDefault();
      var url = syncUpstreamLinks();
      window.open(url, "_blank", "noopener,noreferrer");
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
