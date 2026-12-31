(() => {
  const widget = document.querySelector(".zh-readers");
  if (!widget || location.hostname !== "zephyr.lyiot.cn" ||
      navigator.doNotTrack === "1" || navigator.globalPrivacyControl ||
      /\/(404|search|genindex)$/.test(widget.dataset.page)) return;

  const search = document.querySelector(".wy-side-nav-search .search-container");
  if (!search) return;
  search.before(widget);

  const key = "zh-active-reader";
  let token = crypto.randomUUID();
  let opened = false;
  let pending = false;
  let disabled = false;
  let timer;

  // Share a short-lived identity across tabs, without maintaining a visit history.
  function reader() {
    try {
      const active = JSON.parse(localStorage.getItem(key));
      if (active && Math.abs(Date.now() - active.time) < 90000) token = active.id;
      localStorage.setItem(key, JSON.stringify({ id: token, time: Date.now() }));
    } catch { /* Storage disabled: count this tab independently. */ }
    return token;
  }

  function currentSection() {
    const y = innerHeight * 0.35;
    const content = document.querySelector(".rst-content");
    if (!content) return "";
    const rect = content.getBoundingClientRect();
    const section = document.elementFromPoint(rect.left + rect.width / 2, y)
      ?.closest(".rst-content section[id], .rst-content div.section[id]");
    return section?.id || "";
  }

  async function update() {
    clearTimeout(timer);
    if (disabled || pending || document.hidden) return;
    pending = true;
    const view = !opened;
    opened = true;
    let delay = 30000;
    try {
      const response = await fetch("/api/readers", {
        method: "POST", credentials: "omit", referrerPolicy: "origin",
        headers: { "Content-Type": "application/json" },
        signal: AbortSignal.timeout(8000),
        body: JSON.stringify({ reader: reader(), page: widget.dataset.page,
          view, section: view ? "" : currentSection() })
      });
      if (response.status === 204) {
        disabled = true;
        widget.hidden = true;
        return;
      }
      if (!response.ok) throw Error();
      const { online, visits } = await response.json();
      if (![online, visits].every(Number.isSafeInteger)) throw Error();
      widget.querySelector(".zh-online").textContent = online.toLocaleString("zh-CN") + " 人正在阅读";
      widget.querySelector(".zh-visits").textContent = " · 累计访问 " + visits.toLocaleString("zh-CN") + " 次";
      widget.hidden = false;
    } catch {
      widget.hidden = true;
      delay = 120000;
    } finally {
      pending = false;
      if (!disabled && !document.hidden) timer = setTimeout(update, delay);
    }
  }

  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden) {
      if (!opened) update();
      else timer = setTimeout(update, 30000);
    }
  });
  update();
})();
