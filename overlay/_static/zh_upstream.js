/* Chinese <-> English section-level jump & zero-flash circular ripple theme toggle */
(function () {
  var baseUrl = "";
  var isSpecialPage = false;

  function readMeta() {
    var meta = document.querySelector('meta[name="zh-upstream-page"]');
    if (!meta) return false;
    baseUrl = (meta.getAttribute("content") || "").trim();
    if (!baseUrl) return false;
    isSpecialPage =
      /\/(index|genindex|search)\.html$/.test(baseUrl) &&
      /(genindex|search|404)/.test(window.location.pathname);
    return true;
  }

  function getSections() {
    return Array.prototype.slice.call(
      document.querySelectorAll(".rst-content section[id], .rst-content div.section[id]")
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
    if (!baseUrl) return "";
    var secId = getActiveSectionId();
    var url = buildTargetUrl(secId);
    var links = document.querySelectorAll("[data-zh-upstream-link]");
    for (var i = 0; i < links.length; i++) {
      links[i].setAttribute("href", url);
    }
    return url;
  }

  function injectHeadingEnglishLinks() {
    if (!baseUrl || isSpecialPage) return;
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
    if (!baseUrl) return;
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
    if (!baseUrl || document.getElementById("zh-floating-en-btn")) return;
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

  function findThemeLink(mode) {
    var needle = mode === "dark" ? "dark.css" : "light.css";
    var links = document.querySelectorAll('link[rel="stylesheet"]');
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute("href") || "";
      if (href.indexOf(needle) !== -1) return links[i];
    }
    return null;
  }

  function waitForThemeSheet(mode) {
    return new Promise(function (resolve) {
      var target = findThemeLink(mode);
      var ready = function () {
        requestAnimationFrame(function () {
          requestAnimationFrame(function () { resolve(); });
        });
      };
      if (!target) {
        ready();
        return;
      }
      // Checking cssRules confirms the stylesheet is actually parsed & applied, not merely linked
      var isLoaded = false;
      try {
        isLoaded = Boolean(target.sheet && target.sheet.cssRules && target.sheet.cssRules.length > 0);
      } catch (err) {
        isLoaded = Boolean(target.sheet);
      }
      if (isLoaded) {
        ready();
        return;
      }
      var done = false;
      var finish = function () {
        if (done) return;
        done = true;
        ready();
      };
      target.addEventListener("load", finish, { once: true });
      target.addEventListener("error", finish, { once: true });
      setTimeout(finish, 300);
    });
  }

  function enhanceThemeToggle() {
    var attach = function () {
      var toggle = document.getElementById("dark-mode-toggle");
      if (!toggle || !toggle.shadowRoot || toggle._zhRippleBound) return;
      toggle._zhRippleBound = true;

      // Pre-warm both theme CSS files in browser cache so switching never flashes unstyled white
      ["light", "dark"].forEach(function (m) {
        var lnk = findThemeLink(m);
        if (lnk && lnk.href) {
          try { fetch(lnk.href, { credentials: "same-origin" }).catch(function () {}); } catch (err) {}
        }
      });

      var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)");

      toggle.shadowRoot.addEventListener(
        "click",
        function (e) {
          var el = e.target && e.target.closest ? e.target.closest("label[part]") : null;
          if (!el) return;
          var part = el.getAttribute("part") || "";
          var nextMode = null;
          var nextPermanent = null;
          if (part === "lightThreeWayLabel" || part === "lightLabel") {
            nextMode = "light";
            nextPermanent = true;
          } else if (part === "darkThreeWayLabel" || part === "darkLabel") {
            nextMode = "dark";
            nextPermanent = true;
          } else if (part === "systemThreeWayLabel") {
            nextMode = window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
            nextPermanent = false;
          } else if (part === "toggleLabel") {
            nextMode = toggle.mode === "dark" ? "light" : "dark";
            nextPermanent = true;
          } else {
            return;
          }

          var applyChange = function () {
            toggle.permanent = nextPermanent;
            toggle.mode = nextMode;
            var radioPart = !nextPermanent
              ? "systemThreeWayRadio"
              : (nextMode === "dark" ? "darkThreeWayRadio" : "lightThreeWayRadio");
            var radio = toggle.shadowRoot.querySelector('[part="' + radioPart + '"]');
            if (radio) radio.checked = true;
            toggle.dispatchEvent(new CustomEvent("colorschemechange", {
              bubbles: true,
              composed: true,
              detail: { colorScheme: toggle.mode }
            }));
            toggle.dispatchEvent(new CustomEvent("permanentcolorscheme", {
              bubbles: true,
              composed: true,
              detail: { permanent: toggle.permanent }
            }));
          };

          var rect = el.getBoundingClientRect();
          var x = rect.left + rect.width / 2;
          var y = rect.top + rect.height / 2;
          var endRadius = Math.hypot(
            Math.max(x, window.innerWidth - x),
            Math.max(y, window.innerHeight - y)
          );

          e.preventDefault();
          e.stopImmediatePropagation();

          var visualChanged = toggle.mode !== nextMode;
          if (!visualChanged || typeof document.startViewTransition !== "function" ||
              (reducedMotion && reducedMotion.matches)) {
            applyChange();
            return;
          }

          var transition = document.startViewTransition(function () {
            // Enable incoming stylesheet first, wait until parsed, then finalize toggle state
            var incoming = findThemeLink(nextMode);
            if (incoming) {
              incoming.media = "all";
              incoming.disabled = false;
            }
            return waitForThemeSheet(nextMode).then(function () {
              applyChange();
              return new Promise(function (r) { requestAnimationFrame(r); });
            });
          });

          transition.ready.then(function () {
            document.documentElement.animate(
              {
                clipPath: [
                  "circle(0px at " + x + "px " + y + "px)",
                  "circle(" + endRadius + "px at " + x + "px " + y + "px)"
                ]
              },
              {
                duration: 460,
                easing: "cubic-bezier(0.22, 1, 0.36, 1)",
                pseudoElement: "::view-transition-new(root)"
              }
            );
          }).catch(function () {});
        },
        true
      );
    };

    if (window.customElements && customElements.whenDefined) {
      customElements.whenDefined("dark-mode-toggle").then(function () {
        attach();
        setTimeout(attach, 50);
      });
    }
    attach();
  }

  function init() {
    enhanceThemeToggle();
    if (!readMeta()) return;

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
      if (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        (document.activeElement && document.activeElement.isContentEditable)
      ) {
        return;
      }
      var modal = document.getElementById("zh-pagefind-modal");
      if (modal && !modal.hidden) return;
      e.preventDefault();
      var url = syncUpstreamLinks();
      if (url) window.open(url, "_blank", "noopener,noreferrer");
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
