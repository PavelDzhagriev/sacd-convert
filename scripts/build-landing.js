#!/usr/bin/env node
"use strict";

const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const i18n = require("../docs/landing-i18n.js");

const ROOT = path.join(__dirname, "..");
const DOCS = path.join(ROOT, "docs");
const TEMPLATE = path.join(DOCS, "index.html");
const DEFAULT_LOCALE = "en";
const HTML_KEYS = new Set(["startTitle", "perksTitle", "flowTitle", "flowLead", "safeTitle"]);
const ASSET_VERSION = {
  css: "14",
  i18n: "9",
  js: "4",
};

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function assetPrefix(locale) {
  return locale === "ru" ? "" : "../";
}

function localeHref(fromLocale, toLocale) {
  if (fromLocale === "ru") return toLocale === "ru" ? "./" : `${toLocale}/`;
  return toLocale === "ru" ? "../" : `../${toLocale}/`;
}

function hreflangTags() {
  const links = i18n.LOCALES.map(
    (item) => `  <link rel="alternate" hreflang="${item.html}" href="${i18n.pageUrl(item.id)}">`,
  );
  links.push(`  <link rel="alternate" hreflang="x-default" href="${i18n.pageUrl(DEFAULT_LOCALE)}">`);
  return links.join("\n");
}

function ogLocaleAlternates(locale) {
  return i18n.LOCALES
    .filter((item) => item.id !== locale)
    .map((item) => `  <meta property="og:locale:alternate" content="${item.og}">`)
    .join("\n");
}

function languageMenu(locale) {
  return i18n.LOCALES.map((item) => {
    const current = item.id === locale ? ' aria-current="page"' : "";
    return `          <a class="lang-option" role="option" href="${localeHref(locale, item.id)}" hreflang="${item.html}" lang="${item.html}" data-lang-option="${item.id}"${current}>${item.name}</a>`;
  }).join("\n");
}

function applyTranslations(html, locale) {
  html = html.replace(
    /(<([a-z0-9]+)([^>]*\sdata-i18n="([^"]+)"[^>]*)>)([\s\S]*?)(<\/\2>)/gi,
    (_match, open, _tag, _attrs, key, _inner, close) => {
      const value = i18n.t(locale, key);
      return `${open}${HTML_KEYS.has(key) ? value : escapeHtml(value)}${close}`;
    },
  );
  html = html.replace(
    /(<img\b[^>]*\balt=")([^"]*)("[^>]*\bdata-i18n-alt="([^"]+)"[^>]*>)/gi,
    (_match, start, _alt, end, key) => `${start}${escapeHtml(i18n.t(locale, key))}${end}`,
  );
  html = html.replace(
    /(<img\b[^>]*\bdata-i18n-alt="([^"]+)"[^>]*\balt=")([^"]*)(")/gi,
    (_match, start, key, _alt, end) => `${start}${escapeHtml(i18n.t(locale, key))}${end}`,
  );
  html = html.replace(
    /(<[^>]*\sdata-i18n-aria="([^"]+)"[^>]*>)/gi,
    (tag, _all, key) => tag.replace(/aria-label="[^"]*"/, `aria-label="${escapeHtml(i18n.t(locale, key))}"`),
  );
  return html;
}

function applyHead(html, locale) {
  const info = i18n.localeInfo(locale);
  const title = escapeHtml(i18n.t(locale, "title"));
  const description = escapeHtml(i18n.t(locale, "description"));
  const imageAlt = escapeHtml(i18n.t(locale, "ogImageAlt"));
  const url = i18n.pageUrl(locale);

  html = html.replace(/<html lang="[^"]*">/, `<html lang="${info.html}">`);
  html = html.replace(/<title>[^<]*<\/title>/, `<title>${title}</title>`);
  html = html.replace(
    /<meta name="description" content="[^"]*">/,
    `<meta name="description" content="${description}">`,
  );
  html = html.replace(/<link rel="canonical" href="[^"]*">/, `<link rel="canonical" href="${url}">`);
  html = html.replace(
    /(?:  <link rel="alternate" hreflang="[^"]+" href="[^"]+">\n)+/,
    `${hreflangTags()}\n`,
  );
  html = html.replace(/\n  <meta property="og:locale:alternate" content="[^"]*">/g, "");
  html = html.replace(
    /<meta property="og:locale" content="[^"]*">/,
    `<meta property="og:locale" content="${info.og}">\n${ogLocaleAlternates(locale)}`,
  );
  html = html.replace(/<meta property="og:url" content="[^"]*">/, `<meta property="og:url" content="${url}">`);
  html = html.replace(/<meta property="og:title" content="[^"]*">/, `<meta property="og:title" content="${title}">`);
  html = html.replace(
    /<meta property="og:description" content="[^"]*">/,
    `<meta property="og:description" content="${description}">`,
  );
  html = html.replace(/<meta property="og:image:alt" content="[^"]*">/, `<meta property="og:image:alt" content="${imageAlt}">`);
  html = html.replace(/<meta name="twitter:title" content="[^"]*">/, `<meta name="twitter:title" content="${title}">`);
  html = html.replace(
    /<meta name="twitter:description" content="[^"]*">/,
    `<meta name="twitter:description" content="${description}">`,
  );
  html = html.replace(/<meta name="twitter:image:alt" content="[^"]*">/, `<meta name="twitter:image:alt" content="${imageAlt}">`);
  return html;
}

function structuredData(html, locale) {
  const downloads = [...new Set(
    [...html.matchAll(/href="([^"]+\/releases\/download\/[^"]+)"/g)].map((match) => match[1]),
  )];
  return {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    name: "Kedr",
    alternateName: "Кедр",
    description: i18n.t(locale, "description"),
    url: i18n.pageUrl(locale),
    image: i18n.pageUrl("ru") + "window.png",
    applicationCategory: "MultimediaApplication",
    operatingSystem: "macOS, Windows",
    softwareVersion: downloads[0].match(/\/download\/v([^/]+)\//)[1],
    downloadUrl: downloads,
    featureList: [
      "SACD ISO, DSF, and DFF to FLAC, Opus, AAC, MP3, DSF, and DFF",
      "Multichannel 5.0, 5.1, and 7.1 to FLAC with an explicit channel layout",
      "Seamless (gapless) album conversion",
      "Batch processing and command line",
    ],
    license: "https://opensource.org/license/mit",
    offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
  };
}

function applyStructuredData(html, locale) {
  const json = JSON.stringify(structuredData(html, locale), null, 2).replace(/</g, "\\u003c");
  return html.replace(
    /(<script type="application\/ld\+json">)[\s\S]*?(<\/script>)/,
    (_match, open, close) => `${open}\n${json}\n  ${close}`,
  );
}

function applyAssets(html, locale) {
  const prefix = assetPrefix(locale);
  html = html.replace(/href="(?:\.\.\/)?landing\.css\?v=\d+"/, `href="${prefix}landing.css?v=${ASSET_VERSION.css}"`);
  html = html.replace(/href="(?:\.\.\/)?favicon\.svg"/, `href="${prefix}favicon.svg"`);
  html = html.replace(/href="(?:\.\.\/)?favicon\.ico"/, `href="${prefix}favicon.ico"`);
  html = html.replace(/href="(?:\.\.\/)?apple-touch-icon\.png"/, `href="${prefix}apple-touch-icon.png"`);
  html = html.replace(/src="(?:\.\.\/)?window\.png\?v=3"/, `src="${prefix}window.png?v=3"`);
  html = html.replace(/src="(?:\.\.\/)?spectrum\.png"/, `src="${prefix}spectrum.png"`);
  html = html.replace(/src="(?:\.\.\/)?player\.png"/, `src="${prefix}player.png"`);
  html = html.replace(/src="(?:\.\.\/)?landing-i18n\.js\?v=\d+"/, `src="${prefix}landing-i18n.js?v=${ASSET_VERSION.i18n}"`);
  html = html.replace(/src="(?:\.\.\/)?landing\.js\?v=\d+"/, `src="${prefix}landing.js?v=${ASSET_VERSION.js}"`);
  return html;
}

function applyChrome(html, locale) {
  const info = i18n.localeInfo(locale);
  html = html.replace(
    /<div class="lang-menu" data-lang-menu role="listbox" hidden>[\s\S]*?<\/div>/,
    `<div class="lang-menu" data-lang-menu role="listbox" hidden>\n${languageMenu(locale)}\n        </div>`,
  );
  html = html.replace(
    /<span data-lang-current>[^<]*<\/span>/,
    `<span data-lang-current>${info.name}</span>`,
  );
  html = html.replace(
    /(<button class="lang-btn"[^>]*aria-label=")([^"]*)(")/,
    `$1${escapeHtml(i18n.t(locale, "language"))}$3`,
  );
  return html;
}

function render(template, locale) {
  let html = template;
  html = applyHead(html, locale);
  html = applyTranslations(html, locale);
  html = applyChrome(html, locale);
  html = applyStructuredData(html, locale);
  html = applyAssets(html, locale);
  return html;
}

function pageFile(locale) {
  return locale === "ru" ? TEMPLATE : path.join(DOCS, locale, "index.html");
}

function git(...args) {
  return execFileSync("git", args, { cwd: ROOT, encoding: "utf8" }).trim();
}

function lastModified(file) {
  if (git("status", "--porcelain", "--", file)) return new Date().toISOString().slice(0, 10);
  return git("log", "-1", "--format=%cs", "--", file);
}

function writeSitemap() {
  const alternates = [
    ...i18n.LOCALES.map(
      (item) => `    <xhtml:link rel="alternate" hreflang="${item.html}" href="${i18n.pageUrl(item.id)}"/>`,
    ),
    `    <xhtml:link rel="alternate" hreflang="x-default" href="${i18n.pageUrl(DEFAULT_LOCALE)}"/>`,
  ].join("\n");
  const urls = i18n.LOCALES.map((item) => `  <url>
    <loc>${i18n.pageUrl(item.id)}</loc>
    <lastmod>${lastModified(pageFile(item.id))}</lastmod>
${alternates}
  </url>`).join("\n");
  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:xhtml="http://www.w3.org/1999/xhtml">
${urls}
</urlset>
`;
  fs.writeFileSync(path.join(DOCS, "sitemap.xml"), xml);
}

function main() {
  const template = fs.readFileSync(TEMPLATE, "utf8");
  if (!template.includes('data-i18n="heroTitle"')) {
    throw new Error("docs/index.html must stay the Russian template with data-i18n attributes");
  }
  for (const item of i18n.LOCALES) {
    const html = render(template, item.id);
    const target = pageFile(item.id);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, html);
  }
  writeSitemap();
}

main();
