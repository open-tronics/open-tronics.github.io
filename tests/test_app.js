"use strict";

const assert = require("assert");
const path = require("path");
const fs = require("fs");
const app = require("../assets/app.js");

const catalog = JSON.parse(
  fs.readFileSync(path.join(__dirname, "../data/catalog.json"), "utf8")
);

function check(name, fn) {
  try {
    fn();
    console.log("ok  " + name);
  } catch (err) {
    console.error("FAIL  " + name);
    console.error(err && err.stack ? err.stack : err);
    process.exitCode = 1;
  }
}

check("escapeHtml encodes XSS payloads", () => {
  const raw = `<script>alert(1)</script>&"'`;
  const out = app.escapeHtml(raw);
  assert.ok(!out.includes("<script>"));
  assert.ok(out.includes("&lt;script&gt;"));
  assert.ok(out.includes("&amp;"));
  assert.ok(out.includes("&quot;"));
  assert.ok(out.includes("&#39;"));
});

check("safe URL helpers reject javascript and off-site links", () => {
  assert.strictEqual(app.safeForkUrl("javascript:alert(1)"), null);
  assert.strictEqual(app.safeForkUrl("https://evil.example/open-tronics/a20-tools"), null);
  assert.strictEqual(app.safeForkUrl("https://github.com/antmicro/a20-tools"), null);
  assert.strictEqual(app.safeForkUrl("https://github.com/ComputerfanV1/a20-tools"), null);
  assert.strictEqual(
    app.safeForkUrl("https://github.com/open-tronics/a20-tools"),
    "https://github.com/open-tronics/a20-tools"
  );
  assert.strictEqual(app.safeUpstreamUrl("https://github.com/open-tronics/a20-tools"), null);
  assert.strictEqual(app.safeUpstreamUrl("https://github.com/ComputerfanV1/a20-tools"), null);
  assert.strictEqual(
    app.safeUpstreamUrl("https://github.com/antmicro/a20-tools"),
    "https://github.com/antmicro/a20-tools"
  );
  assert.strictEqual(
    app.safeUpstreamUrl("https://github.com/RemiFM/USB-LiDAR-VL53L9"),
    "https://github.com/RemiFM/USB-LiDAR-VL53L9"
  );
  assert.strictEqual(app.safeHomepage("javascript:alert(1)"), null);
  assert.strictEqual(app.safeHomepage("https://example.com/x"), "https://example.com/x");
});

check("filter, sort and paginate", () => {
  const labels = app.categoryMap(catalog.categories);
  const all = app.filterRepos(catalog.repos, { q: "", category: "", language: "" }, labels);
  assert.strictEqual(all.length, 900);
  const renode = app.filterRepos(catalog.repos, { q: "", category: "renode", language: "" }, labels);
  assert.ok(renode.length > 0);
  assert.ok(renode.every((r) => r.category === "renode"));
  const search = app.filterRepos(catalog.repos, { q: "rowhammer", category: "", language: "" }, labels);
  assert.strictEqual(search.length, 1);
  assert.strictEqual(search[0].name, "rowhammer-tester");
  const missingLang = app.filterRepos(
    catalog.repos,
    { q: "", category: "", language: "__none__" },
    labels
  );
  assert.ok(missingLang.every((r) => !r.language));
  const byName = app.sortRepos(
    [{ name: "b-repo" }, { name: "A-repo" }, { name: "c-repo" }],
    "name-asc"
  );
  assert.deepStrictEqual(
    byName.map((r) => r.name),
    ["A-repo", "b-repo", "c-repo"]
  );
  const byStars = app.sortRepos(
    [
      { name: "a", stargazers_count: 1 },
      { name: "b", stargazers_count: 5 },
    ],
    "stars-desc"
  );
  assert.strictEqual(byStars[0].name, "b");
  const page = app.paginate(catalog.repos, 2, 24);
  assert.strictEqual(page.page, 2);
  assert.strictEqual(page.items.length, 24);
  assert.strictEqual(page.total, 900);
  assert.ok(page.pageCount >= 38);
  const overflow = app.paginate(catalog.repos, 999, 24);
  assert.strictEqual(overflow.page, overflow.pageCount);
});

check("query string roundtrip", () => {
  const state = app.parseQuery("?q=renode&cat=fpga&lang=Python&sort=stars-desc&size=48&page=3");
  assert.deepStrictEqual(state, {
    q: "renode",
    category: "fpga",
    language: "Python",
    sort: "stars-desc",
    pageSize: 48,
    page: 3,
  });
  assert.strictEqual(
    app.toQuery(state),
    "?q=renode&cat=fpga&lang=Python&sort=stars-desc&size=48&page=3"
  );
  const def = app.parseQuery("");
  assert.strictEqual(app.toQuery(def), "");
});

check("catalog JSON still matches UI expectations", () => {
  assert.strictEqual(catalog.owner, "open-tronics");
  assert.strictEqual(catalog.owner_id, 97113402);
  assert.ok(catalog.disclaimer.includes("Open-Tronics"));
  assert.ok(!JSON.stringify(catalog).includes("ComputerfanV1"));
  assert.strictEqual(catalog.repos.length, 900);
  assert.strictEqual(catalog.blockers.length, 2);
  for (const repo of catalog.repos) {
    assert.strictEqual(repo.fork_full_name, "open-tronics/" + repo.name);
    assert.strictEqual(repo.fork_url, "https://github.com/open-tronics/" + repo.name);
    assert.strictEqual(app.safeForkUrl(repo.fork_url), repo.fork_url);
    assert.strictEqual(app.safeUpstreamUrl(repo.fork_url), null);
  }
  const rh = catalog.repos.find((r) => r.name === "rowhammer-tester");
  assert.ok(rh);
  assert.notStrictEqual(rh.category, "video");
  const lidar = catalog.repos.find((r) => r.name === "USB-LiDAR-VL53L9");
  assert.ok(lidar);
  assert.strictEqual(lidar.category, "lidar");
  assert.strictEqual(lidar.upstream_owner, "RemiFM");
  assert.strictEqual(lidar.upstream_url, "https://github.com/RemiFM/USB-LiDAR-VL53L9");
  assert.strictEqual(lidar.fork_url, "https://github.com/open-tronics/USB-LiDAR-VL53L9");
  assert.strictEqual(app.upstreamLinkLabel(lidar), "上游 RemiFM");
  assert.strictEqual(app.upstreamLinkLabel({ upstream_owner: "antmicro" }), "上游 antmicro");
});



check("cover helpers only allow local category illustrations and fall back", () => {
  assert.strictEqual(app.safeCoverSrc("https://openhardware.antmicro.com/photo.webp"), null);
  assert.strictEqual(app.safeCoverSrc("javascript:alert(1)"), null);
  assert.strictEqual(app.safeCoverSrc("../secrets.svg"), null);
  assert.strictEqual(app.safeCoverSrc("./assets/covers/lidar.svg"), "./assets/covers/lidar.svg");
  const lidar = catalog.repos.find((r) => r.name === "USB-LiDAR-VL53L9");
  const resolved = app.resolveCover(lidar);
  assert.strictEqual(resolved.src, "./assets/covers/lidar.svg");
  assert.strictEqual(resolved.fallbackSrc, app.FALLBACK_COVER_SRC);
  const missing = app.resolveCover({ name: "unknown" });
  assert.strictEqual(missing.src, app.FALLBACK_COVER_SRC);
  const unsafe = app.resolveCover({
    category: "hardware",
    cover: { src: "https://evil.example/x.svg", fallback_src: "javascript:alert(1)", alt: "x" },
  });
  assert.strictEqual(unsafe.src, "./assets/covers/hardware.svg");
  assert.strictEqual(unsafe.fallbackSrc, app.FALLBACK_COVER_SRC);
  const fakeImg = {
    attrs: { src: "./assets/covers/hardware.svg", "data-fallback": "./assets/covers/fallback.svg" },
    parentNode: { classList: { added: null, add: function (c) { this.added = c; } } },
    getAttribute: function (k) { return this.attrs[k]; },
    setAttribute: function (k, v) { this.attrs[k] = v; },
  };
  assert.strictEqual(app.applyCoverError(fakeImg), "fallback");
  assert.strictEqual(fakeImg.attrs.src, "./assets/covers/fallback.svg");
  assert.strictEqual(app.applyCoverError(fakeImg), "broken");
  assert.strictEqual(fakeImg.attrs["data-broken"], "true");
  assert.strictEqual(fakeImg.parentNode.classList.added, "is-broken");
  assert.ok(app.nameAccent("cm4-baseboard").hue >= 0);
});

check("visible pages name Open-Tronics and the new site repo", () => {
  const index = fs.readFileSync(path.join(__dirname, "../index.html"), "utf8");
  const missing = fs.readFileSync(path.join(__dirname, "../404.html"), "utf8");
  const readme = fs.readFileSync(path.join(__dirname, "../README.md"), "utf8");
  for (const text of [index, missing]) {
    assert.ok(!text.includes("ComputerfanV1"));
    assert.ok(!text.includes("computerfanv1"));
  }
  for (const text of [index, missing, readme]) {
    assert.ok(!text.includes("computerfanv1.github.io"));
    assert.ok(!text.includes("https://github.com/ComputerfanV1"));
  }
  assert.ok(index.includes("Open-Tronics 的 Fork 目录"));
  assert.ok(!index.includes("这是我的个人公开 fork 目录"));
  assert.ok(!index.includes('class="lede"'));
  assert.ok(index.includes('id="hero-stats"'));
  assert.ok(index.includes("https://github.com/open-tronics"));
  assert.ok(index.includes("https://github.com/open-tronics/open-tronics.github.io"));
  assert.ok(missing.includes("Open-Tronics 的 Fork 目录"));
  assert.ok(readme.includes("https://open-tronics.github.io/"));
  assert.ok(readme.includes("https://github.com/open-tronics/open-tronics.github.io"));
});

check("mobile CSS keeps covers, sticky filters and breakpoints", () => {
  const css = fs.readFileSync(path.join(__dirname, "../assets/style.css"), "utf8");
  assert.ok(css.includes("@media (max-width: 800px)"));
  assert.ok(css.includes("@media (max-width: 560px)"));
  assert.ok(css.includes("aspect-ratio: 16 / 10") || css.includes("aspect-ratio:16/10"));
  assert.ok(css.includes("object-fit: contain") || css.includes("object-fit:contain"));
  assert.ok(css.includes("position: sticky") || css.includes("position:sticky"));
  assert.ok(css.includes("@media (prefers-reduced-motion: reduce)"));
  assert.ok(css.includes("grid-template-columns: 1fr"));
  assert.ok(css.includes("max-height: 46vw") || css.includes("max-height:46vw"));
  assert.ok(css.includes(".card-media.is-broken"));
});

if (!process.exitCode) {
  console.log("All JS tests passed.");
}
