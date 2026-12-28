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

  function isThemeSheetReady(lnk) {
    if (!lnk) return true;
    try {
      return Boolean(lnk.sheet && lnk.sheet.cssRules && lnk.sheet.cssRules.length > 0);
    } catch (err) {
      return Boolean(lnk.sheet);
    }
  }

  function warmThemeSheet(mode) {
    var lnk = findThemeLink(mode);
    if (!lnk) return;
    // Keep media="not all" (never applies styles) while clearing disabled so the
    // browser downloads and parses the inactive stylesheet into memory immediately.
    if (lnk.disabled && (lnk.media === "not all" || lnk.media.indexOf("not all") !== -1)) {
      lnk.disabled = false;
    }
  }

  function ensureThemeSheetLoaded(mode) {
    var target = findThemeLink(mode);
    if (!target || isThemeSheetReady(target)) {
      return Promise.resolve();
    }
    return new Promise(function (resolve) {
      var done = false;
      var finish = function () {
        if (done) return;
        done = true;
        resolve();
      };
      target.addEventListener("load", finish, { once: true });
      target.addEventListener("error", finish, { once: true });
      // Trigger stylesheet load WITHOUT applying it yet (keep media="not all").
      // IMPORTANT: Never call requestAnimationFrame here or inside startViewTransition!
      if (target.disabled) {
        if (!target.media || target.media === "all") {
          target.media = "not all";
        }
        target.disabled = false;
      }
      if (isThemeSheetReady(target)) {
        finish();
        return;
      }
      setTimeout(finish, 1500);
    });
  }

  function enhanceThemeToggle() {
    var attach = function () {
      var toggle = document.getElementById("dark-mode-toggle");
      if (!toggle || !toggle.shadowRoot || toggle._zhRippleBound) return;
      toggle._zhRippleBound = true;

      // Preload & parse the inactive theme stylesheet into memory right away
      warmThemeSheet("light");
      warmThemeSheet("dark");
      setTimeout(function () {
        warmThemeSheet("light");
        warmThemeSheet("dark");
      }, 120);

      var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)");
      var activeTransition = null;
      var switchSeq = 0;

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

          var applyChangeSync = function () {
            toggle.permanent = nextPermanent;
            toggle.mode = nextMode;
            var radioPart = !nextPermanent
              ? "systemThreeWayRadio"
              : (nextMode === "dark" ? "darkThreeWayRadio" : "lightThreeWayRadio");
            var radio = toggle.shadowRoot.querySelector('[part="' + radioPart + '"]');
            if (radio) radio.checked = true;
            // Keep outgoing stylesheet parsed in memory (media="not all", disabled=false)
            // so switching back is always synchronous with zero network revalidation.
            warmThemeSheet(nextMode === "dark" ? "light" : "dark");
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
            // Re-assert disabled=false after dark-mode-toggle's colorschemechange handler
            warmThemeSheet(nextMode === "dark" ? "light" : "dark");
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
          var seq = ++switchSeq;

          ensureThemeSheetLoaded(nextMode).then(function () {
            if (seq !== switchSeq) return;

            if (!visualChanged || typeof document.startViewTransition !== "function" ||
                (reducedMotion && reducedMotion.matches)) {
              applyChangeSync();
              return;
            }

            if (activeTransition) {
              try { activeTransition.skipTransition(); } catch (err) {}
              activeTransition = null;
            }

            // Disable element-level CSS transitions (e.g. .landing-card 0.2s) during snapshot
            // so ::view-transition-new(root) captures final crisp colors with zero gray fade.
            document.documentElement.classList.add("zh-theme-switching");

            // Synchronous updateCallback: NEVER await rAF or network inside startViewTransition!
            var transition = document.startViewTransition(function () {
              applyChangeSync();
            });
            activeTransition = transition;

            transition.ready.then(function () {
              document.documentElement.animate(
                {
                  clipPath: [
                    "circle(0px at " + x + "px " + y + "px)",
                    "circle(" + endRadius + "px at " + x + "px " + y + "px)"
                  ]
                },
                {
                  duration: 420,
                  easing: "cubic-bezier(0.22, 1, 0.36, 1)",
                  pseudoElement: "::view-transition-new(root)"
                }
              );
            }).catch(function () {});

            var cleanup = function () {
              if (activeTransition === transition) {
                activeTransition = null;
              }
              document.documentElement.classList.remove("zh-theme-switching");
            };
            transition.finished.then(cleanup, cleanup);
          });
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
