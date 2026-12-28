(function () {
  const SITE = "https://kedr-sacd.ru/app-i18n";
  const CACHE_CATALOG = "kedr-i18n-catalog";
  const CACHE_PACK = "kedr-i18n-pack:";
  const packs = {};
  let catalog = { version: 0, locales: [] };

  function fill(template, vars) {
    let text = template;
    if (!vars) return text;
    for (const [name, value] of Object.entries(vars)) {
      text = text.replaceAll(`{${name}}`, String(value));
    }
    return text;
  }

  function localeIds() {
    return catalog.locales.map((item) => item.id);
  }

  function known(locale) {
    return localeIds().includes(locale) || Boolean(packs[locale]);
  }

  function negotiate(saved, tags) {
    if (known(saved)) return saved;
    const list = tags && tags.length ? tags : [];
    for (const tag of list) {
      const base = String(tag || "").toLowerCase().replace("_", "-").split("-")[0];
      if (known(base)) return base;
    }
    if (known("en")) return "en";
    if (known("ru")) return "ru";
    return localeIds()[0] || "ru";
  }

  function readCache(key) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch (_error) {
      return null;
    }
  }

  function writeCache(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch (_error) {
      /* private mode or quota */
    }
  }

  async function fetchJson(url) {
    const response = await fetch(url, { cache: "no-cache" });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }

  function sources() {
    const list = [];
    if (typeof location !== "undefined" && location.origin && location.origin !== "null") {
      list.push(`${location.origin}/app-i18n`);
    }
    list.push(SITE);
    return list;
  }

  async function fetchFromSources(name) {
    let lastError = null;
    for (const base of sources()) {
      try {
        return await fetchJson(`${base}/${name}`);
      } catch (error) {
        lastError = error;
      }
    }
    throw lastError || new Error(name);
  }

  function rememberCatalog(next) {
    if (!next || !Array.isArray(next.locales) || !next.locales.length) return false;
    catalog = next;
    writeCache(CACHE_CATALOG, next);
    return true;
  }

  function rememberPack(pack) {
    if (!pack || !pack.id || !pack.text) return false;
    packs[pack.id] = pack;
    writeCache(CACHE_PACK + pack.id, pack);
    return true;
  }

  async function ensure(locale) {
    if (packs[locale]) return packs[locale];
    const cached = readCache(CACHE_PACK + locale);
    if (cached) rememberPack(cached);
    try {
      rememberPack(await fetchFromSources(`${locale}.json`));
    } catch (_error) {
      if (!packs[locale]) throw _error;
    }
    return packs[locale];
  }

  async function load(options) {
    if (options && options.catalog && options.packs) {
      rememberCatalog(options.catalog);
      for (const pack of options.packs) rememberPack(pack);
      return true;
    }
    const cachedCatalog = readCache(CACHE_CATALOG);
    if (cachedCatalog) rememberCatalog(cachedCatalog);
    try {
      rememberCatalog(await fetchFromSources("index.json"));
    } catch (_error) {
      if (!catalog.locales.length) return false;
    }
    const wanted = negotiate(savedLocale(), typeof navigator !== "undefined"
      ? (navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language])
      : []);
    try {
      await ensure(wanted);
    } catch (_error) {
      return Boolean(packs[wanted] || Object.keys(packs).length);
    }
    return true;
  }

  function packFor(locale) {
    return packs[locale] || packs.en || packs.ru || null;
  }

  function mount(locale) {
    const pack = packFor(locale);
    const lang = pack ? pack.id : (locale === "ru" ? "ru" : "en");
    const text = pack ? pack.text : {};
    const fallback = packs.en ? packs.en.text : {};

    function t(key, vars) {
      const template = text[key] ?? fallback[key] ?? key;
      return fill(template, vars);
    }

    function serverText(value) {
      if (!value) return "";
      if (!pack || pack.id === "ru" || (!Object.keys(pack.server || {}).length && !(pack.patterns || []).length)) {
        return value;
      }
      if (pack.server && pack.server[value]) return pack.server[value];
      for (const rule of pack.patterns || []) {
        const match = new RegExp(rule.re, rule.flags || "").exec(value);
        if (!match) continue;
        return String(rule.to).replace(/\$(\d+)/g, (_all, index) => {
          const captured = match[Number(index)] || "";
          return rule.music && captured === "музыкальная" ? "music" : captured;
        });
      }
      return value;
    }

    function formatHz(value) {
      const khz = value / 1000;
      const raw = Number.isInteger(khz) ? String(khz) : khz.toFixed(1);
      const shown = pack && pack.decimalComma ? raw.replace(".", ",") : raw;
      return `${shown} ${t("khz")}`;
    }

    function formatBytes(size) {
      const gb = size >= 1024 ** 3;
      const mb = size >= 1024 ** 2;
      const amount = gb ? size / 1024 ** 3 : mb ? size / 1024 ** 2 : size / 1024;
      const digits = gb ? amount.toFixed(1) : String(Math.round(amount));
      const shown = pack && pack.decimalComma ? digits.replace(".", ",") : digits;
      return `${shown} ${t(gb ? "gb" : mb ? "mb" : "kb")}`;
    }

    function filesLabel(count) {
      if (!pack || pack.plural !== "ru") return t(count === 1 ? "fileOne" : "fileMany", { count });
      const mod100 = Math.abs(count) % 100;
      const mod10 = mod100 % 10;
      if (mod100 > 10 && mod100 < 20) return t("fileMany", { count });
      if (mod10 === 1) return t("fileOne", { count });
      if (mod10 >= 2 && mod10 <= 4) return t("fileFew", { count });
      return t("fileMany", { count });
    }

    function areaLabel(area) {
      if (!area) return "";
      if (area.label === "Стерео") return t("stereo");
      if (area.label === "Многоканальный") return t("multichannel");
      const channels = /^(\d+) кан\.$/.exec(area.label || "");
      if (channels) return t("channelCount", { n: channels[1] });
      return area.label || "";
    }

    function status(code) {
      const keys = {
        pending: "statusPending",
        extracting: "statusExtracting",
        encoding: "statusEncoding",
        done: "statusDone",
        error: "statusError",
        skipped: "statusSkipped",
        running: "statusRunning",
      };
      return keys[code] ? t(keys[code]) : (code || "");
    }

    function joinAnd(items) {
      const word = t("andWord");
      if (items.length <= 1) return items[0] || "";
      if (items.length === 2) return `${items[0]} ${word} ${items[1]}`;
      return `${items.slice(0, -1).join(", ")} ${word} ${items[items.length - 1]}`;
    }

    return { locale: lang, t, serverText, formatHz, formatBytes, filesLabel, areaLabel, status, joinAnd };
  }

  function savedLocale() {
    try {
      const saved = JSON.parse(localStorage.getItem("kedr-settings") || "{}");
      return saved.locale;
    } catch (_error) {
      return null;
    }
  }

  function locales() {
    return catalog.locales.slice();
  }

  function ready() {
    return Object.keys(packs).length > 0;
  }

  const api = { load, ensure, negotiate, mount, savedLocale, locales, ready };
  if (typeof window !== "undefined") window.KedrI18n = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;

  if (typeof document !== "undefined" && typeof navigator !== "undefined" && typeof localStorage !== "undefined") {
    const cachedCatalog = readCache(CACHE_CATALOG);
    if (cachedCatalog) rememberCatalog(cachedCatalog);
    const tags = navigator.languages && navigator.languages.length
      ? navigator.languages
      : [navigator.language];
    document.documentElement.lang = negotiate(savedLocale(), tags);
  }
})();
