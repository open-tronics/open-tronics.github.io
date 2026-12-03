#!/usr/bin/env python3
"""Invariant tests for the static antmicro fork catalog."""

from __future__ import annotations

import csv
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import generate_catalog as catalog_mod  # noqa: E402
from generate_catalog import (  # noqa: E402
    BLOCKER_NAMES,
    CATEGORY_ORDER,
    COVER_SRC_RE,
    EXPECTED_ANTMICRO_FORKED,
    EXPECTED_BLOCKERS,
    FALLBACK_COVER_SRC,
    GITHUB_OWNER_RE,
    HISTORICAL_OWNER,
    TARGET_ID,
    TARGET_OWNER,
    accepted_fork_identities,
    accepted_fork_urls,
    classify,
    cover_for,
    generate,
    github_repo_url,
    load_extras,
    load_overrides,
    parse_args,
)

TOKEN_RE = re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|gho_[A-Za-z0-9]{20,}")
OWNER_METADATA = Path("/tmp/computerfanv1-repos.json")


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        args = parse_args([])
        required = (
            args.manifest,
            args.state,
            args.results,
            args.upstream,
            args.owner,
            args.overrides,
            args.extras,
        )
        missing = [str(path) for path in required if not Path(path).is_file()]
        if missing:
            raise unittest.SkipTest(
                "local fork-batch snapshots are not available: " + ", ".join(missing)
            )
        cls.catalog = generate(args)
        cls.overrides = load_overrides(ROOT / "scripts" / "classification_overrides.json")
        cls.extras = load_extras(ROOT / "scripts" / "curated_extras.json")
        cls.expected_forked = EXPECTED_ANTMICRO_FORKED + len(cls.extras)
        cls.by_name = {repo["name"]: repo for repo in cls.catalog["repos"]}

    def test_counts_and_unique_names(self) -> None:
        names = [repo["name"] for repo in self.catalog["repos"]]
        self.assertEqual(len(names), self.expected_forked)
        self.assertEqual(len(set(names)), self.expected_forked)
        self.assertEqual(self.catalog["stats"]["forked"], self.expected_forked)
        self.assertEqual(self.catalog["stats"]["blockers"], EXPECTED_BLOCKERS)
        self.assertEqual(TARGET_OWNER, "open-tronics")
        self.assertEqual(TARGET_ID, 97113402)
        self.assertEqual(self.catalog["owner"], "open-tronics")
        self.assertEqual(self.catalog["owner_id"], TARGET_ID)
        self.assertIn("Open-Tronics", self.catalog["disclaimer"])
        self.assertNotIn("ComputerfanV1", json.dumps(self.catalog))

    def test_blockers_are_separate_and_exact(self) -> None:
        blockers = [repo["name"] for repo in self.catalog["blockers"]]
        self.assertEqual(sorted(blockers), sorted(BLOCKER_NAMES))
        self.assertTrue(set(blockers).isdisjoint(self.by_name))
        for repo in self.catalog["blockers"]:
            self.assertIsNone(repo["fork_url"])
            self.assertIsNone(repo["fork_full_name"])
            self.assertIn("空", repo["reason"])
            self.assertTrue(repo["upstream_url"].startswith("https://github.com/antmicro/"))

    def test_does_not_include_private_or_unrelated_repos(self) -> None:
        allowed = set(self.by_name) | {repo["name"] for repo in self.catalog["blockers"]}
        # Catalog may only contain the authorized public fork set.
        if OWNER_METADATA.is_file():
            owner = json.loads(OWNER_METADATA.read_text(encoding="utf-8"))
            excluded = {
                item["name"]
                for item in owner
                if item.get("private") is True or item["name"] not in allowed
            }
            leaked = excluded & allowed
            self.assertFalse(leaked, f"private or unrelated names leaked into catalog: {leaked}")
            blob = json.dumps(self.catalog, ensure_ascii=False)
            for name in excluded:
                self.assertNotIn(name, blob)
        self.assertTrue(allowed.isdisjoint(set(BLOCKER_NAMES) & set(self.by_name)))
        self.assertEqual(len(self.by_name), self.expected_forked)

    def test_urls_and_no_secrets(self) -> None:
        for repo in self.catalog["repos"]:
            self.assertEqual(repo["fork_full_name"], f"open-tronics/{repo['name']}")
            self.assertEqual(repo["fork_url"], f"https://github.com/open-tronics/{repo['name']}")
            self.assertIsNotNone(GITHUB_OWNER_RE.match(repo["fork_url"]))
            self.assertEqual(
                repo["upstream_url"],
                f"https://github.com/{repo['upstream_owner']}/{repo['name']}",
            )
            self.assertEqual(repo["upstream_full_name"], f"{repo['upstream_owner']}/{repo['name']}")
            self.assertNotEqual(repo["upstream_owner"], TARGET_OWNER)
            if repo["source_collection"] == "antmicro":
                self.assertEqual(repo["upstream_owner"], "antmicro")
            if repo["homepage"]:
                self.assertTrue(repo["homepage"].startswith("http://") or repo["homepage"].startswith("https://"))
                self.assertFalse(repo["homepage"].lower().startswith("javascript:"))
        blob = json.dumps(self.catalog)
        self.assertIsNone(TOKEN_RE.search(blob))

    def test_descriptions_are_honest(self) -> None:
        for repo in self.catalog["repos"]:
            if repo["description_missing"]:
                self.assertEqual(repo["description"], "")
            else:
                self.assertTrue(repo["description"].strip())
            if repo["language"]:
                self.assertEqual(repo["language_source"], "upstream")
            else:
                self.assertEqual(repo["language_source"], "none")

    def test_false_positive_guards(self) -> None:
        self.assertEqual(self.by_name["rowhammer-tester"]["category"], "tools")
        self.assertNotIn("video", self.by_name["rowhammer-tester"]["tags"])
        self.assertEqual(self.by_name["buildroot"]["category"], "linux")
        self.assertEqual(self.by_name["guineveer"]["category"], "riscv")
        self.assertEqual(self.by_name["civetweb"]["category"], "tools")
        self.assertEqual(self.by_name["yaml-language-server"]["category"], "tools")
        self.assertEqual(self.by_name["figma-linux"]["category"], "tools")
        self.assertEqual(self.by_name["quicklogic-fasm"]["category"], "fpga")
        # "ui" inside guide / build / quicklogic must not become a UI category.
        for repo in self.catalog["repos"]:
            self.assertNotEqual(repo["category"], "ui")

    def test_category_totals_sum_to_forked(self) -> None:
        counts = self.catalog["stats"]["categories"]
        self.assertEqual(sum(counts.values()), self.expected_forked)
        for repo in self.catalog["repos"]:
            self.assertIn(repo["category"], counts)
            self.assertEqual(repo["tags"][0], repo["category"])

    def test_overrides_apply(self) -> None:
        for name, item in self.overrides.items():
            if name in self.by_name:
                self.assertEqual(self.by_name[name]["category"], item["category"], name)
            elif name in BLOCKER_NAMES:
                continue
            else:
                self.fail(f"override {name} is not in the catalog")

    def test_output_file_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "catalog.json"
            args = parse_args(["--output", str(output)])
            generate(args)
            # generate() returns the object; also write via main path
            from generate_catalog import main

            self.assertEqual(main(["--output", str(output)]), 0)
            saved = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["repos"]), self.expected_forked)
            self.assertEqual([b["name"] for b in saved["blockers"]], sorted(BLOCKER_NAMES))


    def test_curated_lidar_extra(self) -> None:
        self.assertEqual(self.expected_forked, 900)
        self.assertEqual(self.catalog["stats"]["antmicro_forked"], EXPECTED_ANTMICRO_FORKED)
        self.assertEqual(self.catalog["stats"]["curated_forked"], 1)
        repo = self.by_name["USB-LiDAR-VL53L9"]
        self.assertEqual(repo["source_collection"], "curated")
        self.assertEqual(repo["category"], "lidar")
        self.assertEqual(repo["tags"][0], "lidar")
        self.assertEqual(repo["upstream_owner"], "RemiFM")
        self.assertEqual(repo["upstream_full_name"], "RemiFM/USB-LiDAR-VL53L9")
        self.assertEqual(repo["upstream_url"], "https://github.com/RemiFM/USB-LiDAR-VL53L9")
        self.assertEqual(repo["fork_url"], "https://github.com/open-tronics/USB-LiDAR-VL53L9")
        self.assertEqual(repo["language"], "C")
        self.assertEqual(repo["language_source"], "upstream")
        self.assertFalse(repo["description_missing"])
        self.assertIn("VL53L9", repo["description"])
        self.assertNotIn("antmicro", repo["upstream_url"])
        antmicro = [r for r in self.catalog["repos"] if r["source_collection"] == "antmicro"]
        self.assertEqual(len(antmicro), EXPECTED_ANTMICRO_FORKED)
        self.assertTrue(all(r["upstream_owner"] == "antmicro" for r in antmicro))


    def test_covers_are_local_category_illustrations(self) -> None:
        assets = ROOT / "assets" / "covers"
        self.assertTrue((assets / "fallback.svg").is_file())
        for repo in self.catalog["repos"] + self.catalog["blockers"]:
            cover = repo["cover"]
            self.assertEqual(cover["kind"], "category")
            self.assertRegex(cover["src"], COVER_SRC_RE.pattern)
            self.assertEqual(cover["fallback_src"], FALLBACK_COVER_SRC)
            self.assertTrue(cover["alt"])
            self.assertNotIn("官方照片", cover["src"])
            self.assertTrue((ROOT / cover["src"][2:]).is_file())
            self.assertTrue((ROOT / cover["fallback_src"][2:]).is_file())
            expected = cover_for(repo["category"])
            self.assertEqual(cover, expected)
        lidar = self.by_name["USB-LiDAR-VL53L9"]
        self.assertEqual(lidar["cover"]["src"], "./assets/covers/lidar.svg")
        for category in CATEGORY_ORDER:
            self.assertTrue((assets / f"{category}.svg").is_file(), category)



class ClassifyUnitTests(unittest.TestCase):
    def test_rowhammer_not_video_without_override_name_tokens(self) -> None:
        # The name has "hammer", not "video". Empty metadata should not invent video.
        category, tags, origin = classify("rowhammer-tester", {"description": None, "topics": [], "language": None}, {})
        self.assertNotEqual(category, "video")
        self.assertNotIn("video", tags)
        self.assertEqual(origin, "rules")

    def test_ui_substring_does_not_match_guide(self) -> None:
        category, tags, _ = classify(
            "risc-v-getting-started-guide",
            {"description": "The official RISC-V getting started guide", "topics": [], "language": None},
            {},
        )
        self.assertEqual(category, "riscv")
        self.assertNotIn("ui", tags)


class HistoricalSnapshotTests(unittest.TestCase):
    def test_previous_login_in_frozen_inputs_is_emitted_as_open_tronics(self) -> None:
        saved = {
            "EXPECTED_MANIFEST": catalog_mod.EXPECTED_MANIFEST,
            "EXPECTED_ANTMICRO_FORKED": catalog_mod.EXPECTED_ANTMICRO_FORKED,
            "EXPECTED_BLOCKERS": catalog_mod.EXPECTED_BLOCKERS,
            "BLOCKER_NAMES": catalog_mod.BLOCKER_NAMES,
        }
        catalog_mod.EXPECTED_MANIFEST = 3
        catalog_mod.EXPECTED_ANTMICRO_FORKED = 1
        catalog_mod.EXPECTED_BLOCKERS = 2
        catalog_mod.BLOCKER_NAMES = ("empty-a", "empty-b")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                names = ("demo-tools", "empty-a", "empty-b")
                ids = ("101", "102", "103")
                repos = [
                    {
                        "id": rid,
                        "name": name,
                        "full_name": f"antmicro/{name}",
                        "html_url": f"https://github.com/antmicro/{name}",
                        "fork": False,
                        "archived": False,
                        "disabled": False,
                        "allow_forking": True,
                        "size": 1 if name == "demo-tools" else 0,
                        "default_branch": "main",
                    }
                    for name, rid in zip(names, ids)
                ]
                manifest = {
                    "source": "antmicro",
                    "target": "ComputerfanV1",
                    "target_id": 97113402,
                    "scope": "public",
                    "captured_at": "2026-11-07T00:00:00Z",
                    "repositories": repos,
                }
                def record(name: str, status: str) -> dict:
                    created = status == "created"
                    return {
                        "source": f"antmicro/{name}",
                        "source_url": f"https://github.com/antmicro/{name}",
                        "target": f"ComputerfanV1/{name}" if created else "",
                        "target_url": f"https://github.com/ComputerfanV1/{name}" if created else "",
                        "status": status,
                        "verified": True,
                        "message": "",
                        "updated_at": "2026-11-01T00:00:00Z",
                    }

                state = {
                    "records": {
                        "101": record("demo-tools", "created"),
                        "102": record("empty-a", "retry_pending"),
                        "103": record("empty-b", "retry_pending"),
                    }
                }
                upstream = [
                    {
                        "name": name,
                        "full_name": f"antmicro/{name}",
                        "html_url": f"https://github.com/antmicro/{name}",
                        "description": "A public tool",
                        "language": "Python",
                        "topics": [],
                        "archived": False,
                        "stargazers_count": 0,
                        "homepage": None,
                        "fork": False,
                        "updated_at": "2026-11-01T00:00:00Z",
                        "pushed_at": "2026-11-01T00:00:00Z",
                    }
                    for name in names
                ]
                owner = [
                    {
                        "name": "demo-tools",
                        "full_name": "ComputerfanV1/demo-tools",
                        "html_url": "https://github.com/ComputerfanV1/demo-tools",
                        "description": "",
                        "language": None,
                        "private": False,
                        "fork": True,
                    },
                    {
                        "name": "unrelated-private",
                        "full_name": "ComputerfanV1/unrelated-private",
                        "html_url": "https://github.com/ComputerfanV1/unrelated-private",
                        "description": "do not publish",
                        "language": None,
                        "private": True,
                        "fork": False,
                    },
                ]
                paths = {
                    "manifest": root / "manifest.json",
                    "state": root / "state.json",
                    "upstream": root / "upstream.json",
                    "owner": root / "owner.json",
                    "extras": root / "extras.json",
                    "overrides": root / "overrides.json",
                    "results": root / "results.csv",
                }
                for key, obj in (
                    ("manifest", manifest),
                    ("state", state),
                    ("upstream", upstream),
                    ("owner", owner),
                    ("extras", {"repos": []}),
                    ("overrides", {}),
                ):
                    paths[key].write_text(json.dumps(obj), encoding="utf-8")
                with paths["results"].open("w", encoding="utf-8", newline="") as fh:
                    writer = csv.DictWriter(fh, fieldnames=["source", "status"])
                    writer.writeheader()
                    writer.writerow({"source": "antmicro/demo-tools", "status": "created"})
                    writer.writerow({"source": "antmicro/empty-a", "status": "retry_pending"})
                    writer.writerow({"source": "antmicro/empty-b", "status": "retry_pending"})

                catalog = catalog_mod.generate(
                    catalog_mod.parse_args(
                        [
                            "--manifest",
                            str(paths["manifest"]),
                            "--state",
                            str(paths["state"]),
                            "--results",
                            str(paths["results"]),
                            "--upstream",
                            str(paths["upstream"]),
                            "--owner",
                            str(paths["owner"]),
                            "--overrides",
                            str(paths["overrides"]),
                            "--extras",
                            str(paths["extras"]),
                        ]
                    )
                )
                self.assertEqual(catalog["owner"], "open-tronics")
                self.assertEqual(catalog["owner_id"], 97113402)
                self.assertEqual(catalog["stats"]["forked"], 1)
                self.assertEqual(catalog["stats"]["blockers"], 2)
                repo = catalog["repos"][0]
                self.assertEqual(repo["name"], "demo-tools")
                self.assertEqual(repo["fork_full_name"], "open-tronics/demo-tools")
                self.assertEqual(repo["fork_url"], "https://github.com/open-tronics/demo-tools")
                self.assertEqual(repo["upstream_url"], "https://github.com/antmicro/demo-tools")
                blob = json.dumps(catalog)
                self.assertNotIn("ComputerfanV1", blob)
                self.assertNotIn("unrelated-private", blob)
                self.assertEqual(
                    sorted(item["name"] for item in catalog["blockers"]),
                    ["empty-a", "empty-b"],
                )
                rejected = json.loads(json.dumps(manifest))
                rejected["target"] = "someone-else"
                with self.assertRaises(catalog_mod.SchemaError):
                    catalog_mod.validate_manifest(rejected)
        finally:
            for key, value in saved.items():
                setattr(catalog_mod, key, value)


class OwnerLoginTests(unittest.TestCase):
    def test_emitted_links_use_current_login_only(self) -> None:
        self.assertEqual(TARGET_OWNER, "open-tronics")
        self.assertEqual(HISTORICAL_OWNER, "ComputerfanV1")
        self.assertEqual(TARGET_ID, 97113402)
        url = github_repo_url(TARGET_OWNER, "a20-tools")
        self.assertEqual(url, "https://github.com/open-tronics/a20-tools")
        self.assertIsNotNone(GITHUB_OWNER_RE.match(url))
        self.assertIsNone(GITHUB_OWNER_RE.match("https://github.com/ComputerfanV1/a20-tools"))
        self.assertEqual(
            accepted_fork_identities("a20-tools"),
            {"open-tronics/a20-tools", "ComputerfanV1/a20-tools"},
        )
        self.assertEqual(
            accepted_fork_urls("USB-LiDAR-VL53L9"),
            {
                "https://github.com/open-tronics/USB-LiDAR-VL53L9",
                "https://github.com/ComputerfanV1/USB-LiDAR-VL53L9",
            },
        )


if __name__ == "__main__":
    unittest.main()
