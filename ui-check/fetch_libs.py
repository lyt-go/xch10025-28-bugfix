#!/usr/bin/env python3
"""非 root 拉取 Debian bookworm arm64 的 Chromium 运行库并解包到本地前缀。

用法: python3 fetch_libs.py pkg1 pkg2 ...
会下载 Packages 索引（缓存），按包名取最新版本的 .deb，用 dpkg-deb -x 解包到
/workspace/ui-check/libs。
"""
from __future__ import annotations

import gzip
import io
import lzma
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path("/workspace/ui-check")
DEBS = ROOT / "debs"
LIBS = ROOT / "libs"
IDX = ROOT / "apt-index"
DEBS.mkdir(parents=True, exist_ok=True)
LIBS.mkdir(parents=True, exist_ok=True)
IDX.mkdir(parents=True, exist_ok=True)

# 部分镜像只稳定提供 Packages.xz，统一用 xz 索引。
INDEXES = [
    ("bookworm", "https://deb.debian.org/debian/dists/bookworm/main/binary-arm64/Packages.xz"),
    ("bookworm-updates", "https://deb.debian.org/debian/dists/bookworm-updates/main/binary-arm64/Packages.xz"),
    ("bookworm-security", "https://deb.debian.org/debian-security/dists/bookworm-security/main/binary-arm64/Packages.xz"),
]


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "lib-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def load_indexes() -> dict[str, dict]:
    """返回 package 名 -> {version, filename, source}（多个索引取版本最高）。"""
    pkgs: dict[str, dict] = {}
    for tag, url in INDEXES:
        cache = IDX / (tag + "-Packages.xz")
        if not cache.exists() or cache.stat().st_size < 1000:
            print(f"下载索引 {tag} ...")
            cache.write_bytes(fetch(url))
        raw = cache.read_bytes()
        text = lzma.decompress(raw).decode("utf-8", errors="replace")
        for stanza in re.split(r"\n\n+", text):
            if not stanza.strip():
                continue
            fields: dict[str, str] = {}
            last_key = None
            for line in stanza.splitlines():
                if line[0].isspace():
                    if last_key:
                        fields[last_key] += " " + line.strip()
                else:
                    if ":" in line:
                        k, v = line.split(":", 1)
                        fields[k.strip()] = v.strip()
                        last_key = k.strip()
            name = fields.get("Package")
            fn = fields.get("Filename")
            ver = fields.get("Version", "0")
            if not name or not fn:
                continue
            old = pkgs.get(name)
            if old is None or _ver_key(ver) > _ver_key(old["version"]):
                pkgs[name] = {"version": ver, "filename": fn, "source": tag}
    print(f"索引共 {len(pkgs)} 个包")
    return pkgs


def _ver_key(v: str) -> tuple:
    # 粗略版本比较：按数字/点分段
    parts = re.split(r"[.~:-]", v)
    return tuple(int(p) if p.isdigit() else 0 for p in parts)


def main(names: list[str]) -> int:
    pkgs = load_indexes()
    for name in names:
        info = pkgs.get(name)
        if info is None:
            print(f"!! 索引中找不到包 {name}")
            return 2
        deb_path = DEBS / f"{name}_{info['version']}.deb"
        if not deb_path.exists():
            url = "https://deb.debian.org/debian/" + info["filename"] if not info["filename"].startswith("../") \
                else "https://deb.debian.org/debian/" + info["filename"].replace("../", "")
            # security 索引的 Filename 形如 pool/updates/main/...，主机是 debian-security
            if info["source"] == "bookworm-security":
                url = "https://deb.debian.org/debian-security/" + info["filename"]
            print(f"下载 {name} {info['version']} ({info['source']})")
            deb_path.write_bytes(fetch(url))
        else:
            print(f"已存在 {deb_path.name}")
        subprocess.run(["dpkg-deb", "-x", str(deb_path), str(LIBS)], check=True)
        print(f"解包 {name} -> {LIBS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
