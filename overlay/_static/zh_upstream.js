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

  var themeStyleCache = { light: null, dark: null };
  var themeFetchPromises = { light: null, dark: null };

  function getOrCreateInlineThemeStyle(mode) {
    if (themeStyleCache[mode]) return themeStyleCache[mode];
    var id = "zh-theme-inline-" + mode;
    var existing = document.getElementById(id);
    if (existing) {
      themeStyleCache[mode] = existing;
      return existing;
    }
    var st = document.createElement("style");
    st.id = id;
    st.setAttribute("data-zh-theme-inline", mode);
    st.media = "not all";
    document.head.appendChild(st);
    themeStyleCache[mode] = st;
    return st;
  }

  function resolveCssUrls(cssText, baseHref) {
    if (!cssText || !baseHref) return cssText;
    return cssText.replace(/url\(\s*(['"]?)([^'")]+)\1\s*\)/g, function (match, quote, rawUrl) {
      var u = (rawUrl || "").trim();
      if (!u || /^(?:data:|https?:|\/|#)/i.test(u)) return match;
      try {
        var resolved = new URL(u, baseHref).href;
        return "url(" + quote + resolved + quote + ")";
      } catch (err) {
        return match;
      }
    });
  }

  function preloadInlineTheme(mode) {
    var st = getOrCreateInlineThemeStyle(mode);
    if (st.textContent && st.textContent.length > 0) {
      return Promise.resolve(st);
    }
    if (themeFetchPromises[mode]) return themeFetchPromises[mode];
    var lnk = findThemeLink(mode);
    if (!lnk || !lnk.href) {
      return Promise.resolve(null);
    }
    themeFetchPromises[mode] = fetch(lnk.href, { credentials: "same-origin" })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.text();
      })
      .then(function (cssText) {
        st.textContent = resolveCssUrls(cssText, lnk.href);
        return st;
      })
      .catch(function () {
        themeFetchPromises[mode] = null;
        return null;
      });
    return themeFetchPromises[mode];
  }

  function syncInlineThemeMedia(activeMode) {
    ["light", "dark"].forEach(function (m) {
      var st = themeStyleCache[m];
      if (!st || !st.textContent) return;
      st.media = m === activeMode ? "all" : "not all";
    });
  }

  function adoptInlineThemeSheets(toggle) {
    if (!toggle || toggle._zhInlineAdopted) return Boolean(toggle && toggle._zhInlineAdopted);
    var stLight = themeStyleCache.light;
    var stDark = themeStyleCache.dark;
    if (!stLight || !stLight.textContent || !stDark || !stDark.textContent) {
      return false;
    }

    var currentMode = toggle.mode === "dark" ? "dark" : "light";
    stLight.media = currentMode === "light" ? "all" : "not all";
    stLight.disabled = currentMode !== "light";
    stDark.media = currentMode === "dark" ? "all" : "not all";
    stDark.disabled = currentMode !== "dark";

    // Redirect dark-mode-toggle's internal stylesheet lists from network <link> tags
    // to our in-memory <style> tags so toggling NEVER triggers HTTP 304 revalidation.
    var replacedLight = false;
    var replacedDark = false;
    Object.keys(toggle).forEach(function (key) {
      var list = toggle[key];
      if (!list || typeof list.forEach !== "function" || !list.length) return;
      var first = list[0];
      if (!first || first.tagName !== "LINK") return;
      var href = first.getAttribute("href") || "";
      if (href.indexOf("light.css") !== -1) {
        toggle[key] = [stLight];
        replacedLight = true;
      } else if (href.indexOf("dark.css") !== -1) {
        toggle[key] = [stDark];
        replacedDark = true;
      }
    });

    if (replacedLight && replacedDark) {
      ["light", "dark"].forEach(function (m) {
        var lnk = findThemeLink(m);
        if (lnk) {
          lnk.media = "not all";
          lnk.disabled = true;
        }
      });
      toggle._zhInlineAdopted = true;
      return true;
    }
    return false;
  }

  function enhanceThemeToggle() {
    var attach = function () {
      var toggle = document.getElementById("dark-mode-toggle");
      if (!toggle || !toggle.shadowRoot || toggle._zhRippleBound) return;
      toggle._zhRippleBound = true;

      // Background-fetch both light.css & dark.css (~4 KB each) into inline <style> tags
      // and detach the network <link> elements so toggling does 0 HTTP requests (0 ms I/O).
      var readyBoth = Promise.all([
        preloadInlineTheme("light"),
        preloadInlineTheme("dark")
      ]).then(function () {
        adoptInlineThemeSheets(toggle);
      });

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
            adoptInlineThemeSheets(toggle);
            syncInlineThemeMedia(nextMode);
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
          var seq = ++switchSeq;

          var runTransition = function () {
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

            // Synchronous updateCallback on in-memory <style> tags: 0 network I/O!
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
                  duration: 280,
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
          };

          if (toggle._zhInlineAdopted) {
            // Fast path: 0 ms synchronous start, 0 network requests!
            runTransition();
          } else {
            readyBoth.then(runTransition);
          }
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
