(function () {
  const i18n = window.KedrLandingI18n;
  const STORAGE_KEY = "kedr-site-locale";

  function languages() {
    if (navigator.languages && navigator.languages.length) return navigator.languages;
    return navigator.language ? [navigator.language] : [];
  }

  function savedLocale() {
    try {
      return i18n.match(localStorage.getItem(STORAGE_KEY));
    } catch (_error) {
      return null;
    }
  }

  function saveLocale(locale) {
    try {
      localStorage.setItem(STORAGE_KEY, locale);
    } catch (_error) {
      /* private mode */
    }
  }

  function paramLocale() {
    try {
      return i18n.match(new URLSearchParams(location.search).get("lang"));
    } catch (_error) {
      return null;
    }
  }

  function pathLocale() {
    const parts = location.pathname.split("/").filter(Boolean);
    const last = parts[parts.length - 1] === "index.html"
      ? parts[parts.length - 2]
      : parts[parts.length - 1];
    return i18n.match(last) || "ru";
  }

  function localeHref(locale) {
    const current = pathLocale();
    if (current === "ru") return locale === "ru" ? "./" : `${locale}/`;
    return locale === "ru" ? "../" : `../${locale}/`;
  }

  function go(locale) {
    const hash = location.hash || "";
    location.assign(localeHref(locale) + hash);
  }

  function browserLocale() {
    for (const tag of languages()) {
      const hit = i18n.match(tag);
      if (hit) return hit;
    }
    return "ru";
  }

  function closeMenu(menu, button) {
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
  }

  function openMenu(menu, button) {
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    const selected = menu.querySelector('[aria-current="page"]') || menu.querySelector("[data-lang-option]");
    if (selected) selected.focus();
  }

  function mountSwitcher() {
    const root = document.querySelector("[data-lang]");
    if (!root) return;
    const button = root.querySelector("[data-lang-button]");
    const menu = root.querySelector("[data-lang-menu]");

    for (const option of menu.querySelectorAll("[data-lang-option]")) {
      option.addEventListener("click", () => {
        saveLocale(option.dataset.langOption);
      });
    }

    button.addEventListener("click", () => {
      if (menu.hidden) openMenu(menu, button);
      else closeMenu(menu, button);
    });

    button.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openMenu(menu, button);
      }
    });

    menu.addEventListener("keydown", (event) => {
      const options = [...menu.querySelectorAll("[data-lang-option]")];
      const index = options.indexOf(document.activeElement);
      if (event.key === "Escape") {
        event.preventDefault();
        closeMenu(menu, button);
        button.focus();
      } else if (event.key === "ArrowDown") {
        event.preventDefault();
        options[(index + 1) % options.length].focus();
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        options[(index - 1 + options.length) % options.length].focus();
      } else if (event.key === "Home") {
        event.preventDefault();
        options[0].focus();
      } else if (event.key === "End") {
        event.preventDefault();
        options[options.length - 1].focus();
      }
    });

    document.addEventListener("click", (event) => {
      if (!root.contains(event.target)) closeMenu(menu, button);
    });
  }

  function mountSuggest(pageLocale) {
    const banner = document.querySelector("[data-lang-suggest]");
    if (!banner || savedLocale()) return;
    const suggested = browserLocale();
    if (suggested === pageLocale) return;
    const text = banner.querySelector("[data-lang-suggest-text]");
    const open = banner.querySelector("[data-lang-suggest-open]");
    const stay = banner.querySelector("[data-lang-suggest-stay]");
    text.textContent = i18n.t(suggested, "suggest");
    open.textContent = i18n.t(suggested, "suggestOpen");
    open.href = localeHref(suggested);
    stay.textContent = i18n.t(suggested, "suggestStay");
    banner.hidden = false;
    open.addEventListener("click", () => saveLocale(suggested));
    stay.addEventListener("click", () => {
      saveLocale(pageLocale);
      banner.hidden = true;
    });
  }

  const pageLocale = pathLocale();
  const legacy = paramLocale();
  if (legacy) {
    saveLocale(legacy);
    if (legacy !== pageLocale) {
      go(legacy);
      return;
    }
  }

  const saved = savedLocale();
  if (!legacy && saved && saved !== pageLocale && pageLocale === "ru") {
    go(saved);
    return;
  }

  mountSwitcher();
  mountSuggest(pageLocale);
})();
