/* Routing: the page address is the single source of view state. */
(function () {
  "use strict";
  var UI = window.ExplorerUI;
  var C = window.ExplorerCore;
  var h = UI.h;
  var main = document.getElementById("main");
  var data = C.findData(window);

  if (!data || data.schema_version !== 1) {
    UI.fill(main, h("div", { class: "page-head", role: "alert" },
      h("h1", { text: "The recorded data did not load." }),
      h("p", { text: "This page needs data.js, with the expected schema version, in the same folder as index.html." })));
    return;
  }

  var index = C.buildIndex(data);
  var current = null;
  var rendered = null;
  var scrolls = new Map();
  var remembered = {};
  var toastTimer = 0;

  function resolve(hash) {
    var state = C.normalizeState(C.parseHash(hash), index);
    if (state.view === "evidence" && !state.case) {
      var matches = C.filterTurns(index, state);
      state.case = (matches[0] || data.turns[0]).key;
      state = C.normalizeState(state, index);
    }
    return state;
  }

  function writeUrl(hash, replace) {
    try {
      history[replace ? "replaceState" : "pushState"](null, "", hash);
    } catch (e) {
      /* Some browsers refuse history calls on local files; the hash still works. */
      if (replace) location.replace(hash);
      else location.hash = hash;
    }
  }

  function toast(message) {
    var node = document.getElementById("toast");
    node.textContent = message;
    node.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { node.classList.remove("is-on"); node.textContent = ""; }, 2600);
  }

  function copy(text, message) {
    function manual() {
      var box = h("textarea", { class: "offscreen", readonly: true, "aria-hidden": "true" });
      box.value = text;
      document.body.appendChild(box);
      box.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      box.remove();
      if (ok) toast(message);
      else window.prompt("Copy this text:", text);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(function () { toast(message); }, manual);
    } else manual();
  }

  var ctx = {
    data: data,
    index: index,
    state: function () { return current; },
    go: function (state, replace) {
      var hash = C.serializeState(state);
      if (rendered !== null) scrolls.set(rendered, window.scrollY);
      writeUrl(hash, replace);
      apply("go");
    },
    patch: function (patch, replace) { ctx.go(Object.assign({}, current, patch), replace); },
    copy: copy
  };

  function syncChrome(state) {
    var view = UI.views[state.view];
    document.querySelectorAll("[data-view]").forEach(function (a) {
      var name = a.getAttribute("data-view");
      var here = name === state.view;
      if (here) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
      if (a.closest("nav")) a.setAttribute("href", !here && remembered[name] ? remembered[name] : C.link({ view: name }));
    });
    document.title = (state.view === "evidence" && state.case ? state.case + " · " : "") +
      view.title + " · Hotel state tracking replay";
    document.body.setAttribute("data-current-view", state.view);
  }

  function apply(reason) {
    var state = resolve(location.hash);
    var hash = C.serializeState(state);
    if (location.hash && location.hash !== hash) writeUrl(hash, true);
    if (hash === rendered) return;
    var previous = current;
    var fresh = !previous || previous.view !== state.view;
    var focusKey = document.activeElement && document.activeElement.getAttribute
      ? document.activeElement.getAttribute("data-fk") : null;
    var keepY = window.scrollY;
    UI.hideTip();
    if (fresh && previous && UI.views[previous.view].leave) UI.views[previous.view].leave();
    current = state;
    rendered = hash;
    remembered[state.view] = hash;
    syncChrome(state);
    if (fresh) UI.fill(main);
    main.className = "view-" + state.view;
    UI.views[state.view].render(ctx, state, main, fresh);

    if (focusKey && document.activeElement === document.body) {
      var again = main.querySelector('[data-fk="' + focusKey + '"]');
      if (again) again.focus({ preventScroll: true });
    }
    if (reason === "history" && scrolls.has(hash)) restoreScroll(scrolls.get(hash));
    else if (fresh && previous) {
      window.scrollTo(0, 0);
      var title = document.getElementById("page-title");
      if (title) title.focus({ preventScroll: true });
    } else if (!fresh && state.view !== "evidence") restoreScroll(keepY);
    else if (!fresh && previous.case !== state.case) revealCase();
  }

  function restoreScroll(y) {
    window.scrollTo(0, y);
    requestAnimationFrame(function () { window.scrollTo(0, y); });
  }

  /* After moving to another turn, bring the case header back if it has scrolled away. */
  function revealCase() {
    var node = document.getElementById("case");
    if (!node) return;
    var top = node.getBoundingClientRect().top;
    if (top < 0 || top > window.innerHeight * 0.6) node.scrollIntoView({ block: "start" });
  }

  if ("scrollRestoration" in history) history.scrollRestoration = "manual";

  document.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest("a") : null;
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var href = a.getAttribute("href") || "";
    if (href.indexOf("#view=") !== 0) return;
    e.preventDefault();
    if (a.closest("#quick-featured") || href !== rendered) {
      if (rendered !== null) scrolls.set(rendered, window.scrollY);
      if (href !== location.hash) writeUrl(href, false);
      var key = a.getAttribute("data-fk");
      apply("go");
      if (key && document.activeElement === document.body) {
        var again = main.querySelector('[data-fk="' + key + '"]');
        if (again) again.focus({ preventScroll: true });
      }
    }
  });

  document.getElementById("skip").addEventListener("click", function (e) {
    e.preventDefault();
    var title = document.getElementById("page-title");
    (title || main).focus();
  });

  document.getElementById("copy-link").addEventListener("click", function () {
    if (!location.hash) writeUrl(rendered, true);
    copy(location.href, "Link to this exact state copied");
  });

  var lastScroll = 0;
  window.addEventListener("scroll", function () {
    var now = Date.now();
    if (now - lastScroll < 100) return;
    lastScroll = now;
    if (rendered !== null && C.serializeState(resolve(location.hash)) === rendered) scrolls.set(rendered, window.scrollY);
    UI.hideTip();
  }, { passive: true });

  window.addEventListener("popstate", function () { apply("history"); });
  window.addEventListener("hashchange", function () { apply("history"); });

  apply("load");
})();
