#!/usr/bin/env node
"use strict";

// Usage: node scripts/check-landing.js [base-url]
// Production addresses found in the pages are requested from base-url,
// so a local server can be checked before publishing.

const assert = require("assert");
const i18n = require("../docs/landing-i18n.js");

const SITE = new URL(i18n.pageUrl("ru")).origin;
const BASE = (process.argv[2] || SITE).replace(/\/$/, "");

const problems = [];

function check(ok, message) {
  if (!ok) problems.push(message);
  return ok;
}

function sameSet(left, right) {
  try {
    assert.deepStrictEqual(left, right);
    return true;
  } catch (_error) {
    return false;
  }
}

function toBase(url) {
  return url.startsWith(SITE) ? BASE + url.slice(SITE.length) : url;
}

function attributes(tag) {
  return Object.fromEntries([...tag.matchAll(/([\w:-]+)="([^"]*)"/g)].map((match) => [match[1], match[2]]));
}

function tags(html, name) {
  return [...html.matchAll(new RegExp(`<${name}\\b[^>]*>`, "g"))].map((match) => attributes(match[0]));
}

function alternates(links) {
  return Object.fromEntries(
    links.filter((link) => link.rel === "alternate" && link.hreflang).map((link) => [link.hreflang, link.href]),
  );
}

function sitemapEntries(xml) {
  return Object.fromEntries([...xml.matchAll(/<url>([\s\S]*?)<\/url>/g)].map(([, body]) => [
    body.match(/<loc>([^<]+)<\/loc>/)[1],
    {
      lastmod: body.match(/<lastmod>([^<]+)<\/lastmod>/)[1],
      alternates: alternates(tags(body, "xhtml:link")),
    },
  ]));
}

function structuredData(html) {
  const match = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/);
  return match ? JSON.parse(match[1]) : {};
}

async function readPage(locale) {
  const url = i18n.pageUrl(locale.id);
  const response = await fetch(toBase(url));
  const html = await response.text();
  const links = tags(html, "link");
  const meta = tags(html, "meta");
  const metaContent = (key) => (meta.find((item) => item.name === key || item.property === key) || {}).content;
  return {
    url,
    locale,
    status: response.status,
    lang: (tags(html, "html")[0] || {}).lang,
    title: (html.match(/<title>([^<]*)<\/title>/) || [])[1],
    description: metaContent("description"),
    robots: metaContent("robots") || "",
    openGraph: ["og:title", "og:description", "og:image"].map(metaContent),
    canonical: links.filter((link) => link.rel === "canonical").map((link) => link.href),
    alternates: alternates(links),
    h1: tags(html, "h1").length,
    images: tags(html, "img"),
    anchors: tags(html, "a").map((link) => link.href),
    app: structuredData(html),
  };
}

function checkPage(page, expected, sitemap) {
  const name = page.locale.id;
  const canonical = check(sameSet(page.canonical, [page.url]), `${name}: canonical ${page.canonical}`);
  const hreflang = check(sameSet(page.alternates, expected), `${name}: hreflang differs from the full set`);
  const entry = sitemap[page.url];
  check(page.status === 200, `${name}: HTTP ${page.status}`);
  check(page.lang === page.locale.html, `${name}: lang ${page.lang}`);
  check(page.title && page.description, `${name}: empty title or description`);
  check(!page.robots.includes("noindex"), `${name}: noindex`);
  check(page.openGraph.every(Boolean), `${name}: missing Open Graph tags`);
  check(page.h1 === 1, `${name}: ${page.h1} h1 tags`);
  check(page.images.every((image) => image.width && image.height), `${name}: image without width/height`);
  check(page.app["@type"] === "SoftwareApplication", `${name}: no SoftwareApplication JSON-LD`);
  check(entry && sameSet(entry.alternates, page.alternates), `${name}: sitemap hreflang differs from <head>`);
  check(entry && new Date(entry.lastmod) <= new Date(), `${name}: lastmod is missing or in the future`);
  for (const locale of i18n.LOCALES) {
    const target = i18n.pageUrl(locale.id);
    check(
      page.anchors.some((href) => href && !href.startsWith("#") && new URL(href, page.url).href === target),
      `${name}: no link to ${locale.id}`,
    );
  }
  return {
    lang: page.lang,
    status: page.status,
    canonical: canonical ? "ok" : "FAIL",
    hreflang: hreflang ? `ok (${Object.keys(page.alternates).length})` : "FAIL",
    h1: page.h1,
    lastmod: entry && entry.lastmod,
    title: page.title,
  };
}

async function checkLinks(pages) {
  const urls = new Set(pages.flatMap((page) => [
    ...page.anchors.filter((href) => href && !href.startsWith("#")).map((href) => new URL(href, page.url).href),
    ...page.images.map((image) => new URL(image.src, page.url).href),
    ...(page.app.downloadUrl || []),
    page.openGraph[2],
  ].filter(Boolean)));
  await Promise.all([...urls].map(async (url) => {
    const response = await fetch(toBase(url), { method: "HEAD" });
    check(response.ok, `link ${url}: HTTP ${response.status}`);
  }));
  return urls.size;
}

async function main() {
  const expected = Object.fromEntries(i18n.LOCALES.map((locale) => [locale.html, i18n.pageUrl(locale.id)]));
  expected["x-default"] = i18n.pageUrl("en");

  const robots = await fetch(`${BASE}/robots.txt`);
  const robotsText = await robots.text();
  check(robots.status === 200, `robots.txt: HTTP ${robots.status}`);
  check(!/^Disallow:\s*\S/im.test(robotsText), "robots.txt: has Disallow");
  check(robotsText.includes(`Sitemap: ${SITE}/sitemap.xml`), "robots.txt: no Sitemap line");

  const sitemapResponse = await fetch(`${BASE}/sitemap.xml`);
  check(sitemapResponse.status === 200, `sitemap.xml: HTTP ${sitemapResponse.status}`);
  const sitemap = sitemapEntries(await sitemapResponse.text());
  check(
    sameSet(Object.keys(sitemap).sort(), i18n.LOCALES.map((locale) => i18n.pageUrl(locale.id)).sort()),
    "sitemap.xml: page list differs from the site languages",
  );

  const pages = await Promise.all(i18n.LOCALES.map(readPage));
  console.table(pages.map((page) => checkPage(page, expected, sitemap)));
  for (const field of ["title", "description"]) {
    check(new Set(pages.map((page) => page[field])).size === pages.length, `duplicate ${field}`);
  }
  console.log(`Links checked: ${await checkLinks(pages)}`);

  if (problems.length) {
    console.error(problems.join("\n"));
    process.exitCode = 1;
  } else {
    console.log("All checks passed");
  }
}

main();
