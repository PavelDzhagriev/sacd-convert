const FORMATS = [
  { value: "flac", label: "FLAC" },
  { value: "mp3", label: "MP3" },
  { value: "opus", label: "Opus" },
  { value: "aac", label: "AAC" },
  { value: "dsf", label: "DSF" },
  { value: "dff", label: "DFF" },
];
const FORMAT_GROUPS = [
  { key: "formatLossless", values: ["flac"] },
  { key: "formatLossy", values: ["mp3", "opus", "aac"] },
  { key: "formatDsd", values: ["dsf", "dff"] },
];
const VARIANT_LEGENDS = { hifi: "variantHifi", phone: "variantPhone", archive: "variantArchiveKind" };
const FORMAT_LABELS = { flac: "FLAC", mp3: "MP3", opus: "Opus", aac: "AAC", dsf: "DSF", dff: "DFF" };
const LOSSY_FORMATS = new Set(["mp3", "opus", "aac"]);
const DSD_FORMATS = new Set(["dsf", "dff"]);
const FLAC_RATE_VALUES = [44100, 88200, 96000, 176400, 352800];
const MULTI_RATE_VALUES = [88200, 176400, 352800];
const LOSSY_RATE_VALUES = [44100, 48000];
const OPUS_RATE_VALUES = [48000];
const PROFILES = [
  {
    id: "hifi",
    labelKey: "listenHifi",
    variants: [
      { id: "hifi-96", labelKey: "variantHifi96", lead: "leadHifi96", format: "flac", rate: 96000, bits: 24, bitrate: 320, lowpass: 40000, compression: 8 },
      { id: "hifi-cd", labelKey: "variantHifiCd", lead: "leadHifiCd", format: "flac", rate: 44100, bits: 16, bitrate: 320, lowpass: 20000, compression: 8 },
    ],
  },
  {
    id: "phone",
    labelKey: "listenPhone",
    variants: [
      { id: "phone-opus", labelKey: "variantOpus", lead: "leadPhoneOpus", format: "opus", rate: 48000, bits: 16, bitrate: 320, lowpass: 20000, compression: 5 },
      { id: "phone-aac", labelKey: "variantAac", lead: "leadPhoneAac", format: "aac", rate: 44100, bits: 16, bitrate: 256, lowpass: 20000, compression: 5 },
    ],
  },
  {
    id: "archive",
    labelKey: "listenArchive",
    variants: [
      { id: "archive", labelKey: "variantArchive", lead: "leadArchive", format: "flac", rate: 352800, bits: 24, bitrate: 320, lowpass: 40000, compression: 8 },
    ],
  },
];
const BIT_VALUES = [24, 16];
const BITRATE_VALUES = [320, 256, 192, 128];
const LOWPASS_VALUES = [20000, 30000, 40000, 50000, 0];
function localeChoices() {
  return KedrI18n.locales().map((item) => ({
    value: item.id,
    label: item.label || item.id.toUpperCase(),
    title: item.name || item.id,
  }));
}

const state = {
  disc: null,
  mode: "stereo",
  selected: new Set(),
  format: "flac",
  rate: 176400,
  bits: 24,
  bitrate: 320,
  lowpass: 40000,
  surround: "side",
  gapless: false,
  locale: "en",
  localePinned: false,
  mp3Encoder: true,
  opusEncoder: true,
  aacEncoder: true,
  order: [],
  tagsTouched: false,
  askedListen: false,
  jobId: null,
  job: null,
  health: null,
  source: null,
  busy: false,
  shelf: null,
  openSpectrum: null,
  now: null,
  seeking: false,
  settingsFolded: false,
  foldJobId: "",
  plexSections: [],
};

let i18n = KedrI18n.mount(state.locale);

function t(key, vars) {
  return i18n.t(key, vars);
}

const $ = (id) => document.getElementById(id);

document.addEventListener("DOMContentLoaded", async () => {
  if (window.kedr) {
    document.body.classList.add("desktop");
    if (window.kedr.platform === "darwin") document.body.classList.add("darwin");
  }
  await KedrI18n.load();
  restoreSettings();
  if (KedrI18n.ready()) {
    try {
      await KedrI18n.ensure(state.locale);
    } catch (_error) {
      /* keep the pack that did load */
    }
    i18n = KedrI18n.mount(state.locale);
    applyLocale();
  }
  bindHelp();
  $("compression").addEventListener("input", () => {
    $("compression-label").textContent = $("compression").value;
    saveSettings();
    refreshEstimate();
  });
  $("pick-file").addEventListener("click", () => pick("iso"));
  $("pick-shelf").addEventListener("click", () => pick("shelf"));
  $("pick-folder").addEventListener("click", () => pick("folder"));
  $("pick-server-folder").addEventListener("click", () => pick("server-folder"));
  $("pick-cover").addEventListener("click", () => pick("image"));
  $("check").addEventListener("click", runCheck);
  $("pause").addEventListener("click", togglePause);
  $("musicbrainz").addEventListener("change", () => {
    saveSettings();
    syncBrainzHint();
  });
  $("gapless").addEventListener("change", () => {
    saveSettings();
    refreshConvert();
  });
  $("server-kind").addEventListener("change", () => {
    saveSettings();
    syncPlexFields();
    refreshConvert();
  });
  $("plex-find-sections").addEventListener("click", findPlexSections);
  for (const id of ["plex-host", "plex-port", "plex-section", "plex-token"]) {
    $(id).addEventListener("change", () => {
      saveSettings();
      refreshConvert();
    });
    $(id).addEventListener("input", () => {
      saveSettings();
      refreshConvert();
    });
  }
  $("musicbrainz").addEventListener("focus", syncBrainzHint);
  $("musicbrainz").addEventListener("blur", syncBrainzHint);
  $("settings-toggle").addEventListener("click", () => {
    state.settingsFolded = !state.settingsFolded;
    applySettingsFold();
  });
  $("open-result").addEventListener("click", revealFolder);
  $("tag-artist").addEventListener("input", () => { state.tagsTouched = true; });
  $("tag-album").addEventListener("input", () => { state.tagsTouched = true; });
  $("read-disc").addEventListener("click", readDisc);
  $("iso-path").addEventListener("keydown", (event) => {
    if (event.key === "Enter") readDisc();
  });
  $("out-path").addEventListener("input", () => {
    refreshPreview();
    refreshConvert();
  });
  $("server-folder").addEventListener("input", () => {
    saveSettings();
    refreshConvert();
  });
  $("server-folder").addEventListener("change", () => {
    saveSettings();
    refreshConvert();
  });
  $("convert").addEventListener("click", startConvert);
  $("cancel").addEventListener("click", cancelJob);
  $("reveal").addEventListener("click", revealFolder);
  $("select-all").addEventListener("change", toggleAll);
  $("player-toggle").addEventListener("click", togglePlayback);
  $("player-prev").addEventListener("click", previousTrack);
  $("player-next").addEventListener("click", nextTrack);
  $("player-volume").addEventListener("input", () => {
    KedrSpectrum.setVolume(Number($("player-volume").value) / 100);
  });
  $("player-volume").addEventListener("change", saveSettings);
  $("player-seek").addEventListener("pointerdown", () => { state.seeking = true; });
  $("player-seek").addEventListener("input", () => {
    state.seeking = true;
    KedrSpectrum.seekTo(Number($("player-seek").value) / 1000);
  });
  $("player-seek").addEventListener("change", () => { state.seeking = false; });
  $("player-seek").addEventListener("pointerup", () => { state.seeking = false; });
  KedrSpectrum.subscribe(showPlayback);
  KedrSpectrum.onEnded(() => nextTrack());
  syncBrainzHint();
  syncPlexFields();
  applySettingsFold();
  loadHealth();
});

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(i18n.serverText(data.error) || t("requestFailed"));
  return data;
}

async function loadHealth() {
  try {
    state.health = await api("/api/health");
    renderHealth(state.health);
  } catch (error) {
    state.health = null;
    $("health").textContent = t("healthUnreachable");
    $("health").className = "health bad";
  }
}

function renderHealth(data) {
  state.mp3Encoder = Boolean(data.mp3);
  state.opusEncoder = Boolean(data.opus);
  state.aacEncoder = data.aac !== false;
  const node = $("health");
  renderChoices();
  if (data.ffmpeg.ok && data.sacd_extract.ok) {
    node.textContent = data.soxr ? t("healthReadySoxr") : t("healthReady");
    node.className = "health";
    return;
  }
  const missing = [];
  if (!data.ffmpeg.ok) missing.push("ffmpeg");
  if (!data.sacd_extract.ok) missing.push("sacd_extract");
  const hint = data.platform === "darwin" ? t("hintMac") : data.platform === "win32" ? t("hintWin") : t("hintOther");
  node.textContent = t("healthMissing", { tools: i18n.joinAnd(missing), hint });
  node.className = "health bad";
}

function renderLocale() {
  fillSegment($("locale"), localeChoices(), state.locale, async (value) => {
    if (value === state.locale) return;
    try {
      await KedrI18n.ensure(value);
    } catch (_error) {
      notice(state.locale === "ru" ? "Не удалось загрузить язык." : "Could not download the language.");
      return;
    }
    state.locale = value;
    state.localePinned = true;
    i18n = KedrI18n.mount(value);
    saveSettings();
    applyLocale();
  });
  $("locale").setAttribute("aria-label", t("language"));
}

function applyLocale() {
  document.documentElement.lang = state.locale;
  document.title = t("title");
  for (const node of document.querySelectorAll("[data-i18n]")) {
    node.textContent = t(node.dataset.i18n);
  }
  for (const node of document.querySelectorAll("[data-i18n-placeholder]")) {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  }
  for (const node of document.querySelectorAll("[data-i18n-aria]")) {
    node.setAttribute("aria-label", t(node.dataset.i18nAria));
  }
  const eyebrow = document.querySelector(".eyebrow");
  if (eyebrow) eyebrow.textContent = t(window.kedr ? "eyebrowDesktop" : "eyebrow");
  renderLocale();
  renderChoices();
  renderDisc();
  if (state.job) renderJob(state.job);
  else renderTracks();
  refreshPreview();
  refreshEstimate();
  refreshConvert();
  if (state.health) renderHealth(state.health);
  else $("health").textContent = t("healthChecking");
  renderPlexSections();
  syncHelpLabels();
  if (helpState.button) showHelp(helpState.button, helpState.pinned);
}

const helpState = { button: null, pinned: false };

function bindHelp() {
  for (const button of document.querySelectorAll("[data-help]")) {
    button.addEventListener("mouseenter", () => showHelp(button, false));
    button.addEventListener("mouseleave", () => {
      if (!helpState.pinned) hideHelp();
    });
    button.addEventListener("focus", () => showHelp(button, false));
    button.addEventListener("blur", () => {
      if (!helpState.pinned) hideHelp();
    });
    button.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (helpState.button === button && helpState.pinned) hideHelp();
      else showHelp(button, true);
    });
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hideHelp();
  });
  document.addEventListener("click", (event) => {
    if (!helpState.pinned) return;
    if (event.target.closest("[data-help]") || event.target.closest("#help-pop")) return;
    hideHelp();
  });
  document.querySelector(".settings-body")?.addEventListener("scroll", () => {
    if (helpState.button) placeHelp(helpState.button);
  });
  window.addEventListener("resize", () => {
    if (helpState.button) placeHelp(helpState.button);
  });
}

function syncHelpLabels() {
  for (const button of document.querySelectorAll("[data-help]")) {
    button.setAttribute("aria-label", t("helpShow"));
  }
}

function showHelp(button, pinned) {
  const pop = $("help-pop");
  if (helpState.button && helpState.button !== button) {
    helpState.button.setAttribute("aria-expanded", "false");
  }
  helpState.button = button;
  helpState.pinned = pinned;
  button.setAttribute("aria-expanded", "true");
  pop.textContent = t(button.dataset.help);
  pop.hidden = false;
  placeHelp(button);
}

function hideHelp() {
  if (helpState.button) helpState.button.setAttribute("aria-expanded", "false");
  helpState.button = null;
  helpState.pinned = false;
  $("help-pop").hidden = true;
}

function placeHelp(button) {
  const pop = $("help-pop");
  const box = button.getBoundingClientRect();
  const width = pop.offsetWidth;
  const height = pop.offsetHeight;
  let left = box.left;
  let top = box.bottom + 6;
  if (left + width > window.innerWidth - 12) left = window.innerWidth - width - 12;
  if (left < 12) left = 12;
  if (top + height > window.innerHeight - 12) top = box.top - height - 6;
  pop.style.left = `${Math.round(left)}px`;
  pop.style.top = `${Math.round(top)}px`;
}

function isLossy(format) {
  return LOSSY_FORMATS.has(format || state.format);
}

function isDsd(format) {
  return DSD_FORMATS.has(format || state.format);
}

function isMultichannel() {
  const area = currentArea();
  return Boolean(area && area.channels > 2);
}

function rateValues() {
  if (state.format === "opus") return OPUS_RATE_VALUES;
  if (state.format === "mp3" || state.format === "aac") return LOSSY_RATE_VALUES;
  if (isMultichannel()) return MULTI_RATE_VALUES;
  return FLAC_RATE_VALUES;
}

function rateChoices() {
  return rateValues().map((value) => ({ value, label: i18n.formatHz(value) }));
}

function surroundChoices() {
  return [
    { value: "side", label: t("surroundSide") },
    { value: "back", label: t("surroundBack") },
  ];
}

function activeVariant() {
  const compression = Number($("compression").value);
  for (const group of PROFILES) {
    for (const variant of group.variants) {
      if (variant.format !== state.format) continue;
      if (isDsd(variant.format)) return { group, variant };
      if (variant.rate !== state.rate || variant.lowpass !== state.lowpass) continue;
      if (variant.format === "flac" && (variant.bits !== state.bits || variant.compression !== compression)) continue;
      if (isLossy(variant.format) && variant.bitrate !== state.bitrate) continue;
      return { group, variant };
    }
  }
  return null;
}

function applyVariant(variant) {
  state.format = variant.format;
  state.rate = variant.rate;
  state.bits = variant.bits;
  state.bitrate = variant.bitrate;
  state.lowpass = variant.lowpass;
  $("compression").value = String(variant.compression);
  $("compression-label").textContent = String(variant.compression);
  renderChoices();
  saveSettings();
  refreshEstimate();
  refreshConvert();
}

function renderChoices() {
  snapRate();
  const active = activeVariant();
  fillSegment($("listen"), PROFILES.map((group) => ({ value: group.id, label: t(group.labelKey) })), active ? active.group.id : "", (value) => {
    const group = PROFILES.find((item) => item.id === value);
    applyVariant(group.variants[0]);
  });
  const variants = active ? active.group.variants : PROFILES[0].variants;
  $("variant-block").hidden = !active || variants.length < 2;
  $("variant-legend").textContent = t(VARIANT_LEGENDS[active ? active.group.id : "hifi"] || "variant");
  fillSegment($("variant"), variants.map((item) => ({ value: item.id, label: t(item.labelKey) })), active ? active.variant.id : "", (value) => {
    const found = PROFILES.flatMap((group) => group.variants).find((item) => item.id === value);
    if (found) applyVariant(found);
  });
  fillFormats();
  fillSegment($("rate"), rateChoices(), state.rate, (value) => {
    state.rate = value;
    snapLowpass();
    renderChoices();
    saveSettings();
    refreshEstimate();
  });
  fillSegment($("bits"), BIT_VALUES.map((value) => ({ value, label: t("bits", { n: value }) })), state.bits, (value) => {
    state.bits = value;
    saveSettings();
    refreshEstimate();
  });
  fillSegment($("bitrate"), BITRATE_VALUES.map((value) => ({ value, label: String(value) })), state.bitrate, (value) => {
    state.bitrate = value;
    saveSettings();
    refreshEstimate();
  });
  fillSegment($("lowpass"), LOWPASS_VALUES.map((value) => ({
    value,
    label: value ? i18n.formatHz(value) : t("off"),
  })), state.lowpass, (value) => {
    state.lowpass = value;
    saveSettings();
  }, (item) => item.value !== 0 && item.value >= state.rate / 2);
  const lossy = isLossy();
  const dsd = isDsd();
  $("rate-block").hidden = dsd;
  $("lowpass-block").hidden = dsd;
  $("bits-block").hidden = lossy || dsd;
  $("compression-block").hidden = lossy || dsd;
  $("bitrate-block").hidden = !lossy;
  const multi = isMultichannel();
  $("surround-block").hidden = dsd || !multi;
  $("gapless-block").hidden = dsd || lossy;
  $("gapless").disabled = dsd || lossy;
  if (dsd || lossy) $("gapless").checked = false;
  if (multi && !dsd) {
    fillSegment($("surround"), surroundChoices(), state.surround, (value) => {
      state.surround = value;
      saveSettings();
      refreshEstimate();
      refreshConvert();
    });
  }
  $("pcm-title").textContent = t("outputTitle");
  const leads = { flac: "leadFlac", mp3: "leadMp3", opus: "leadOpus", aac: "leadAac", dsf: "leadDsf", dff: "leadDff" };
  $("pcm-lead").textContent = active ? t(active.variant.lead) : t(leads[state.format]);
  const blocked = mp3Blocked();
  let encoderHint = "";
  if (state.format === "mp3" && !state.mp3Encoder) encoderHint = t("noLame");
  if (state.format === "opus" && !state.opusEncoder) encoderHint = t("noOpus");
  else if (state.format === "opus") encoderHint = t("opusCover");
  if (state.format === "aac" && !state.aacEncoder) encoderHint = t("noAac");
  if (state.format === "dff") encoderHint = t("dffCover");
  const hint = blocked ? t("mp3Blocked") : encoderHint;
  $("format-hint").textContent = hint;
  $("format-hint").hidden = !hint;
  applySettingsFold();
  refreshConvert();
}

function snapRate() {
  const allowed = rateChoices();
  if (isDsd()) return;
  if (!allowed.some((item) => item.value === state.rate)) {
    state.rate = state.format === "flac" ? 176400 : rateValues()[0];
  }
  snapLowpass();
}

function snapLowpass() {
  if (!state.lowpass || state.lowpass < state.rate / 2) return;
  const fallback = state.format === "flac" ? 40000 : 20000;
  state.lowpass = fallback < state.rate / 2 ? fallback : 0;
}

function mp3Blocked() {
  if (state.shelf && !state.disc) {
    return isLossy() && state.shelf.albums.some((album) => album.channels > 2);
  }
  const area = currentArea();
  return isLossy() && Boolean(area && area.channels > 2);
}

function fillSegment(node, items, current, onPick, disabled) {
  node.replaceChildren();
  for (const item of items) {
    const blocked = disabled ? disabled(item) : false;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = item.label;
    if (item.title) button.title = item.title;
    button.setAttribute("aria-pressed", String(item.value === current));
    button.disabled = blocked;
    button.addEventListener("click", () => onPick(item.value));
    node.append(button);
  }
}

function fillFormats() {
  const node = $("format");
  node.replaceChildren();
  for (const group of FORMAT_GROUPS) {
    const wrap = document.createElement("div");
    wrap.className = "format-group";
    wrap.append(line("p", "format-caption", t(group.key)));
    const row = document.createElement("div");
    row.className = "segment format-row";
    fillSegment(
      row,
      group.values.map((value) => ({ value, label: FORMAT_LABELS[value] })),
      state.format,
      (value) => {
        state.format = value;
        snapRate();
        renderChoices();
        saveSettings();
        refreshEstimate();
        refreshConvert();
      },
    );
    wrap.append(row);
    node.append(wrap);
  }
}

async function pick(kind) {
  try {
    const dialog = kind === "server-folder" ? "folder" : kind;
    const data = window.kedr
      ? await window.kedr.pick(dialog, state.locale)
      : await api("/api/dialog", { kind: dialog, locale: state.locale });
    if (!data || data.cancelled) return;
    if (data.unavailable) {
      notice(i18n.serverText(data.message));
      return;
    }
    if (kind === "iso" || kind === "shelf") {
      $("iso-path").value = data.path;
      await readDisc();
    } else if (kind === "image") {
      $("cover-path").value = data.path;
    } else if (kind === "server-folder") {
      $("server-folder").value = data.path;
      saveSettings();
      refreshConvert();
    } else {
      $("out-path").value = data.path;
      refreshPreview();
      refreshConvert();
      if (!state.askedListen && !activeVariant()) {
        state.askedListen = true;
        notice(t("askListen"), "ok");
      }
    }
  } catch (error) {
    notice(error.message);
  }
}

async function readDisc() {
  notice("");
  const path = $("iso-path").value.trim();
  if (!path) {
    notice(t("needPath"));
    return;
  }
  $("read-disc").disabled = true;
  try {
    const opened = await api("/api/open", requestBody());
    state.job = null;
    state.jobId = null;
    state.openSpectrum = null;
    state.now = null;
    KedrSpectrum.stop();
    if (opened.mode === "shelf") {
      state.shelf = opened;
      state.disc = null;
      state.order = [];
      state.selected = new Set();
      renderDisc();
      renderTracks();
      refreshPreview();
      $("estimate").textContent = i18n.serverText(opened.summary);
      refreshConvert();
      return;
    }
    state.shelf = null;
    state.disc = opened.disc;
    if (state.disc.cover && !$("cover-path").value.trim()) {
      $("cover-path").value = state.disc.cover;
    }
    const stereo = state.disc.areas.find((area) => area.mode === "stereo");
    state.mode = (stereo || state.disc.areas[0]).mode;
    selectAllCurrent();
    state.order = currentArea().tracks.map((track) => track.number);
    state.tagsTouched = false;
    $("tag-artist").value = state.disc.artist || "";
    $("tag-album").value = state.disc.title || "";
    if (!$("out-path").value.trim() && state.disc.suggested_output) {
      $("out-path").value = state.disc.suggested_output;
    }
    renderDisc();
    renderTracks();
    refreshPreview();
    refreshEstimate();
    refreshConvert();
  } catch (error) {
    state.disc = null;
    state.shelf = null;
    renderDisc();
    renderTracks();
    notice(error.message);
  } finally {
    $("read-disc").disabled = state.busy;
  }
}

function renderDisc() {
  const node = $("disc");
  const areas = $("areas");
  node.classList.toggle("empty", !state.disc && !state.shelf);
  node.classList.toggle("with-cover", Boolean(state.disc && state.disc.cover));
  if (state.shelf && !state.disc) {
    node.replaceChildren();
    node.append(line("p", "disc-kicker", t("shelfTitle")));
    node.append(line("p", "disc-title", String(state.shelf.albums.length)));
    node.append(line("p", "disc-copy", shelfSummary()));
    areas.hidden = true;
    return;
  }
  if (!state.disc) {
    node.replaceChildren();
    node.append(line("p", "disc-kicker", t("toc")));
    node.append(line("p", "disc-title", t("discEmptyTitle")));
    node.append(line("p", "disc-copy", t("discEmptyCopy")));
    areas.hidden = true;
    return;
  }
  const disc = state.disc;
  const text = document.createElement("div");
  text.className = "disc-text";
  node.replaceChildren();
  if (disc.cover) node.append(coverImage(disc.cover, true));
  text.append(line("p", "disc-kicker", disc.kind === "iso" ? "SACD ISO" : discLabel(disc)));
  text.append(line("p", "disc-title", disc.title || t("untitled")));
  text.append(line("p", "disc-copy", disc.artist || t("unknownArtist")));
  const meta = [disc.date, disc.catalog, disc.genre].filter(Boolean).join(" · ");
  if (meta) text.append(line("p", "disc-meta", meta));
  node.append(text);

  areas.replaceChildren();
  areas.hidden = disc.areas.length < 2;
  for (const area of disc.areas) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${i18n.areaLabel(area)} · ${area.tracks.length}`;
    button.setAttribute("aria-pressed", String(area.mode === state.mode));
    button.addEventListener("click", () => {
      state.mode = area.mode;
      selectAllCurrent();
      state.order = area.tracks.map((track) => track.number);
      renderDisc();
      renderTracks();
      refreshPreview();
      refreshEstimate();
      renderChoices();
    });
    areas.append(button);
  }
}

function renderTracks(job) {
  const list = $("track-list");
  if ((job && job.albums && job.albums.length) || (state.shelf && !state.disc)) {
    renderAlbums(job);
    paintPlayer();
    return;
  }
  const area = currentArea();
  const meta = $("tracks-meta");
  meta.hidden = false;
  const wrap = $("select-all-wrap");
  list.replaceChildren();
  if (!area) {
    meta.textContent = t("tracksPending");
    wrap.hidden = true;
    paintPlayer();
    return;
  }
  const total = area.tracks.reduce((sum, track) => sum + track.duration_seconds, 0);
  meta.textContent = t("tracksMeta", {
    label: i18n.areaLabel(area),
    count: area.tracks.length,
    time: formatDuration(total),
  });
  wrap.hidden = area.tracks.length < 2 || state.disc.kind !== "iso";
  $("queue-hint").textContent = t("queueHint");
  $("queue-hint").hidden = area.tracks.length < 2;
  if (job && job.status === "running" && job.tracks && job.tracks.length) {
    state.order = job.tracks.map((item) => item.number);
  }
  for (const { track, live } of visibleTracks(area)) {
    const row = document.createElement("li");
    row.className = state.now && state.now.album === 0 && state.now.number === track.number ? "track is-playing" : "track";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = state.selected.has(track.number);
    box.disabled = state.busy || state.disc.kind !== "iso";
    box.addEventListener("change", () => {
      if (box.checked) state.selected.add(track.number);
      else state.selected.delete(track.number);
      syncSelectAll();
      refreshEstimate();
      refreshConvert();
    });
    const number = document.createElement("b");
    number.textContent = String(track.number).padStart(2, "0");
    const title = playTitle(track.title || t("untitled"), 0, track.number);
    const time = document.createElement("span");
    time.className = "time";
    time.textContent = formatDuration(track.duration_seconds);
    const tools = document.createElement("span");
    tools.className = "tools";
    const liveStatus = live?.status || "";
    const movable = !state.busy || liveStatus === "pending" || liveStatus === "extracting";
    if (area.tracks.length > 1 && movable) {
      tools.append(toolButton(t("moveUp"), () => moveTrack(track.number, -1)));
      tools.append(toolButton(t("moveDown"), () => moveTrack(track.number, 1)));
    }
    if (state.busy && (liveStatus === "pending" || liveStatus === "extracting" || liveStatus === "encoding")) {
      tools.append(toolButton(t("skip"), () => skipTrack(track.number)));
    }
    if (!state.busy) tools.append(toolButton(t("previewTrack"), () => startPreview(track.number)));
    const status = document.createElement("span");
    status.className = `state ${liveStatus}`;
    status.textContent = trackStatusText(live, 0, track.number);
    if (live?.error) status.title = i18n.serverText(live.error);
    row.append(box, number, title, time, tools);
    const label = trackLabel(track.number, track.title);
    const thumb = spectrumThumb(0, track.number, label);
    if (thumb) row.append(thumb);
    row.append(status);
    list.append(row);
    if (isSpectrumOpen(0, track.number)) list.append(spectrumPanel(0, track.number, label));
  }
  syncSelectAll();
  paintPlayer();
}

function renderAlbums(job) {
  const list = $("track-list");
  const albums = job && job.albums && job.albums.length ? job.albums : (state.shelf ? state.shelf.albums : []);
  const known = new Map((state.shelf ? state.shelf.albums : []).map((album) => [album.index, album]));
  $("select-all-wrap").hidden = true;
  $("queue-hint").hidden = false;
  $("queue-hint").textContent = t("shelfHint");
  $("tracks-meta").hidden = true;
  list.replaceChildren();
  for (const album of albums) {
    const info = known.get(album.index) || album;
    const row = document.createElement("li");
    row.className = "album";
    if (info.cover) row.append(coverImage(info.cover, false));
    else row.append(document.createElement("span"));
    const title = document.createElement("span");
    title.className = "title";
    const label = info.label || album.label || album.source;
    const artist = info.artist || album.artist || "";
    title.textContent = artist ? `${artist} — ${label}` : label;
    const detail = document.createElement("span");
    detail.className = "time";
    detail.textContent = info.seconds ? i18n.formatBytes(albumBytes(info)) : "";
    const tools = document.createElement("span");
    tools.className = "tools";
    const status = album.status || "";
    if (job && job.status === "running" && (status === "pending" || status === "running")) {
      tools.append(toolButton(t("skipAlbum"), () => skipAlbum(album.index)));
    }
    const mark = document.createElement("span");
    mark.className = `state ${status}`;
    mark.textContent = status ? i18n.status(status) : "";
    if (album.error) mark.title = i18n.serverText(album.error);
    row.append(title, detail, tools, mark);
    list.append(row);
    const live = job && job.album === album.index ? new Map((job.tracks || []).map((item) => [item.number, item])) : new Map();
    for (const song of info.songs || []) {
      const lineItem = document.createElement("li");
      lineItem.className = song.number && state.now && state.now.album === album.index && state.now.number === song.number ? "song is-playing" : "song";
      const number = document.createElement("b");
      number.textContent = String(song.number).padStart(2, "0");
      const name = playTitle(song.title || t("untitled"), album.index, song.number);
      const time = document.createElement("span");
      time.className = "time";
      time.textContent = formatDuration(song.seconds || 0);
      const songTools = document.createElement("span");
      songTools.className = "tools";
      const songState = document.createElement("span");
      const current = live.get(song.number);
      songState.className = `state ${current ? current.status : ""}`;
      songState.textContent = trackStatusText(current, album.index, song.number);
      lineItem.append(number, name, time, songTools);
      const label = trackLabel(song.number, song.title);
      const thumb = spectrumThumb(album.index, song.number, label);
      if (thumb) lineItem.append(thumb);
      lineItem.append(songState);
      list.append(lineItem);
      if (isSpectrumOpen(album.index, song.number)) list.append(spectrumPanel(album.index, song.number, label));
    }
  }
}

function coverImage(path, large) {
  const img = document.createElement("img");
  img.className = large ? "cover" : "cover small";
  img.alt = "";
  img.src = `/api/artwork?path=${encodeURIComponent(path)}`;
  return img;
}

function hasSpectrum(job, album, number) {
  if (!job || !job.spectra) return false;
  return (job.spectra[String(album)] || []).includes(number);
}

function isSpectrumOpen(album, number) {
  return Boolean(state.openSpectrum && state.openSpectrum.album === album && state.openSpectrum.number === number);
}

function syncBrainzHint() {
  const box = $("musicbrainz");
  $("musicbrainz-hint").hidden = !box.checked && document.activeElement !== box;
}

function syncPlexFields() {
  $("plex-fields").hidden = $("server-kind").value !== "plex";
}

async function findPlexSections() {
  const errorNode = $("plex-section-error");
  errorNode.hidden = true;
  errorNode.textContent = "";
  try {
    const data = await api("/api/plex/sections", {
      host: $("plex-host").value.trim(),
      port: Number($("plex-port").value) || 32400,
      token: $("plex-token").value.trim(),
    });
    state.plexSections = Array.isArray(data.sections) ? data.sections : [];
    renderPlexSections();
    if (!state.plexSections.length) {
      errorNode.hidden = false;
      errorNode.textContent = t("plexSectionsEmpty");
    }
  } catch (error) {
    state.plexSections = [];
    renderPlexSections();
    errorNode.hidden = false;
    errorNode.textContent = error.message;
  }
}

function renderPlexSections() {
  const list = $("plex-section-list");
  list.replaceChildren();
  const current = $("plex-section").value.trim();
  for (const item of state.plexSections) {
    const key = String(item.key);
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${item.title} → ${key}`;
    button.setAttribute("aria-pressed", key === current ? "true" : "false");
    button.addEventListener("click", () => {
      $("plex-section").value = key;
      saveSettings();
      renderPlexSections();
    });
    list.append(button);
  }
  list.hidden = state.plexSections.length === 0;
}

function pathTail(value) {
  const parts = String(value || "").split("/").filter(Boolean);
  return parts.length ? parts[parts.length - 1] : "";
}

function cleanPath(value) {
  return String(value || "").trim().replace(/\/+$/, "");
}

function sourceFolder() {
  const raw = cleanPath($("iso-path").value);
  if (!raw) return "";
  if (state.shelf && !state.disc) return raw;
  const cut = raw.lastIndexOf("/");
  return cut > 0 ? raw.slice(0, cut) : "";
}

function saveWarning() {
  const output = cleanPath($("out-path").value);
  const source = sourceFolder();
  if (!output || !source) return "";
  if (output === source || source.startsWith(`${output}/`) || output.startsWith(`${source}/`)) return t("saveInside");
  return "";
}

function serverWarning() {
  const kind = $("server-kind").value;
  if (kind === "plex") {
    const host = $("plex-host").value.trim();
    const token = $("plex-token").value.trim();
    if (!host || !token) return t("plexFieldsMissing");
  }
  if (kind === "roon" && !$("server-folder").value.trim()) return t("roonNeedsFolder");
  return "";
}

function settingsLine() {
  if (isDsd()) {
    return t("settingsLineDsd", {
      format: FORMAT_LABELS[state.format],
      folder: pathTail($("out-path").value) || t("outPlaceholder"),
    });
  }
  const extra = state.format === "flac" ? ` · ${t("bits", { n: state.bits })}` : "";
  const lowpass = state.lowpass ? i18n.formatHz(state.lowpass) : t("off");
  return t("settingsLine", {
    rate: i18n.formatHz(state.rate),
    extra,
    lowpass,
    folder: pathTail($("out-path").value) || t("outPlaceholder"),
  });
}

function noteJobFold(job) {
  if (!job || job.id === state.foldJobId) return;
  state.foldJobId = job.id;
  state.settingsFolded = job.status === "running" || job.status === "done";
}

function applySettingsFold() {
  const folded = Boolean(state.job && state.settingsFolded);
  document.querySelector(".settings").classList.toggle("folded", folded);
  const toggle = $("settings-toggle");
  toggle.hidden = !state.job;
  $("settings-line").textContent = settingsLine();
  $("settings-fold-label").textContent = folded ? t("editSettings") : t("hideSettings");
}

function trackLabel(number, title) {
  return `${String(number).padStart(2, "0")} ${title || t("untitled")}`;
}

function discLabel(disc) {
  const source = String(disc.source || "").toLowerCase();
  return source.endsWith(".dff") ? "DFF" : "DSF";
}

function trackStatusText(live, album, number) {
  if (!live) return "";
  const measuring = state.job && state.job.phase === "measure" && live.status === "done" && !hasSpectrum(state.job, album, number);
  return measuring ? t("statusMeasure") : i18n.status(live.status);
}

function spectrumThumb(album, number, title) {
  if (!hasSpectrum(state.job, album, number) || !window.KedrSpectrum) return null;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "spectrum-thumb";
  button.title = t("spectrumOf", { title });
  button.setAttribute("aria-label", button.title);
  button.setAttribute("aria-pressed", String(isSpectrumOpen(album, number)));
  button.append(KedrSpectrum.thumb(spectrumSrc(album, number), { lowpass: state.lowpass }));
  button.addEventListener("click", () => toggleSpectrum(album, number));
  return button;
}

function spectrumPanel(album, number, title) {
  const item = document.createElement("li");
  item.className = "spectrum-row";
  const caption = document.createElement("p");
  caption.className = "spectrum-caption";
  caption.textContent = title;
  const block = document.createElement("div");
  block.className = "spectrum-block";
  const canvas = document.createElement("canvas");
  const readout = document.createElement("p");
  readout.className = "spectrum-readout";
  block.append(canvas);
  item.append(caption, block, readout);
  const src = spectrumSrc(album, number);
  KedrSpectrum.whenReady(canvas, src, 0, 200, { lowpass: state.lowpass });
  KedrSpectrum.bind(canvas, readout, t("spectrumIdle"), t("spectrumFail"));
  KedrSpectrum.watch(canvas, src);
  return item;
}

function playTitle(text, album, number) {
  if (!hasSpectrum(state.job, album, number)) {
    const node = document.createElement("span");
    node.className = "title";
    node.textContent = text;
    return node;
  }
  const button = document.createElement("button");
  button.type = "button";
  button.className = "title playable";
  button.textContent = text;
  button.addEventListener("click", () => startTrack(album, number));
  return button;
}

function playableTracks() {
  const ready = [];
  if ((state.job && state.job.albums && state.job.albums.length) || (state.shelf && !state.disc)) {
    const albums = state.job && state.job.albums && state.job.albums.length ? state.job.albums : (state.shelf ? state.shelf.albums : []);
    const known = new Map((state.shelf ? state.shelf.albums : []).map((album) => [album.index, album]));
    for (const album of albums) {
      const info = known.get(album.index) || album;
      for (const song of info.songs || []) {
        if (!hasSpectrum(state.job, album.index, song.number)) continue;
        ready.push({ album: album.index, number: song.number, title: trackLabel(song.number, song.title) });
      }
    }
    return ready;
  }
  const area = currentArea();
  if (!area || !state.job) return [];
  for (const { track } of visibleTracks(area)) {
    if (!hasSpectrum(state.job, 0, track.number)) continue;
    ready.push({ album: 0, number: track.number, title: trackLabel(track.number, track.title) });
  }
  return ready;
}

function currentPlayable(list) {
  if (!state.now) return -1;
  return list.findIndex((item) => item.album === state.now.album && item.number === state.now.number);
}

function startTrack(album, number) {
  const item = playableTracks().find((entry) => entry.album === album && entry.number === number);
  if (!item) return;
  state.now = { album, number };
  KedrSpectrum.play(spectrumSrc(album, number), Number($("player-volume").value) / 100);
  const scroller = document.querySelector(".track-scroll");
  const top = scroller ? scroller.scrollTop : 0;
  renderTracks(state.job);
  if (scroller) scroller.scrollTop = top;
}

function togglePlayback() {
  if (KedrSpectrum.toggle()) return;
  const first = playableTracks()[0];
  if (first) startTrack(first.album, first.number);
}

function previousTrack() {
  const list = playableTracks();
  const index = currentPlayable(list);
  if (index < 0) return;
  if (KedrSpectrum.currentTime() > 2 || index === 0) {
    KedrSpectrum.seekTo(0);
    KedrSpectrum.resume();
    return;
  }
  const target = list[index - 1];
  if (target) startTrack(target.album, target.number);
}

function nextTrack() {
  const list = playableTracks();
  const index = currentPlayable(list);
  const target = list[index + 1];
  if (target) startTrack(target.album, target.number);
}

function paintPlayer() {
  const list = playableTracks();
  const bar = $("player");
  bar.hidden = list.length === 0;
  if (!list.length) {
    state.now = null;
    return;
  }
  const index = currentPlayable(list);
  if (index < 0) state.now = null;
  $("player-prev").disabled = index < 0;
  $("player-next").disabled = index < 0 || index >= list.length - 1;
  $("player-title").textContent = index >= 0 ? list[index].title : t("playerEmpty");
}

function showPlayback(info) {
  const icon = $("player-icon");
  icon.innerHTML = info.playing
    ? '<path fill="currentColor" d="M3 2h3.4v12H3zm6.6 0H13v12H9.6z"/>'
    : '<path fill="currentColor" d="M4.2 2.2v11.6L13.6 8z"/>';
  $("player-toggle").setAttribute("aria-label", info.playing ? t("pause") : t("play"));
  $("player-toggle").setAttribute("aria-pressed", String(Boolean(info.playing)));
  if (state.seeking) return;
  $("player-now").textContent = formatDuration(info.current || 0);
  $("player-end").textContent = formatDuration(info.duration || 0);
  if (info.duration > 0) $("player-seek").value = String(Math.round((info.current / info.duration) * 1000));
}

function spectrumSrc(album, number) {
  return `/api/jobs/${state.job.id}/audio/${album}/${number}`;
}

function toggleSpectrum(album, number) {
  state.openSpectrum = isSpectrumOpen(album, number) ? null : { album, number };
  const scroller = document.querySelector(".track-scroll");
  const top = scroller ? scroller.scrollTop : 0;
  renderTracks(state.job);
  if (scroller) scroller.scrollTop = top;
}

function visibleTracks(area) {
  const byNumber = new Map(area.tracks.map((track) => [track.number, track]));
  const liveBy = new Map((state.job?.tracks || []).map((item) => [item.number, item]));
  const numbers = state.order.length ? state.order : area.tracks.map((track) => track.number);
  return numbers
    .map((number) => byNumber.get(number))
    .filter(Boolean)
    .map((track) => ({ track, live: liveBy.get(track.number) || null }));
}

function toolButton(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", onClick);
  return button;
}

function renderJob(job) {
  const progress = $("progress");
  const message = $("job-message");
  const done = $("done");
  state.job = job;
  state.busy = job.status === "running";
  noteJobFold(job);
  progress.hidden = job.status !== "running";
  $("progress-bar").style.width = `${Math.max(0, Math.min(100, job.percent))}%`;
  message.hidden = !job.message;
  message.textContent = i18n.serverText(job.message || "");
  const running = job.status === "running";
  $("cancel").hidden = !running;
  $("pause").hidden = !running;
  $("pause").textContent = job.paused || job.phase === "paused" ? t("resume") : t("pause");
  refreshConvert();
  $("read-disc").disabled = state.busy;
  renderTracks(job);
  applySettingsFold();
  if (job.status === "done") {
    done.hidden = false;
    $("done-text").textContent = t("doneLine", {
      files: i18n.filesLabel(job.files.length),
      dir: pathTail(job.output_dir),
    });
    $("done-text").title = job.output_dir || "";
    done.dataset.path = job.output_dir;
    if (job.library_note) notice(i18n.serverText(job.library_note), libraryNoticeKind(job.library_note));
    else notice("");
  } else if (job.status === "error") {
    done.hidden = true;
    notice(i18n.serverText(job.error || job.message));
  } else if (job.status === "cancelled") {
    done.hidden = true;
    notice(t("stopped"), "ok");
  } else {
    done.hidden = true;
  }
}

async function startConvert() {
  if (!canConvert()) return;
  notice("");
  $("done").hidden = true;
  state.busy = true;
  refreshConvert();
  try {
    const endpoint = state.shelf && !state.disc ? "/api/batch" : "/api/convert";
    const job = await api(endpoint, requestBody());
    state.jobId = job.id;
    watch(job.id);
    renderJob(job);
  } catch (error) {
    state.busy = false;
    refreshConvert();
    notice(error.message);
  }
}

function watch(id) {
  if (state.source) state.source.close();
  const source = new EventSource(`/api/jobs/${id}/events`);
  state.source = source;
  source.onmessage = (event) => {
    const job = JSON.parse(event.data);
    renderJob(job);
    if (job.status !== "running") {
      source.close();
      state.busy = false;
      refreshConvert();
    }
  };
  source.onerror = () => {
    source.close();
    poll(id);
  };
}

async function poll(id) {
  try {
    const job = await api(`/api/jobs/${id}`);
    renderJob(job);
    if (job.status === "running") setTimeout(() => poll(id), 700);
  } catch (error) {
    notice(error.message);
    state.busy = false;
    refreshConvert();
  }
}

async function runCheck() {
  if (state.shelf && !state.disc) {
    if (!$("out-path").value.trim() || !state.shelf.albums.length) return;
    notice("");
    $("check").disabled = true;
    try {
      const report = await api("/api/open", requestBody());
      state.shelf = report;
      renderDisc();
      renderTracks(state.job);
      const lines = [i18n.serverText(report.summary)];
      for (const warning of report.warnings || []) lines.push(i18n.serverText(warning));
      if (state.format !== "flac") lines.push(t(isDsd() ? "gainDsd" : "gainLossy"));
      notice(lines.join(" "), report.warnings && report.warnings.length ? undefined : "ok");
      $("estimate").textContent = i18n.serverText(report.summary);
    } catch (error) {
      notice(error.message);
    } finally {
      refreshConvert();
    }
    return;
  }
  if (!state.disc || !$("out-path").value.trim() || !state.selected.size) return;
  notice("");
  $("check").disabled = true;
  try {
    const report = await api("/api/check", requestBody());
    const lines = [i18n.serverText(report.summary)];
    for (const warning of report.warnings || []) lines.push(i18n.serverText(warning));
    if (report.server_dir) {
      lines.push(i18n.serverText("Проверка, без записи."));
      lines.push(i18n.serverText(`Локальная папка: ${report.album_dir}`));
      lines.push(i18n.serverText(`Папка сервера: ${report.server_dir}`));
      lines.push(i18n.serverText("Файлы:"));
      for (const name of report.server_files || report.files || []) lines.push(name);
    }
    notice(lines.join(" "), report.warnings && report.warnings.length ? undefined : "ok");
    $("estimate").textContent = i18n.serverText(report.summary);
  } catch (error) {
    notice(error.message);
  } finally {
    refreshConvert();
  }
}

async function startPreview(number) {
  if (state.busy) return;
  notice("");
  $("done").hidden = true;
  state.busy = true;
  refreshConvert();
  try {
    const job = await api("/api/preview", requestBody({ tracks: [number] }));
    state.jobId = job.id;
    watch(job.id);
    renderJob(job);
  } catch (error) {
    state.busy = false;
    refreshConvert();
    notice(error.message);
  }
}

async function togglePause() {
  if (!state.jobId || !state.job) return;
  const action = state.job.paused || state.job.phase === "paused" ? "resume" : "pause";
  try {
    const job = await api(`/api/jobs/${state.jobId}/${action}`, {});
    renderJob(job);
  } catch (error) {
    notice(error.message);
  }
}

async function skipAlbum(index) {
  if (!state.jobId) return;
  try {
    const job = await api(`/api/jobs/${state.jobId}/skip-album`, { index });
    renderJob(job);
  } catch (error) {
    notice(error.message);
  }
}

async function skipTrack(number) {
  if (!state.jobId) return;
  try {
    const job = await api(`/api/jobs/${state.jobId}/skip`, { number });
    renderJob(job);
  } catch (error) {
    notice(error.message);
  }
}

async function moveTrack(number, direction) {
  if (state.busy && state.jobId) {
    try {
      const job = await api(`/api/jobs/${state.jobId}/move`, { number, direction });
      renderJob(job);
    } catch (error) {
      notice(error.message);
    }
    return;
  }
  const index = state.order.indexOf(number);
  const target = index + direction;
  if (index < 0 || target < 0 || target >= state.order.length) return;
  const next = state.order.slice();
  const swapped = next[index];
  next[index] = next[target];
  next[target] = swapped;
  state.order = next;
  renderTracks(state.job);
}

function plexPayload() {
  const port = Number($("plex-port").value);
  return {
    enabled: $("server-kind").value === "plex",
    host: $("plex-host").value.trim(),
    port: Number.isInteger(port) && port > 0 ? port : 32400,
    token: $("plex-token").value.trim(),
    section: $("plex-section").value.trim(),
    library: "",
    dry_run: false,
  };
}

function requestBody(extra) {
  const area = currentArea();
  const tracks = state.disc && state.disc.kind === "iso"
    ? state.order.filter((number) => state.selected.has(number))
    : [];
  const body = {
    path: $("iso-path").value.trim(),
    output_dir: $("out-path").value.trim(),
    server_folder: $("server-folder").value.trim(),
    mode: area ? area.mode : state.mode,
    tracks,
    format: state.format,
    rate: state.rate,
    bits: state.bits,
    bitrate: state.bitrate,
    lowpass: state.lowpass,
    compression: Number($("compression").value),
    surround: state.surround,
    gapless: $("gapless").checked,
    cover: $("cover-path").value.trim(),
    musicbrainz: $("musicbrainz").checked,
    profile: (activeVariant() || {}).variant ? activeVariant().variant.id : "",
    server: $("server-kind").value,
    plex: plexPayload(),
  };
  if (state.tagsTouched) {
    body.tags = {
      artist: $("tag-artist").value.trim(),
      album: $("tag-album").value.trim(),
    };
  }
  return Object.assign(body, extra || {});
}

async function cancelJob() {
  if (!state.jobId) return;
  try {
    const job = await api(`/api/jobs/${state.jobId}/cancel`, {});
    renderJob(job);
  } catch (error) {
    notice(error.message);
  }
}

async function revealFolder() {
  const path = $("done").dataset.path;
  if (!path) return;
  try {
    if (window.kedr) {
      await window.kedr.reveal(path);
      return;
    }
    await api("/api/reveal", { path });
  } catch (error) {
    notice(`${error.message} ${path}`);
  }
}

function currentArea() {
  if (!state.disc) return null;
  return state.disc.areas.find((area) => area.mode === state.mode) || state.disc.areas[0];
}

function selectAllCurrent() {
  const area = currentArea();
  state.selected = new Set(area ? area.tracks.map((track) => track.number) : []);
}

function toggleAll() {
  if ($("select-all").checked) selectAllCurrent();
  else state.selected.clear();
  renderTracks();
  refreshEstimate();
  refreshConvert();
}

function syncSelectAll() {
  const area = currentArea();
  if (!area) return;
  $("select-all").checked = area.tracks.every((track) => state.selected.has(track.number));
}

function convertBlock() {
  if (state.busy) return "";
  const output = $("out-path").value.trim();
  if (state.shelf && !state.disc) {
    if (!state.shelf.albums.length) return t("needSource");
    if (!output) return t("needOutput");
  } else if (!state.disc) {
    return t("needSource");
  } else if (!output) {
    return t("needOutput");
  } else if (!state.selected.size) {
    return t("needTracks");
  }
  if (mp3Blocked()) return t("mp3Blocked");
  if ($("server-kind").value === "plex" && isDsd()) return t("plexNeedsPcm");
  if (state.format === "mp3" && !state.mp3Encoder) return t("noLame");
  if (state.format === "opus" && !state.opusEncoder) return t("noOpus");
  if (state.format === "aac" && !state.aacEncoder) return t("noAac");
  return "";
}

function canConvert() {
  return !state.busy && !convertBlock();
}

function refreshConvert() {
  const reason = convertBlock();
  $("convert").textContent = t("convert", { format: FORMAT_LABELS[state.format] || "FLAC" });
  $("convert").disabled = !canConvert();
  $("check").disabled = !canConvert();
  const why = $("convert-why");
  why.hidden = !reason;
  why.textContent = reason;
  const notes = [];
  const saveNote = saveWarning();
  const serverNote = serverWarning();
  if (!reason && saveNote) notes.push(saveNote);
  if (serverNote) notes.push(serverNote);
  const save = $("save-warn");
  save.hidden = !notes.length;
  save.textContent = notes.join(" ");
  $("out-field").classList.toggle("missing", reason === t("needOutput"));
  const settled = Boolean(state.job && state.job.status === "done");
  $("open-result").hidden = !settled;
  $("reveal").hidden = settled;
  $("read-disc").classList.toggle("primary", !settled);
  $("read-disc").classList.toggle("ghost", settled);
  $("check").hidden = settled;
  $("convert").classList.toggle("primary", !settled);
  $("convert").classList.toggle("wide", !settled);
  $("convert").classList.toggle("quiet", settled);
}

function refreshPreview() {
  const output = $("out-path").value.trim().replace(/\/$/, "");
  if (state.shelf && !state.disc) {
    $("preview").textContent = output;
    return;
  }
  const area = currentArea();
  $("preview").textContent = area && output ? `${output}/${area.dirname}` : "";
}

function albumBytes(album) {
  const seconds = Number(album.seconds) || 0;
  const channels = Math.max(1, Number(album.channels) || 2);
  if (seconds <= 0) return Number(album.bytes) || 0;
  if (isDsd()) return seconds * 2822400 / 8 * channels;
  if (isLossy()) return seconds * state.bitrate * 1000 / 8;
  return seconds * state.rate * (state.bits / 8) * channels * 0.62;
}

function shelfSummary() {
  const albums = state.shelf.albums;
  const tracks = albums.reduce((sum, album) => sum + (Number(album.tracks) || 0), 0);
  const bytes = albums.reduce((sum, album) => sum + albumBytes(album), 0);
  const suspicious = (state.shelf.warnings || []).filter((item) => !String(item).startsWith("Свободного места")).length;
  return t("shelfSummary", {
    albums: albums.length,
    tracks,
    size: i18n.formatBytes(bytes),
    suspicious,
  });
}

function refreshEstimate() {
  if (state.shelf && !state.disc) {
    const text = shelfSummary();
    $("estimate").textContent = text;
    const copy = document.querySelector("#disc .disc-copy");
    if (copy) copy.textContent = text;
    $("tracks-meta").hidden = true;
    const rows = document.querySelectorAll("#track-list .time");
    state.shelf.albums.forEach((album, index) => {
      if (rows[index]) rows[index].textContent = i18n.formatBytes(albumBytes(album));
    });
    return;
  }
  const area = currentArea();
  if (!area) {
    $("estimate").textContent = "";
    return;
  }
  const numbers = state.order.length ? state.order : area.tracks.map((track) => track.number);
  const byNumber = new Map(area.tracks.map((track) => [track.number, track]));
  const chosen = numbers.map((number) => byNumber.get(number)).filter((track) => track && state.selected.has(track.number));
  const seconds = chosen.reduce((sum, track) => sum + track.duration_seconds, 0);
  if (!seconds) {
    $("estimate").textContent = "";
    return;
  }
  if (isDsd()) {
    const channels = area.channels || 2;
    const bytes = seconds * 2822400 / 8 * channels;
    $("estimate").textContent = t("estimateDsd", {
      size: i18n.formatBytes(bytes),
      count: chosen.length,
    });
    return;
  }
  if (isLossy()) {
    const bytes = seconds * state.bitrate * 1000 / 8;
    $("estimate").textContent = t(state.format === "mp3" ? "estimateMp3" : "estimateLossy", {
      size: i18n.formatBytes(bytes),
      count: chosen.length,
      bitrate: state.bitrate,
    });
    return;
  }
  const channels = area.channels || 2;
  const bytes = seconds * state.rate * (state.bits / 8) * channels * 0.62;
  $("estimate").textContent = t("estimateFlac", {
    size: i18n.formatBytes(bytes),
    count: chosen.length,
  });
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours) return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  return `${minutes}:${String(secs).padStart(2, "0")}`;
}

function libraryNoticeKind(note) {
  if (note === "200" || note.startsWith("Plex: проверка") || note.startsWith("Папка сервера:")) return "ok";
  return undefined;
}

function notice(text, kind) {
  const node = $("notice");
  node.hidden = !text;
  node.textContent = text || "";
  node.className = kind === "ok" ? "notice ok" : "notice";
}

function line(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function restoreSettings() {
  let saved = {};
  try {
    saved = JSON.parse(localStorage.getItem("kedr-settings") || "{}");
  } catch (_error) {
    saved = {};
  }
  const tags = navigator.languages && navigator.languages.length
    ? navigator.languages
    : [navigator.language];
  state.localePinned = typeof saved.locale === "string" && saved.locale.length > 0;
  state.locale = KedrI18n.negotiate(saved.locale, tags);
  i18n = KedrI18n.mount(state.locale);
  if (FORMATS.some((item) => item.value === saved.format)) state.format = saved.format;
  if (typeof saved.rate === "number") state.rate = saved.rate;
  if (BIT_VALUES.includes(saved.bits)) state.bits = saved.bits;
  if (BITRATE_VALUES.includes(saved.bitrate)) state.bitrate = saved.bitrate;
  if (LOWPASS_VALUES.includes(saved.lowpass)) state.lowpass = saved.lowpass;
  if (saved.surround === "side" || saved.surround === "back") state.surround = saved.surround;
  if (saved.gapless === true) $("gapless").checked = true;
  if (Number.isInteger(saved.compression)) {
    $("compression").value = String(saved.compression);
    $("compression-label").textContent = String(saved.compression);
  }
  if (typeof saved.musicbrainz === "boolean") $("musicbrainz").checked = saved.musicbrainz;
  if (saved.serverKind === "plex" || saved.serverKind === "roon" || saved.serverKind === "none") {
    $("server-kind").value = saved.serverKind;
  } else if (saved.plex === true) {
    $("server-kind").value = "plex";
  }
  if (typeof saved.plexHost === "string" && saved.plexHost) $("plex-host").value = saved.plexHost;
  else if (typeof saved.plexUrl === "string" && saved.plexUrl) $("plex-host").value = hostFromUrl(saved.plexUrl);
  if (typeof saved.plexPort === "number" && saved.plexPort > 0) $("plex-port").value = String(saved.plexPort);
  else if (typeof saved.plexUrl === "string" && saved.plexUrl) $("plex-port").value = portFromUrl(saved.plexUrl);
  if (typeof saved.plexToken === "string") $("plex-token").value = saved.plexToken;
  if (typeof saved.plexSection === "string") $("plex-section").value = saved.plexSection;
  if (typeof saved.serverFolder === "string") $("server-folder").value = saved.serverFolder;
  syncPlexFields();
  if (Number.isFinite(saved.volume)) {
    const volume = Math.max(0, Math.min(100, Math.round(saved.volume)));
    $("player-volume").value = String(volume);
    KedrSpectrum.setVolume(volume / 100);
  }
  snapRate();
}

function hostFromUrl(raw) {
  try {
    return new URL(raw).hostname || "127.0.0.1";
  } catch (_error) {
    return "127.0.0.1";
  }
}

function portFromUrl(raw) {
  try {
    return new URL(raw).port || "32400";
  } catch (_error) {
    return "32400";
  }
}

function saveSettings() {
  const payload = {
    format: state.format,
    rate: state.rate,
    bits: state.bits,
    bitrate: state.bitrate,
    lowpass: state.lowpass,
    compression: Number($("compression").value),
    surround: state.surround,
    gapless: $("gapless").checked,
    musicbrainz: $("musicbrainz").checked,
    serverKind: $("server-kind").value,
    plexHost: $("plex-host").value.trim(),
    plexPort: Number($("plex-port").value) || 32400,
    plexToken: $("plex-token").value,
    plexSection: $("plex-section").value.trim(),
    serverFolder: $("server-folder").value.trim(),
    volume: Number($("player-volume").value),
  };
  if (state.localePinned) payload.locale = state.locale;
  localStorage.setItem("kedr-settings", JSON.stringify(payload));
}
