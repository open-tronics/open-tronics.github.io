#!/usr/bin/env python3
"""Build a static catalog of open-tronics' public forks.

Reads only local, already-collected metadata plus an explicit curated
extras file. Never calls the GitHub API, never prints or writes secrets,
and never includes private or unrelated owner repositories.

The GitHub account was renamed from ComputerfanV1 to open-tronics. User id
97113402 is unchanged. Frozen fork-batch inputs may still record the
previous login; this script does not rewrite those files. Emitted fork
links always use https://github.com/open-tronics/...

The emitted catalog contains:
  * every antmicro manifest repository whose fork status is created or already_exists
    (899 entries; temporary re-verification counts are ignored)
  * additional public forks listed in scripts/curated_extras.json only
  * the two empty-upstream antmicro blockers, in a separate list

Run from the site repository root:

    python3 scripts/generate_catalog.py
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

BEIJING = timezone(timedelta(hours=8))

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_OVERRIDES = SCRIPT_DIR / "classification_overrides.json"
DEFAULT_EXTRAS = SCRIPT_DIR / "curated_extras.json"
DEFAULT_MANIFEST = Path("/workspace/fork-handoff/grok-fork-handoff/manifest.json")
DEFAULT_STATE = Path("/workspace/fork-handoff/grok-fork-handoff/state.json")
DEFAULT_RESULTS = Path("/workspace/fork-handoff/grok-fork-handoff/results.csv")
DEFAULT_UPSTREAM = Path("/tmp/antmicro-repos.json")
DEFAULT_OWNER = Path("/tmp/computerfanv1-repos.json")
DEFAULT_OUTPUT = REPO_ROOT / "data" / "catalog.json"

SOURCE_ORG = "antmicro"
# Current GitHub login. Catalog fork links and the Pages site use this owner.
TARGET_OWNER = "open-tronics"
# Previous login for the same account (id stays 97113402). Frozen snapshots
# may still say ComputerfanV1; accept that login on input only.
HISTORICAL_OWNER = "ComputerfanV1"
TARGET_ID = 97113402
SOURCE_OWNER_LOGINS = frozenset({TARGET_OWNER, HISTORICAL_OWNER})
EXPECTED_MANIFEST = 901
EXPECTED_ANTMICRO_FORKED = 899
EXPECTED_BLOCKERS = 2
BLOCKER_NAMES = ("caliptra-cov", "renode-udb")
SUCCESS_STATUSES = {"created", "already_exists"}
BLOCKER_STATUS = "retry_pending"

GITHUB_OWNER_RE = re.compile(r"^https://github\.com/open-tronics/[A-Za-z0-9._-]+$")
GITHUB_UPSTREAM_RE = re.compile(
    r"^https://github\.com/[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9._-]+$"
)
SAFE_HOMEPAGE_RE = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)
COVER_SRC_RE = re.compile(r"^\./assets/covers/[a-z0-9-]+\.svg$")
FALLBACK_COVER_SRC = "./assets/covers/fallback.svg"

# Primary category is the first hit in this list. Tags collect every hit.
CATEGORY_ORDER = [
    "renode",
    "zephyr",
    "ml",
    "ros",
    "video",
    "lidar",
    "hardware",
    "fpga",
    "asic",
    "linux",
    "interconnect",
    "riscv",
    "ci",
    "docs",
    "tools",
]

CATEGORIES_META = [
    {"id": "renode", "label": "Renode 仿真", "blurb": "Renode 与相关仿真、绑定和演示。"},
    {"id": "zephyr", "label": "Zephyr 与嵌入式 OS", "blurb": "Zephyr、eCos、Tock、RIOT 等嵌入式操作系统及配套仓库。"},
    {"id": "ml", "label": "机器学习与加速", "blurb": "Kenning、TFLite、CFU 及其他机器学习相关仓库。"},
    {"id": "ros", "label": "ROS 与机器人", "blurb": "ROS / ROS 2 节点、消息和示例。"},
    {"id": "video", "label": "视频与相机", "blurb": "SDI、HDMI、MIPI CSI、V4L2 与相机模组相关仓库。"},
    {"id": "lidar", "label": "传感器 / LiDAR", "blurb": "ToF / LiDAR 等传感器仓库；目前主要由单独收录的条目构成。"},
    {"id": "hardware", "label": "开源硬件与 PCB", "blurb": "载板、转接板、外壳、KiCad 和开源硬件设计。"},
    {"id": "fpga", "label": "FPGA 与开源工具链", "blurb": "Yosys、F4PGA、LiteX、nextpnr 等 FPGA 工具与设计。"},
    {"id": "asic", "label": "ASIC / RTL 设计", "blurb": "OpenROAD、Caliptra、验证与综合等 RTL / ASIC 仓库。"},
    {"id": "linux", "label": "Linux、Android 与启动", "blurb": "内核、AOSP、U-Boot、KVM、Yocto 与启动相关仓库。"},
    {"id": "interconnect", "label": "接口与总线", "blurb": "USB、PCIe、I2C、AXI、DDR 等接口与总线。"},
    {"id": "riscv", "label": "RISC-V", "blurb": "RISC-V 核心、平台与配套工具。"},
    {"id": "ci", "label": "CI 与自动化", "blurb": "GitHub Actions、Kokoro 与其他持续集成仓库。"},
    {"id": "docs", "label": "文档与站点", "blurb": "Sphinx、GitBook 与文档工具或站点源码。"},
    {"id": "tools", "label": "开发工具与其他", "blurb": "通用工具，或名称与简介尚不足以更具体归类的仓库。"},
]


def cover_for(category: str) -> dict[str, str]:
    """Return a same-origin, site-made category cover. Never points at official photos."""
    cat = category if category in CATEGORY_ORDER else "tools"
    label = next((item["label"] for item in CATEGORIES_META if item["id"] == cat), cat)
    src = f"./assets/covers/{cat}.svg"
    if not COVER_SRC_RE.match(src) or not COVER_SRC_RE.match(FALLBACK_COVER_SRC):
        raise SchemaError(f"refusing cover path: {src}")
    return {
        "src": src,
        "fallback_src": FALLBACK_COVER_SRC,
        "kind": "category",
        "alt": f"{label}分类封面（站点自制插图，非官方照片）",
    }


class SchemaError(ValueError):
    """Source data does not match the expected schema or invariants."""


def beijing_now_iso() -> str:
    return datetime.now(BEIJING).isoformat(timespec="seconds")


def tokens(name: str) -> list[str]:
    return [t.lower() for t in re.split(r"[^A-Za-z0-9]+", name) if t]


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def has_prefix(n: str, prefixes: list[str]) -> bool:
    return any(n == p or n.startswith(p + "-") for p in prefixes)


def has_any_token(toks: list[str], words: list[str]) -> bool:
    s = set(toks)
    return any(w in s for w in words)


def has_phrase(n: str, phrases: list[str]) -> bool:
    wrapped = f"-{n}-"
    return any(f"-{p}-" in wrapped for p in phrases)


def desc_has(desc: str, words: list[str]) -> bool:
    if not desc:
        return False
    for word in words:
        if re.search(r"(?i)(?<![\w])" + re.escape(word) + r"(?![\w])", desc):
            return True
    return False


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def load_overrides(path: Path) -> dict[str, dict[str, Any]]:
    data = load_json(path)
    if not isinstance(data, dict):
        raise SchemaError("overrides file must be a JSON object")
    cleaned: dict[str, dict[str, Any]] = {}
    for key, value in data.items():
        if key.startswith("_"):
            continue
        if not isinstance(value, dict):
            raise SchemaError(f"override {key!r} must be an object")
        category = value.get("category")
        if category not in CATEGORY_ORDER:
            raise SchemaError(f"override {key!r} has invalid category {category!r}")
        tags = value.get("tags") or [category]
        if not isinstance(tags, list) or not all(isinstance(t, str) and t for t in tags):
            raise SchemaError(f"override {key!r} has invalid tags")
        cleaned[key] = {
            "category": category,
            "tags": list(dict.fromkeys(tags)),
            "note": value.get("note") or "",
        }
    return cleaned


def load_extras(path: Path) -> list[dict[str, Any]]:
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("repos"), list):
        raise SchemaError("curated extras file must be an object with a repos list")
    required = {
        "name",
        "fork_full_name",
        "fork_url",
        "upstream_owner",
        "upstream_full_name",
        "upstream_url",
        "description",
        "language",
        "topics",
        "category",
        "tags",
        "archived",
        "upstream_is_fork",
        "stargazers_count",
        "upstream_updated_at",
        "upstream_pushed_at",
        "homepage",
        "fork_status",
    }
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for item in data["repos"]:
        if not isinstance(item, dict) or required - set(item):
            raise SchemaError(f"curated extra is missing required fields: {item}")
        name = item["name"]
        if name in seen:
            raise SchemaError(f"duplicate curated extra name: {name}")
        seen.add(name)
        owner = item["upstream_owner"]
        if not isinstance(owner, str) or not owner or owner in SOURCE_OWNER_LOGINS:
            raise SchemaError(f"curated extra {name} has invalid upstream_owner")
        if item["fork_full_name"] != f"{TARGET_OWNER}/{name}":
            raise SchemaError(f"curated extra fork_full_name mismatch: {item['fork_full_name']}")
        if item["upstream_full_name"] != f"{owner}/{name}":
            raise SchemaError(f"curated extra upstream_full_name mismatch: {item['upstream_full_name']}")
        if item["fork_url"] != github_repo_url(TARGET_OWNER, name) or not GITHUB_OWNER_RE.match(item["fork_url"]):
            raise SchemaError(f"curated extra fork_url is invalid: {item['fork_url']}")
        if item["upstream_url"] != github_repo_url(owner, name) or not GITHUB_UPSTREAM_RE.match(item["upstream_url"]):
            raise SchemaError(f"curated extra upstream_url is invalid: {item['upstream_url']}")
        if is_this_account_url(item["upstream_url"]):
            raise SchemaError(
                f"curated extra upstream_url must not point at {TARGET_OWNER} or {HISTORICAL_OWNER}"
            )
        if item["category"] not in CATEGORY_ORDER:
            raise SchemaError(f"curated extra {name} has invalid category {item['category']!r}")
        tags = item["tags"]
        if not isinstance(tags, list) or not all(isinstance(t, str) and t for t in tags):
            raise SchemaError(f"curated extra {name} has invalid tags")
        if item["category"] not in tags:
            tags = [item["category"]] + list(tags)
        else:
            tags = [item["category"]] + [t for t in tags if t != item["category"]]
        if not isinstance(item["topics"], list) or not all(isinstance(t, str) for t in item["topics"]):
            raise SchemaError(f"curated extra {name} has invalid topics")
        items.append({**item, "tags": tags})
    return items


def extra_to_catalog_entry(item: dict[str, Any]) -> dict[str, Any]:
    description = (item.get("description") or "").strip()
    language = item.get("language") or None
    homepage = safe_homepage(item.get("homepage"))
    entry: dict[str, Any] = {
        "name": item["name"],
        "upstream_owner": item["upstream_owner"],
        "upstream_full_name": item["upstream_full_name"],
        "upstream_url": item["upstream_url"],
        "description": description,
        "description_missing": not bool(description),
        "language": language,
        "language_source": "upstream" if language else "none",
        "topics": list(item.get("topics") or []),
        "category": item["category"],
        "tags": list(item["tags"]),
        "classification_origin": "curated",
        "archived": bool(item.get("archived")),
        "upstream_is_fork": bool(item.get("upstream_is_fork")),
        "stargazers_count": int(item.get("stargazers_count") or 0),
        "upstream_updated_at": item.get("upstream_updated_at"),
        "upstream_pushed_at": item.get("upstream_pushed_at"),
        "homepage": homepage,
        "fork_status": item.get("fork_status") or "already_exists",
        "source_collection": "curated",
        "fork_full_name": item["fork_full_name"],
        "fork_url": item["fork_url"],
    }
    if item.get("license"):
        entry["license"] = item["license"]
    if not GITHUB_UPSTREAM_RE.match(entry["upstream_url"]):
        raise SchemaError(f"refusing non-GitHub upstream url: {entry['upstream_url']}")
    if not GITHUB_OWNER_RE.match(entry["fork_url"]):
        raise SchemaError(f"refusing non-GitHub fork url: {entry['fork_url']}")
    entry["cover"] = cover_for(entry["category"])
    return entry


def validate_manifest(manifest: Any) -> list[dict[str, Any]]:
    if not isinstance(manifest, dict):
        raise SchemaError("manifest.json must be an object")
    required = {"source", "target", "target_id", "scope", "repositories"}
    missing = required - set(manifest)
    if missing:
        raise SchemaError(f"manifest.json missing keys: {sorted(missing)}")
    if manifest["source"] != SOURCE_ORG:
        raise SchemaError(f"unexpected manifest source: {manifest['source']!r}")
    if manifest["target"] not in SOURCE_OWNER_LOGINS or manifest["target_id"] != TARGET_ID:
        raise SchemaError(
            "manifest target is not the open-tronics account "
            f"(id {TARGET_ID}; login {TARGET_OWNER} or previous login {HISTORICAL_OWNER})"
        )
    repos = manifest["repositories"]
    if not isinstance(repos, list) or len(repos) != EXPECTED_MANIFEST:
        raise SchemaError(f"manifest.repositories must have {EXPECTED_MANIFEST} items")
    needed = {"id", "name", "full_name", "html_url", "fork", "archived", "disabled", "allow_forking", "size", "default_branch"}
    names = []
    ids = []
    for item in repos:
        if not isinstance(item, dict) or needed - set(item):
            raise SchemaError("manifest repository is missing required fields")
        if item["full_name"] != f"{SOURCE_ORG}/{item['name']}":
            raise SchemaError(f"manifest full_name mismatch: {item['full_name']}")
        if not item["html_url"].startswith(f"https://github.com/{SOURCE_ORG}/"):
            raise SchemaError(f"unexpected manifest html_url: {item['html_url']}")
        names.append(item["name"])
        ids.append(item["id"])
    if len(set(names)) != len(names) or len(set(ids)) != len(ids):
        raise SchemaError("manifest names or ids are not unique")
    return repos


def validate_state(state: Any, manifest_ids: set[str]) -> dict[str, dict[str, Any]]:
    if not isinstance(state, dict):
        raise SchemaError("state.json must be an object")
    records = state.get("records")
    if not isinstance(records, dict) or len(records) != EXPECTED_MANIFEST:
        raise SchemaError(f"state.records must have {EXPECTED_MANIFEST} entries")
    if set(records) != manifest_ids:
        raise SchemaError("state.records keys do not match manifest ids")
    needed = {"source", "source_url", "target", "target_url", "status", "verified", "message", "updated_at"}
    status_counts: Counter[str] = Counter()
    for rec in records.values():
        if not isinstance(rec, dict) or needed - set(rec):
            raise SchemaError("state record is missing required fields")
        status_counts[rec["status"]] += 1
        src = rec["source"]
        if not src.startswith(f"{SOURCE_ORG}/"):
            raise SchemaError(f"unexpected state source: {src}")
        if rec["status"] in SUCCESS_STATUSES:
            name = src.split("/", 1)[1]
            if rec["target"] not in accepted_fork_identities(name):
                raise SchemaError(f"state target mismatch for {src}: {rec['target']}")
            if rec["target_url"] not in accepted_fork_urls(name):
                raise SchemaError(f"state target_url mismatch for {src}")
        elif rec["status"] == BLOCKER_STATUS:
            if rec.get("target") not in ("", None) or rec.get("target_url") not in ("", None):
                # empty strings are expected
                if rec.get("target") or rec.get("target_url"):
                    raise SchemaError(f"blocker should not have a target: {src}")
        else:
            raise SchemaError(f"unexpected fork status {rec['status']!r} for {src}")
    if status_counts["created"] + status_counts["already_exists"] != EXPECTED_ANTMICRO_FORKED:
        raise SchemaError(f"expected {EXPECTED_ANTMICRO_FORKED} antmicro forked records, got {status_counts}")
    if status_counts[BLOCKER_STATUS] != EXPECTED_BLOCKERS:
        raise SchemaError(f"expected {EXPECTED_BLOCKERS} blockers, got {status_counts}")
    return records


def validate_results_csv(path: Path, records: dict[str, dict[str, Any]]) -> None:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or "source" not in reader.fieldnames or "status" not in reader.fieldnames:
            raise SchemaError(f"results.csv missing required columns: {reader.fieldnames}")
        rows = list(reader)
    if len(rows) != EXPECTED_MANIFEST:
        raise SchemaError(f"results.csv must have {EXPECTED_MANIFEST} rows, got {len(rows)}")
    by_source = {r["source"]: r for r in rows}
    if len(by_source) != len(rows):
        raise SchemaError("results.csv source column is not unique")
    for rec in records.values():
        row = by_source.get(rec["source"])
        if row is None:
            raise SchemaError(f"results.csv missing {rec['source']}")
        if row["status"] != rec["status"]:
            raise SchemaError(f"results.csv status mismatch for {rec['source']}")


def validate_upstream(data: Any, manifest_names: set[str]) -> dict[str, dict[str, Any]]:
    if not isinstance(data, list) or len(data) != EXPECTED_MANIFEST:
        raise SchemaError(f"antmicro-repos.json must be a list of {EXPECTED_MANIFEST}")
    needed = {"name", "full_name", "html_url", "description", "language", "topics", "archived", "stargazers_count", "homepage", "fork", "updated_at", "pushed_at"}
    by_name: dict[str, dict[str, Any]] = {}
    for item in data:
        if not isinstance(item, dict) or needed - set(item):
            raise SchemaError("upstream repository is missing required fields")
        if item["full_name"] != f"{SOURCE_ORG}/{item['name']}":
            raise SchemaError(f"upstream full_name mismatch: {item['full_name']}")
        if item["name"] in by_name:
            raise SchemaError(f"duplicate upstream name {item['name']}")
        by_name[item["name"]] = item
    if set(by_name) != manifest_names:
        raise SchemaError("upstream names do not match the manifest")
    return by_name


def validate_owner(data: Any, forked_names: set[str]) -> dict[str, dict[str, Any]]:
    if not isinstance(data, list) or not data:
        raise SchemaError("owner repository snapshot must be a non-empty list")
    needed = {"name", "full_name", "html_url", "description", "language", "private", "fork"}
    by_name: dict[str, dict[str, Any]] = {}
    for item in data:
        if not isinstance(item, dict) or needed - set(item):
            raise SchemaError("owner repository is missing required fields")
        by_name[item["name"]] = item
    missing = forked_names - set(by_name)
    if missing:
        raise SchemaError(f"owner metadata missing forked repos: {sorted(missing)[:10]}")
    for name in forked_names:
        item = by_name[name]
        if item.get("private") is True:
            raise SchemaError(f"forked catalog name {name} is private in owner metadata; refusing to include")
        if item["full_name"] not in accepted_fork_identities(name):
            raise SchemaError(f"owner full_name mismatch: {item['full_name']}")
    # Intentionally ignore owner repos that are not in forked_names (private / unrelated).
    return {name: by_name[name] for name in forked_names}


def classify(name: str, meta: dict[str, Any], overrides: dict[str, dict[str, Any]]) -> tuple[str, list[str], str]:
    if name in overrides:
        item = overrides[name]
        tags = list(item["tags"])
        if item["category"] not in tags:
            tags.insert(0, item["category"])
        else:
            tags = [item["category"]] + [t for t in tags if t != item["category"]]
        return item["category"], tags, "override"

    n = norm(name)
    toks = tokens(name)
    desc = meta.get("description") or ""
    topics = [t.lower() for t in (meta.get("topics") or [])]
    lang = meta.get("language") or ""
    hits: list[str] = []

    def add(cat: str, cond: bool) -> None:
        if cond and cat not in hits:
            hits.append(cat)

    # Token / prefix / hyphen-boundary matching only. Never raw substrings
    # like "ui", "ci", "os", "ml" inside unrelated words (guide, pcie, aosp, yaml).
    add(
        "renode",
        has_prefix(n, ["renode", "emul8"])
        or has_any_token(toks, ["renode", "emul8", "pyrenode", "pyrenode3"])
        or has_phrase(n, ["dts2repl", "west-renode", "pyrenode", "pyrenode3"])
        or "renode" in topics
        or "emulation" in topics
        or desc_has(desc, ["Renode", "emul8"]),
    )
    add(
        "zephyr",
        has_prefix(n, ["zephyr", "zephelin", "ecos", "contiki", "contiki-ng"])
        or has_any_token(toks, ["zephyr", "zephelin", "ecos", "freertos", "xous", "riot", "contiki", "tock", "libtock", "tockloader", "sel4", "sel4runtime"])
        or "zephyr" in topics
        or desc_has(desc, ["Zephyr", "eCos", "RIOT OS", "Tock OS", "seL4"]),
    )
    add(
        "ml",
        has_prefix(n, ["kenning", "tensorflow", "tflite", "automl", "ai8x", "darknet", "auto-pytorch"])
        or has_any_token(toks, ["kenning", "tensorflow", "tflite", "automl", "pytorch", "darknet", "llm", "openai", "opencv"])
        or has_phrase(n, ["dl-in-iot", "cfu-playground", "ai-hardware-designer", "video2dataset", "ai8x-training", "deep-learning", "lightrag"])
        or desc_has(desc, ["TensorFlow", "Kenning", "TFLite", "machine learning", "deep learning", "OpenCV"]),
    )
    add(
        "ros",
        has_prefix(n, ["ros", "ros2"])
        or has_any_token(toks, ["ros", "ros2", "microros"])
        or desc_has(desc, ["ROS 2", "ROS2", "Robot Operating System"]),
    )
    add(
        "video",
        has_prefix(n, ["video", "hdmi", "sdi", "v4l", "v4l2", "camera"])
        or has_any_token(toks, ["video", "hdmi", "sdi", "v4l", "v4l2", "camera", "webcam", "gmsl", "cvbs", "isp"])
        or has_phrase(
            n,
            [
                "litevideo",
                "grabthecam",
                "pyrav4l2",
                "python3-v4l2",
                "hdmi2usb",
                "display-controller",
                "axi-display",
                "raw-image",
                "alvium",
                "ov5640",
                "ov9281",
                "framos",
                "vision-node",
                "smart-vision",
                "camera-hal",
                "camera-board",
                "csi-adapter",
                "csi-interposer",
                "mipi-bridge",
                "screen-recorder",
            ],
        )
        or any(t in topics for t in ["v4l2", "video-processing", "video-streaming", "csi", "mipi", "mipi-csi", "sdi"])
        or desc_has(desc, ["V4L2", "MIPI CSI", "HDMI", "SDI", "camera", "video converter", "video cores"]),
    )
    add(
        "hardware",
        has_prefix(n, ["kicad", "pcb"])
        or has_any_token(
            toks,
            [
                "kicad",
                "pcb",
                "gerber",
                "openems",
                "cadquery",
                "breakout",
                "enclosure",
                "interposer",
                "baseboard",
                "carrier",
                "board",
                "devboard",
                "som",
                "mezzanine",
                "hardware",
            ],
        )
        or has_phrase(n, ["dc-scm", "open-hardware", "dev-board", "carrier-card", "jumper-card", "expansion-board", "hardware-tools", "hardware-components"])
        or n.endswith("-hw")
        or n.endswith("-pcb")
        or n.endswith("interposer")
        or n.endswith("devboard")
        or any(t in topics for t in ["open-hardware", "kicad", "pcb-layout", "pcb-design", "gerber-files", "openems"])
        or desc_has(desc, ["Open Hardware", "PCB", "KiCad", "carrier board", "baseboard", "System on Module"]),
    )
    add(
        "fpga",
        has_prefix(n, ["yosys", "f4pga", "symbiflow", "nextpnr", "vtr", "prjxray", "prjtrellis", "prjuray", "fomu", "quicklogic", "litex", "pythondata", "polarfire", "openfpga", "tinyfpga", "eos-s3", "icestorm"])
        or has_any_token(toks, ["yosys", "f4pga", "symbiflow", "nextpnr", "vtr", "prjxray", "prjtrellis", "prjuray", "fomu", "quicklogic", "litex", "fasm", "ice40", "ecp5", "artix", "fpga", "pnr", "icestorm", "migen", "nmigen", "amaranth"])
        or has_phrase(n, ["xc-fasm", "arachne-pnr", "rapidwright", "polarpro", "xc3sprog", "verilog-to-routing", "fpga-tool", "fpga-design", "litedram", "liteeth", "litesdcard", "litespi"])
        or "fpga" in topics
        or desc_has(desc, ["FPGA", "LiteX", "Yosys", "SymbiFlow", "F4PGA", "nextpnr", "IceStorm"]),
    )
    add(
        "asic",
        has_prefix(n, ["openroad", "opensta", "caliptra", "caravel", "peakrdl", "cocotb", "surelog", "uhdm", "verilator", "verible", "xls", "chipyard", "sofa"])
        or has_any_token(toks, ["openroad", "opensta", "caliptra", "caravel", "peakrdl", "cocotb", "surelog", "uhdm", "verilator", "verible", "uvm", "systemrdl", "chipyard", "rtl", "hdl", "systemverilog", "skywater", "pdk"])
        or has_phrase(n, ["bazel-orfs", "bazel-rules-hdl", "bedrock-rtl", "chiseltest", "spinalhdl", "easyuvm", "uvmdvgen", "adams-bridge", "orfs", "skywater-pdk", "rocket-chip"])
        or desc_has(desc, ["OpenROAD", "Caliptra", "SystemVerilog", "UVM", "ASIC", "RTL", "Place and Route", "Icarus Verilog"]),
    )
    add(
        "linux",
        has_prefix(n, ["linux", "kvm", "aosp", "android", "buildroot", "coreboot", "yocto", "oreboot"])
        or has_any_token(toks, ["linux", "kvm", "aosp", "android", "buildroot", "coreboot", "yocto", "bitbake", "openbmc", "kernel", "oreboot", "grub", "mender", "rdfm", "dts"])
        or has_phrase(n, ["u-boot", "uboot", "mkbootimage", "bootloader"])
        or "linux" in topics
        or desc_has(desc, ["Linux kernel", "AOSP", "Android", "U-Boot", "Buildroot", "Yocto"]),
    )
    add(
        "interconnect",
        has_prefix(n, ["usb", "i2c", "i3c", "axi", "ahb", "pcie", "thunderbolt", "lpddr", "ddr", "ddr4", "ddr5"])
        or has_any_token(toks, ["usb", "i2c", "i3c", "axi", "axi4", "ahb", "pcie", "thunderbolt", "wishbone", "tilelink", "lpddr", "lpddr4", "ddr", "ddr4", "ddr5", "uart", "spi", "nvme", "oculink", "canfd", "avip", "espi", "modbus"])
        or has_phrase(n, ["litepcie", "valentyusb", "viewsb", "ctucan", "ctucanfd", "wishbone", "tilelink", "amba"])
        or any(t in topics for t in ["dma", "gpio", "i2c", "spi"])
        or desc_has(desc, ["USB", "I2C", "I3C", "PCIe", "AXI", "Wishbone", "LPDDR", "DDR4", "DDR5", "CAN-FD", "CAN FD", "eSPI", "Modbus"]),
    )
    add(
        "riscv",
        has_prefix(n, ["riscv", "risc-v", "vexriscv", "ibex", "veer", "cv32e40p", "black-parrot", "guineveer", "coralnpu", "firemarshal"])
        or has_any_token(toks, ["riscv", "vexriscv", "ibex", "veer", "guineveer", "cv32e40p", "coralnpu", "firemarshal", "lowrisc"])
        or has_phrase(n, ["risc-v", "rv32", "cores-veer", "black-parrot", "aosp-riscv", "rocket-chip"])
        or "risc-v" in topics
        or desc_has(desc, ["RISC-V", "VexRiscv", "Ibex", "VeeR", "Rocket Chip"]),
    )
    add(
        "ci",
        has_prefix(n, ["ci", "gh-actions", "gha"])
        or has_any_token(toks, ["ci", "kokoro", "gerrit"])
        or has_phrase(n, ["github-actions", "actions-includes", "formatter-action", "linter-action", "indexing-action", "verible-actions", "github-runner", "gh-actions", "gha-playground", "travis"])
        or (bool(toks) and (toks[0] == "actions" or toks[-1] in {"action", "actions"}))
        or any(t in topics for t in ["actions", "ci"])
        or desc_has(desc, ["GitHub Actions", "CI scripts", "continuous integration"]),
    )
    add(
        "docs",
        has_prefix(n, ["sphinx", "gitbook", "sphinxcontrib"])
        or has_any_token(toks, ["sphinx", "gitbook", "docs", "documentation", "sphinxcontrib", "readthedocs"])
        or has_phrase(n, ["getting-started-guide", "style-guide", "userdocs"])
        or any(t in topics for t in ["documentation", "md", "rst"])
        or desc_has(desc, ["Sphinx", "documentation generator", "Getting Started Guide", "Read the Docs"]),
    )

    if lang in {"SystemVerilog", "Verilog", "VHDL"} and "asic" not in hits and "fpga" not in hits:
        hits.append("asic")
    if lang == "BitBake" and "linux" not in hits:
        hits.append("linux")

    if not hits:
        hits = ["tools"]

    # Decision-only tweaks: tags still keep every hit.
    primary_order = list(CATEGORY_ORDER)
    linux_strong = has_any_token(
        toks, ["kernel", "linux", "android", "aosp", "openbmc", "bitbake", "dts", "uboot"]
    ) or has_phrase(n, ["u-boot"])
    if "linux" in hits and "hardware" in hits and linux_strong:
        primary_order = [c for c in primary_order if c != "linux"]
        primary_order.insert(primary_order.index("hardware"), "linux")
    asic_flow = has_prefix(n, ["openlane", "openroad", "opensta", "skywater"]) or has_any_token(
        toks, ["openlane", "openroad", "opensta", "skywater", "caliptra", "caravel"]
    )
    if "asic" in hits and "fpga" in hits and asic_flow:
        primary_order = [c for c in primary_order if c != "asic"]
        primary_order.insert(primary_order.index("fpga"), "asic")

    primary = next(cat for cat in primary_order if cat in hits)
    tags = [primary] + [c for c in hits if c != primary]
    return primary, tags, "rules"


def safe_homepage(value: Any) -> str | None:
    if not value or not isinstance(value, str):
        return None
    url = value.strip()
    if not SAFE_HOMEPAGE_RE.match(url):
        return None
    if url.lower().startswith("javascript:") or url.lower().startswith("data:"):
        return None
    return url


def github_repo_url(owner: str, name: str) -> str:
    # quote with safe chars so dots and underscores stay readable
    return f"https://github.com/{owner}/{quote(name, safe='A-Za-z0-9._-')}"


def accepted_fork_identities(name: str) -> set[str]:
    """Owner/name pairs that identify this account in frozen snapshots."""
    return {f"{login}/{name}" for login in SOURCE_OWNER_LOGINS}


def accepted_fork_urls(name: str) -> set[str]:
    return {f"https://github.com/{login}/{name}" for login in SOURCE_OWNER_LOGINS}


def is_this_account_url(url: str) -> bool:
    return any(url.startswith(f"https://github.com/{login}/") for login in SOURCE_OWNER_LOGINS)


def build_repo_entry(
    name: str,
    rec: dict[str, Any],
    upstream: dict[str, Any],
    owner: dict[str, Any] | None,
    overrides: dict[str, dict[str, Any]],
    *,
    is_blocker: bool,
) -> dict[str, Any]:
    category, tags, origin = classify(name, upstream, overrides)
    description = (upstream.get("description") or "").strip()
    if not description and owner:
        description = (owner.get("description") or "").strip()
    language = upstream.get("language") or None
    homepage = safe_homepage(upstream.get("homepage"))
    entry: dict[str, Any] = {
        "name": name,
        "upstream_owner": SOURCE_ORG,
        "upstream_full_name": f"{SOURCE_ORG}/{name}",
        "upstream_url": github_repo_url(SOURCE_ORG, name),
        "source_collection": "antmicro",
        "description": description,
        "description_missing": not bool(description),
        "language": language,
        "language_source": "upstream" if language else "none",
        "topics": list(upstream.get("topics") or []),
        "category": category,
        "tags": tags,
        "classification_origin": origin,
        "archived": bool(upstream.get("archived")),
        "upstream_is_fork": bool(upstream.get("fork")),
        "stargazers_count": int(upstream.get("stargazers_count") or 0),
        "upstream_updated_at": upstream.get("updated_at"),
        "upstream_pushed_at": upstream.get("pushed_at"),
        "homepage": homepage,
        "fork_status": rec["status"],
    }
    if is_blocker:
        entry["fork_full_name"] = None
        entry["fork_url"] = None
        entry["reason"] = "上游仓库为空，GitHub 不允许 fork"
        entry["message"] = rec.get("message") or ""
    else:
        entry["fork_full_name"] = f"{TARGET_OWNER}/{name}"
        entry["fork_url"] = github_repo_url(TARGET_OWNER, name)
    if not GITHUB_UPSTREAM_RE.match(entry["upstream_url"]):
        raise SchemaError(f"refusing non-GitHub upstream url: {entry['upstream_url']}")
    if entry["fork_url"] and not GITHUB_OWNER_RE.match(entry["fork_url"]):
        raise SchemaError(f"refusing non-GitHub fork url: {entry['fork_url']}")
    entry["cover"] = cover_for(entry["category"])
    return entry


def build_catalog(
    manifest: dict[str, Any],
    records: dict[str, dict[str, Any]],
    upstream_by_name: dict[str, dict[str, Any]],
    owner_by_name: dict[str, dict[str, Any]],
    overrides: dict[str, dict[str, Any]],
    extras: list[dict[str, Any]],
) -> dict[str, Any]:
    manifest_by_id = {str(item["id"]): item for item in manifest["repositories"]}
    manifest_names = {item["name"] for item in manifest["repositories"]}
    forked: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    unknown_overrides = set(overrides) - manifest_names
    if unknown_overrides:
        raise SchemaError(f"overrides refer to names not in the manifest: {sorted(unknown_overrides)}")
    extra_names = {item["name"] for item in extras}
    overlap = extra_names & manifest_names
    if overlap:
        raise SchemaError(f"curated extras collide with the antmicro manifest: {sorted(overlap)}")

    for rec_id, rec in records.items():
        name = rec["source"].split("/", 1)[1]
        if manifest_by_id[rec_id]["name"] != name:
            raise SchemaError(f"id/name mismatch for {rec_id}: {manifest_by_id[rec_id]['name']} vs {name}")
        upstream = upstream_by_name[name]
        if rec["status"] in SUCCESS_STATUSES:
            forked.append(build_repo_entry(name, rec, upstream, owner_by_name.get(name), overrides, is_blocker=False))
        else:
            blockers.append(build_repo_entry(name, rec, upstream, None, overrides, is_blocker=True))

    antmicro_count = len(forked)
    if antmicro_count != EXPECTED_ANTMICRO_FORKED:
        raise SchemaError(f"built {antmicro_count} antmicro forked entries, expected {EXPECTED_ANTMICRO_FORKED}")
    forked.extend(extra_to_catalog_entry(item) for item in extras)

    forked.sort(key=lambda r: r["name"].lower())
    blockers.sort(key=lambda r: r["name"].lower())

    expected_total = EXPECTED_ANTMICRO_FORKED + len(extras)
    if len(forked) != expected_total:
        raise SchemaError(f"built {len(forked)} forked entries, expected {expected_total}")
    if len(blockers) != EXPECTED_BLOCKERS:
        raise SchemaError(f"built {len(blockers)} blockers, expected {EXPECTED_BLOCKERS}")
    if {b["name"] for b in blockers} != set(BLOCKER_NAMES):
        raise SchemaError(f"unexpected blocker names: {[b['name'] for b in blockers]}")
    if len({r["name"] for r in forked}) != len(forked):
        raise SchemaError("forked catalog names are not unique")
    leaked = set(BLOCKER_NAMES) & {r["name"] for r in forked}
    if leaked:
        raise SchemaError(f"blockers leaked into forked list: {leaked}")

    counts = Counter(r["category"] for r in forked)
    return {
        "generated_at": beijing_now_iso(),
        "generated_at_zone": "Asia/Shanghai",
        "owner": TARGET_OWNER,
        "owner_id": TARGET_ID,
        "source_org": SOURCE_ORG,
        "manifest_captured_at": manifest.get("captured_at"),
        "manifest_refreshed_at": manifest.get("refreshed_at"),
        "disclaimer": "这是 Open-Tronics 的个人公开收藏，主要收录已 fork 的 antmicro 仓库，并另有按条目单独收录的其他上游。本站不是 antmicro 官方网站，也不代表 antmicro 或其他上游作者。分类由仓库名、上游公开元数据自动整理，并辅以人工校正，仅供参考。",
        "stats": {
            "manifest_total": EXPECTED_MANIFEST,
            "forked": len(forked),
            "antmicro_forked": antmicro_count,
            "curated_forked": len(extras),
            "blockers": len(blockers),
            "categories": {cat: int(counts.get(cat, 0)) for cat in CATEGORY_ORDER},
        },
        "categories": CATEGORIES_META,
        "repos": forked,
        "blockers": blockers,
    }


def generate(args: argparse.Namespace) -> dict[str, Any]:
    for path in (args.manifest, args.state, args.results, args.upstream, args.owner, args.overrides, args.extras):
        if not Path(path).is_file():
            raise SchemaError(f"required source file not found: {path}")
    manifest = load_json(args.manifest)
    repos = validate_manifest(manifest)
    manifest_ids = {str(item["id"]) for item in repos}
    manifest_names = {item["name"] for item in repos}
    state = load_json(args.state)
    records = validate_state(state, manifest_ids)
    validate_results_csv(Path(args.results), records)
    upstream_by_name = validate_upstream(load_json(args.upstream), manifest_names)
    forked_names = {
        rec["source"].split("/", 1)[1]
        for rec in records.values()
        if rec["status"] in SUCCESS_STATUSES
    }
    owner_by_name = validate_owner(load_json(args.owner), forked_names)
    overrides = load_overrides(Path(args.overrides))
    extras = load_extras(Path(args.extras))
    catalog = build_catalog(manifest, records, upstream_by_name, owner_by_name, overrides, extras)
    return catalog


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate the static antmicro fork catalog")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--upstream", type=Path, default=DEFAULT_UPSTREAM)
    parser.add_argument("--owner", type=Path, default=DEFAULT_OWNER)
    parser.add_argument("--overrides", type=Path, default=DEFAULT_OVERRIDES)
    parser.add_argument("--extras", type=Path, default=DEFAULT_EXTRAS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--dry-run", action="store_true", help="validate and print counts, do not write")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        catalog = generate(args)
    except SchemaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.dry_run:
        stats = catalog["stats"]
        print(f"forked={stats['forked']} blockers={stats['blockers']}")
        for cat, count in stats["categories"].items():
            print(f"  {cat}: {count}")
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.output} ({catalog['stats']['forked']} repos, {catalog['stats']['blockers']} blockers)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
