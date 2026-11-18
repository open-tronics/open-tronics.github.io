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
  assert.strictEqual(app.safeForkUrl("https://evil.example/ComputerfanV1/a20-tools"), null);
  assert.strictEqual(app.safeForkUrl("https://github.com/antmicro/a20-tools"), null);
  assert.strictEqual(
    app.safeForkUrl("https://github.com/ComputerfanV1/a20-tools"),
    "https://github.com/ComputerfanV1/a20-tools"
  );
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
  assert.strictEqual(catalog.repos.length, 900);
  assert.strictEqual(catalog.blockers.length, 2);
  const rh = catalog.repos.find((r) => r.name === "rowhammer-tester");
  assert.ok(rh);
  assert.notStrictEqual(rh.category, "video");
  const lidar = catalog.repos.find((r) => r.name === "USB-LiDAR-VL53L9");
  assert.ok(lidar);
  assert.strictEqual(lidar.category, "lidar");
  assert.strictEqual(lidar.upstream_owner, "RemiFM");
  assert.strictEqual(lidar.upstream_url, "https://github.com/RemiFM/USB-LiDAR-VL53L9");
  assert.strictEqual(app.upstreamLinkLabel(lidar), "上游 RemiFM");
  assert.strictEqual(app.upstreamLinkLabel({ upstream_owner: "antmicro" }), "上游 antmicro");
});

if (!process.exitCode) {
  console.log("All JS tests passed.");
}
