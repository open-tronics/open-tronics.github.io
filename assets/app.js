(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.CatalogApp = api;
    if (typeof document !== "undefined") {
      document.addEventListener("DOMContentLoaded", function () {
        api.mount({
          dataUrl: "./data/catalog.json",
          document: document,
          location: window.location,
          history: window.history,
        });
      });
    }
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var PAGE_SIZES = [24, 48, 96];
  var SORTS = ["name-asc", "name-desc", "updated-desc", "stars-desc"];
  var FORK_URL_RE = /^https:\/\/github\.com\/open-tronics\/[A-Za-z0-9._-]+$/;
  var UPSTREAM_URL_RE = /^https:\/\/github\.com\/[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\/[A-Za-z0-9._-]+$/;
  var HOME_URL_RE = /^https?:\/\/[^\s]+$/i;

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function text(el, value) {
    el.textContent = value == null ? "" : String(value);
  }

  function safeForkUrl(url) {
    return typeof url === "string" && FORK_URL_RE.test(url) ? url : null;
  }

  function safeUpstreamUrl(url) {
    if (typeof url !== "string" || !UPSTREAM_URL_RE.test(url)) return null;
    if (/^https:\/\/github\.com\/(?:open-tronics|computerfanv1)\//i.test(url)) return null;
    return url;
  }

  function upstreamLinkLabel(repo) {
    var owner = (repo && repo.upstream_owner) || "";
    if (owner) return "上游 " + owner;
    var full = (repo && repo.upstream_full_name) || "";
    if (full.indexOf("/") !== -1) return "上游 " + full.split("/")[0];
    return "上游仓库";
  }

  function safeHomepage(url) {
    if (typeof url !== "string" || !HOME_URL_RE.test(url)) return null;
    var lower = url.toLowerCase();
    if (lower.indexOf("javascript:") === 0 || lower.indexOf("data:") === 0) return null;
    return url;
  }

  var COVER_SRC_RE = /^\.\/assets\/covers\/[a-z0-9-]+\.svg$/;
  var FALLBACK_COVER_SRC = "./assets/covers/fallback.svg";

  function safeCoverSrc(url) {
    return typeof url === "string" && COVER_SRC_RE.test(url) ? url : null;
  }

  function categoryCoverSrc(category) {
    if (typeof category === "string" && /^[a-z0-9-]+$/.test(category)) {
      var src = safeCoverSrc("./assets/covers/" + category + ".svg");
      if (src) return src;
    }
    return FALLBACK_COVER_SRC;
  }

  function resolveCover(repo) {
    var cover = (repo && repo.cover) || {};
    var src = safeCoverSrc(cover.src) || categoryCoverSrc(repo && repo.category);
    var fallback = safeCoverSrc(cover.fallback_src) || FALLBACK_COVER_SRC;
    var alt = typeof cover.alt === "string" ? cover.alt : "";
    return {
      src: src,
      fallbackSrc: fallback,
      alt: alt,
      kind: cover.kind || "category",
    };
  }

  function applyCoverError(img) {
    if (!img) return "missing";
    var fallback = safeCoverSrc(img.getAttribute("data-fallback")) || FALLBACK_COVER_SRC;
    var current = img.getAttribute("src");
    if (current !== fallback) {
      img.setAttribute("src", fallback);
      return "fallback";
    }
    img.setAttribute("data-broken", "true");
    if (img.parentNode && img.parentNode.classList) {
      img.parentNode.classList.add("is-broken");
    }
    return "broken";
  }

  function nameAccent(name) {
    var value = String(name || "");
    var hash = 0;
    for (var i = 0; i < value.length; i++) {
      hash = (hash * 33 + value.charCodeAt(i)) % 360;
    }
    return {
      hue: hash,
      x: 22 + (hash % 56),
      y: 18 + ((hash * 7) % 54),
    };
  }

  function parseQuery(search) {
    var params = new URLSearchParams(search || "");
    var pageSize = parseInt(params.get("size") || "24", 10);
    if (PAGE_SIZES.indexOf(pageSize) === -1) pageSize = 24;
    var page = parseInt(params.get("page") || "1", 10);
    if (!isFinite(page) || page < 1) page = 1;
    var sort = params.get("sort") || "name-asc";
    if (SORTS.indexOf(sort) === -1) sort = "name-asc";
    return {
      q: params.get("q") || "",
      category: params.get("cat") || "",
      language: params.get("lang") || "",
      sort: sort,
      pageSize: pageSize,
      page: page,
    };
  }

  function toQuery(state) {
    var params = new URLSearchParams();
    if (state.q) params.set("q", state.q);
    if (state.category) params.set("cat", state.category);
    if (state.language) params.set("lang", state.language);
    if (state.sort && state.sort !== "name-asc") params.set("sort", state.sort);
    if (state.pageSize && state.pageSize !== 24) params.set("size", String(state.pageSize));
    if (state.page && state.page > 1) params.set("page", String(state.page));
    var s = params.toString();
    return s ? "?" + s : "";
  }

  function haystack(repo) {
    var parts = [
      repo.name,
      repo.fork_full_name,
      repo.upstream_full_name,
      repo.upstream_owner,
      repo.description,
      repo.language,
      repo.category,
      (repo.tags || []).join(" "),
      (repo.topics || []).join(" "),
    ];
    return parts.join(" ").toLowerCase();
  }

  function filterRepos(repos, state, categoryLabels) {
    var q = (state.q || "").trim().toLowerCase();
    return (repos || []).filter(function (repo) {
      if (state.category && repo.category !== state.category) return false;
      if (state.language === "__none__") {
        if (repo.language) return false;
      } else if (state.language && repo.language !== state.language) {
        return false;
      }
      if (!q) return true;
      var label = categoryLabels && categoryLabels[repo.category];
      return haystack(repo).indexOf(q) !== -1 || (label && label.toLowerCase().indexOf(q) !== -1);
    });
  }

  function sortRepos(repos, sort) {
    var copy = repos.slice();
    copy.sort(function (a, b) {
      if (sort === "name-desc") {
        return b.name.toLowerCase().localeCompare(a.name.toLowerCase(), "en");
      }
      if (sort === "stars-desc") {
        return (b.stargazers_count || 0) - (a.stargazers_count || 0) || a.name.localeCompare(b.name, "en");
      }
      if (sort === "updated-desc") {
        var ba = b.upstream_pushed_at || b.upstream_updated_at || "";
        var aa = a.upstream_pushed_at || a.upstream_updated_at || "";
        return ba < aa ? -1 : ba > aa ? 1 : a.name.localeCompare(b.name, "en");
      }
      return a.name.toLowerCase().localeCompare(b.name.toLowerCase(), "en");
    });
    return copy;
  }

  function paginate(items, page, pageSize) {
    var total = items.length;
    var pageCount = Math.max(1, Math.ceil(total / pageSize) || 1);
    var safePage = Math.min(Math.max(1, page || 1), pageCount);
    var start = (safePage - 1) * pageSize;
    return {
      page: safePage,
      pageCount: pageCount,
      pageSize: pageSize,
      total: total,
      items: items.slice(start, start + pageSize),
    };
  }

  function formatBeijing(iso) {
    if (!iso) return "";
    var date = new Date(iso);
    if (isNaN(date.getTime())) return "";
    var fmt = new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
    return fmt.format(date).replace(/\//g, "-") + " 北京时间";
  }

  function uniqueLanguages(repos) {
    var set = {};
    var missing = 0;
    (repos || []).forEach(function (repo) {
      if (repo.language) set[repo.language] = true;
      else missing += 1;
    });
    var names = Object.keys(set).sort(function (a, b) {
      return a.toLowerCase().localeCompare(b.toLowerCase(), "en");
    });
    return { names: names, missing: missing };
  }

  function categoryMap(categories) {
    var map = {};
    (categories || []).forEach(function (c) {
      map[c.id] = c.label;
    });
    return map;
  }

  function createEl(doc, tag, className) {
    var el = doc.createElement(tag);
    if (className) el.className = className;
    return el;
  }

  function renderHero(doc, catalog) {
    var box = doc.getElementById("hero-stats");
    if (!box) return;
    box.innerHTML = "";
    function pill(label, extra) {
      var span = createEl(doc, "span", "stat-pill" + (extra ? " " + extra : ""));
      text(span, label);
      box.appendChild(span);
    }
    pill("已 fork " + catalog.stats.forked + " 个");
    if (catalog.stats.antmicro_forked != null) {
      pill("antmicro " + catalog.stats.antmicro_forked);
    }
    if (catalog.stats.curated_forked) {
      pill("其他上游 " + catalog.stats.curated_forked);
    }
    pill("无法 fork " + catalog.stats.blockers + " 个", "warn");
  }

  function renderCategories(doc, catalog, state, onChange) {
    var row = doc.getElementById("category-filters");
    if (!row) return;
    row.innerHTML = "";
    var all = createEl(doc, "button", "chip");
    all.type = "button";
    all.setAttribute("role", "tab");
    all.setAttribute("aria-pressed", state.category ? "false" : "true");
    if (!state.category) all.classList.add("is-active");
    text(all, "全部分类");
    var allCount = createEl(doc, "span", "count");
    text(allCount, String(catalog.stats.forked));
    all.appendChild(allCount);
    all.addEventListener("click", function () {
      onChange({ category: "", page: 1 });
    });
    row.appendChild(all);
    (catalog.categories || []).forEach(function (cat) {
      var count = (catalog.stats.categories && catalog.stats.categories[cat.id]) || 0;
      if (!count) return;
      var btn = createEl(doc, "button", "chip");
      btn.type = "button";
      btn.setAttribute("role", "tab");
      var active = state.category === cat.id;
      btn.setAttribute("aria-pressed", active ? "true" : "false");
      if (active) btn.classList.add("is-active");
      text(btn, cat.label);
      var c = createEl(doc, "span", "count");
      text(c, String(count));
      btn.appendChild(c);
      btn.addEventListener("click", function () {
        onChange({ category: active ? "" : cat.id, page: 1 });
      });
      row.appendChild(btn);
    });
  }

  function renderLanguages(doc, repos, state) {
    var select = doc.getElementById("language");
    if (!select) return;
    var current = state.language;
    var langs = uniqueLanguages(repos);
    select.innerHTML = "";
    var all = doc.createElement("option");
    all.value = "";
    text(all, "全部语言");
    select.appendChild(all);
    langs.names.forEach(function (name) {
      var opt = doc.createElement("option");
      opt.value = name;
      text(opt, name);
      select.appendChild(opt);
    });
    if (langs.missing) {
      var missing = doc.createElement("option");
      missing.value = "__none__";
      text(missing, "未标注（" + langs.missing + "）");
      select.appendChild(missing);
    }
    select.value = current;
    if (select.value !== current) select.value = "";
  }

  function renderCard(doc, repo, labels) {
    var card = createEl(doc, "article", "card");
    card.setAttribute("data-category", repo.category || "tools");
    var accent = nameAccent(repo.name);
    card.style.setProperty("--accent-hue", String(accent.hue));
    card.style.setProperty("--media-x", accent.x + "%");
    card.style.setProperty("--media-y", accent.y + "%");

    var media = createEl(doc, "div", "card-media");
    var cover = resolveCover(repo);
    var img = doc.createElement("img");
    img.className = "card-cover";
    img.src = cover.src;
    img.alt = cover.alt;
    img.width = 640;
    img.height = 360;
    img.loading = "lazy";
    img.decoding = "async";
    img.setAttribute("data-fallback", cover.fallbackSrc);
    img.addEventListener("error", function () {
      applyCoverError(img);
    });
    media.appendChild(img);
    var mediaLabel = createEl(doc, "span", "card-media-label");
    text(mediaLabel, labels[repo.category] || repo.category || "");
    media.appendChild(mediaLabel);
    card.appendChild(media);

    var body = createEl(doc, "div", "card-body");
    var title = createEl(doc, "h2", "card-name");
    text(title, repo.name);
    body.appendChild(title);

    var meta = createEl(doc, "div", "meta-row");
    var cat = createEl(doc, "span", "badge");
    text(cat, labels[repo.category] || repo.category);
    meta.appendChild(cat);
    if (repo.language) {
      var lang = createEl(doc, "span", "badge lang");
      text(lang, "上游语言 " + repo.language);
      meta.appendChild(lang);
    } else {
      var noLang = createEl(doc, "span", "badge muted");
      text(noLang, "上游未标注语言");
      meta.appendChild(noLang);
    }
    if (repo.archived) {
      var arch = createEl(doc, "span", "badge muted");
      text(arch, "上游已归档");
      meta.appendChild(arch);
    }
    if (repo.upstream_is_fork) {
      var uf = createEl(doc, "span", "badge muted");
      text(uf, "上游本身也是 fork");
      meta.appendChild(uf);
    }
    if (repo.stargazers_count) {
      var stars = createEl(doc, "span", "badge muted");
      text(stars, "上游 ★ " + repo.stargazers_count);
      meta.appendChild(stars);
    }
    body.appendChild(meta);

    var desc = createEl(doc, "p", "card-desc" + (repo.description_missing ? " missing" : ""));
    text(desc, repo.description_missing ? "暂无简介" : repo.description);
    body.appendChild(desc);

    var extraTags = (repo.tags || []).filter(function (t) {
      return t && t !== repo.category;
    });
    if (extraTags.length) {
      var tagRow = createEl(doc, "div", "tag-row");
      extraTags.forEach(function (t) {
        var tag = createEl(doc, "span", "tag");
        text(tag, labels[t] || t);
        tagRow.appendChild(tag);
      });
      body.appendChild(tagRow);
    }

    var links = createEl(doc, "div", "card-links");
    var forkUrl = safeForkUrl(repo.fork_url);
    var upUrl = safeUpstreamUrl(repo.upstream_url);
    if (forkUrl) {
      var fork = doc.createElement("a");
      fork.href = forkUrl;
      fork.rel = "noopener noreferrer";
      fork.target = "_blank";
      text(fork, "我的 Fork");
      links.appendChild(fork);
    }
    if (upUrl) {
      var up = doc.createElement("a");
      up.href = upUrl;
      up.rel = "noopener noreferrer";
      up.target = "_blank";
      text(up, upstreamLinkLabel(repo));
      links.appendChild(up);
    }
    var home = safeHomepage(repo.homepage);
    if (home) {
      var hp = doc.createElement("a");
      hp.href = home;
      hp.rel = "noopener noreferrer";
      hp.target = "_blank";
      text(hp, "主页");
      links.appendChild(hp);
    }
    body.appendChild(links);
    card.appendChild(body);
    return card;
  }

  function renderGrid(doc, pageObj, labels) {
    var grid = doc.getElementById("card-grid");
    if (!grid) return;
    grid.innerHTML = "";
    if (!pageObj.items.length) {
      var empty = createEl(doc, "p", "empty");
      text(empty, "没有符合当前筛选的仓库。");
      grid.appendChild(empty);
      return;
    }
    pageObj.items.forEach(function (repo) {
      grid.appendChild(renderCard(doc, repo, labels));
    });
  }

  function renderPagination(doc, pageObj, onPage) {
    var nav = doc.getElementById("pagination");
    if (!nav) return;
    nav.innerHTML = "";
    if (pageObj.pageCount <= 1) return;

    function addBtn(label, page, opts) {
      var btn = createEl(doc, "button", "page-btn");
      btn.type = "button";
      text(btn, label);
      if (opts && opts.current) btn.setAttribute("aria-current", "page");
      if (opts && opts.disabled) btn.disabled = true;
      else {
        btn.addEventListener("click", function () {
          onPage(page);
        });
      }
      nav.appendChild(btn);
    }

    addBtn("上一页", pageObj.page - 1, { disabled: pageObj.page <= 1 });
    var pages = visiblePages(pageObj.page, pageObj.pageCount);
    pages.forEach(function (item) {
      if (item === "…") {
        var ell = createEl(doc, "span", "page-btn");
        ell.setAttribute("aria-hidden", "true");
        text(ell, "…");
        nav.appendChild(ell);
      } else {
        addBtn(String(item), item, { current: item === pageObj.page });
      }
    });
    addBtn("下一页", pageObj.page + 1, { disabled: pageObj.page >= pageObj.pageCount });
  }

  function visiblePages(current, total) {
    if (total <= 9) {
      var all = [];
      for (var i = 1; i <= total; i++) all.push(i);
      return all;
    }
    var set = { 1: true, 2: true, [total]: true, [total - 1]: true };
    for (var n = current - 1; n <= current + 1; n++) {
      if (n >= 1 && n <= total) set[n] = true;
    }
    var list = Object.keys(set)
      .map(Number)
      .sort(function (a, b) {
        return a - b;
      });
    var out = [];
    list.forEach(function (p, idx) {
      if (idx && p - list[idx - 1] > 1) out.push("…");
      out.push(p);
    });
    return out;
  }

  function renderBlockers(doc, blockers, labels) {
    var section = doc.getElementById("blockers");
    var list = doc.getElementById("blocker-list");
    if (!section || !list) return;
    list.innerHTML = "";
    if (!blockers || !blockers.length) {
      section.hidden = true;
      return;
    }
    section.hidden = false;
    blockers.forEach(function (repo) {
      var card = createEl(doc, "article", "blocker-card");
      var h = createEl(doc, "h3");
      text(h, repo.name);
      card.appendChild(h);
      var reason = createEl(doc, "p");
      text(reason, repo.reason || "上游仓库为空，GitHub 不允许 fork");
      card.appendChild(reason);
      if (labels[repo.category]) {
        var cat = createEl(doc, "p");
        text(cat, "参考分类：" + labels[repo.category]);
        card.appendChild(cat);
      }
      var upUrl = safeUpstreamUrl(repo.upstream_url);
      if (upUrl) {
        var link = doc.createElement("a");
        link.href = upUrl;
        link.rel = "noopener noreferrer";
        link.target = "_blank";
        text(link, "查看上游 " + (repo.upstream_full_name || repo.name));
        card.appendChild(link);
      }
      list.appendChild(card);
    });
  }

  function renderSummary(doc, pageObj, state, labels) {
    var el = doc.getElementById("result-summary");
    if (!el) return;
    var bits = ["共 " + pageObj.total + " 个结果"];
    if (state.q) bits.push("搜索「" + state.q + "」");
    if (state.category) bits.push(labels[state.category] || state.category);
    if (state.language === "__none__") bits.push("未标注语言");
    else if (state.language) bits.push("上游语言 " + state.language);
    bits.push("第 " + pageObj.page + " / " + pageObj.pageCount + " 页");
    text(el, bits.join(" · "));
  }

  function applyStateToForm(doc, state) {
    var search = doc.getElementById("search");
    var sort = doc.getElementById("sort");
    var pageSize = doc.getElementById("page-size");
    var language = doc.getElementById("language");
    if (search && search.value !== state.q) search.value = state.q;
    if (sort) sort.value = state.sort;
    if (pageSize) pageSize.value = String(state.pageSize);
    if (language) language.value = state.language;
  }

  function mount(options) {
    var doc = options.document;
    var loc = options.location;
    var history = options.history;
    var status = doc.getElementById("status");

    function showError(message) {
      if (!status) return;
      status.hidden = false;
      text(status, message);
    }

    return fetch(options.dataUrl)
      .then(function (res) {
        if (!res.ok) throw new Error("无法读取目录数据（HTTP " + res.status + "）");
        return res.json();
      })
      .then(function (catalog) {
        if (!catalog || !Array.isArray(catalog.repos)) {
          throw new Error("目录数据格式不正确");
        }
        var labels = categoryMap(catalog.categories);
        var generated = doc.getElementById("generated-at");
        if (generated) {
          text(
            generated,
            catalog.generated_at
              ? "数据生成于 " + formatBeijing(catalog.generated_at)
              : ""
          );
        }
        renderHero(doc, catalog);
        renderBlockers(doc, catalog.blockers || [], labels);
        renderLanguages(doc, catalog.repos, parseQuery(loc.search));

        var debounceTimer = null;
        var state = parseQuery(loc.search);
        applyStateToForm(doc, state);

        function redraw(next, push) {
          state = Object.assign({}, state, next || {});
          var filtered = sortRepos(filterRepos(catalog.repos, state, labels), state.sort);
          var pageObj = paginate(filtered, state.page, state.pageSize);
          state.page = pageObj.page;
          renderCategories(doc, catalog, state, function (patch) {
            redraw(patch, true);
          });
          renderGrid(doc, pageObj, labels);
          renderPagination(doc, pageObj, function (page) {
            redraw({ page: page }, true);
            var results = doc.getElementById("results");
            if (results && results.scrollIntoView) results.scrollIntoView({ block: "start" });
          });
          renderSummary(doc, pageObj, state, labels);
          applyStateToForm(doc, state);
          if (push && history && history.pushState) {
            history.pushState(state, "", toQuery(state) || loc.pathname);
          }
        }

        redraw({}, false);

        var search = doc.getElementById("search");
        if (search) {
          search.addEventListener("input", function (event) {
            var value = event.target.value;
            clearTimeout(debounceTimer);
            debounceTimer = setTimeout(function () {
              redraw({ q: value, page: 1 }, true);
            }, 150);
          });
        }
        ["language", "sort", "page-size"].forEach(function (id) {
          var el = doc.getElementById(id);
          if (!el) return;
          el.addEventListener("change", function (event) {
            var patch = { page: 1 };
            if (id === "language") patch.language = event.target.value;
            if (id === "sort") patch.sort = event.target.value;
            if (id === "page-size") patch.pageSize = parseInt(event.target.value, 10) || 24;
            redraw(patch, true);
          });
        });
        var reset = doc.getElementById("reset-filters");
        if (reset) {
          reset.addEventListener("click", function () {
            redraw(
              { q: "", category: "", language: "", sort: "name-asc", pageSize: 24, page: 1 },
              true
            );
          });
        }
        rootAddPopstate(history, function () {
          state = parseQuery(loc.search);
          redraw({}, false);
        });
      })
      .catch(function (err) {
        showError(err && err.message ? err.message : "读取目录失败");
      });
  }

  function rootAddPopstate(history, handler) {
    if (typeof window !== "undefined") window.addEventListener("popstate", handler);
  }

  return {
    escapeHtml: escapeHtml,
    parseQuery: parseQuery,
    toQuery: toQuery,
    filterRepos: filterRepos,
    sortRepos: sortRepos,
    paginate: paginate,
    formatBeijing: formatBeijing,
    uniqueLanguages: uniqueLanguages,
    categoryMap: categoryMap,
    safeForkUrl: safeForkUrl,
    safeUpstreamUrl: safeUpstreamUrl,
    upstreamLinkLabel: upstreamLinkLabel,
    safeHomepage: safeHomepage,
    safeCoverSrc: safeCoverSrc,
    categoryCoverSrc: categoryCoverSrc,
    resolveCover: resolveCover,
    applyCoverError: applyCoverError,
    nameAccent: nameAccent,
    visiblePages: visiblePages,
    mount: mount,
    FALLBACK_COVER_SRC: FALLBACK_COVER_SRC,
  };
});
