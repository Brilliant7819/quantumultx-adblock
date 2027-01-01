#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台模块本地化裁剪：主配置 [rewrite_remote] 里 opt-parser=true 的 sooyaaabo/Egern
.module 是外部文件，QX 只能整份引用、不能按行禁用；上游模块里 script-path= 指向的脚本
有的已经失效（如 loon.103516.xyz 已停止解析），QX 预下载脚本会报错。
本脚本每天抓一次 8 个模块原文，把死脚本行注释掉，落盘 dist/modules/<name>.module，
主配置改引仓内副本（仍然 opt-parser=true，由 QX 在线解析器把 Egern 语法转成 QX）。"""
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT))
import generator as G
from build_rewrite import DEAD_HOSTS

MODULES = {
    "TencentVideo": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/TencentVideo.module",
    "WeChat": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/WeChat.module",
    "123Pan": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/123Pan.module",
    "Taobao": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Taobao.module",
    "CoolApk": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/CoolApk.module",
    "BaiduNetDisk": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/BaiduNetDisk.module",
    "Pinduoduo": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Pinduoduo.module",
    "Jingdong": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Jingdong.module",
}

SCRIPT_RE = re.compile(r"script-path=([^,\s]+)")


def script_url(line):
    """取一行 [Script] 里的 script-path URL；没有返回 None。"""
    m = SCRIPT_RE.search(line)
    return m.group(1) if m else None


def is_dead(url):
    """死脚本判定：域名在 DEAD_HOSTS / DNS 解析失败 / HTTP 404 或 410。
    403（如 kelee.one 对机房 IP 的 Cloudflare 拦截）不算死，真实设备能拉到。"""
    host = url.split("/")[2].split(":")[0].lower()
    if host in DEAD_HOSTS:
        return True
    return G._script_http_status(url) in (404, 410)


def main():
    mod_dir = DIST / "modules"
    mod_dir.mkdir(parents=True, exist_ok=True)
    total_dropped = 0
    for name, url in MODULES.items():
        try:
            txt = G.fetch(url)
        except Exception as e:  # noqa: BLE001
            print(f"  [FAIL] {name}: {e}")
            continue
        out, dropped = [], []
        for line in txt.splitlines():
            if not line.lstrip().startswith("#") and "script-path=" in line:
                u = script_url(line)
                if u and is_dead(u):
                    dropped.append(u)
                    # 保留一行说明（不含 script-path= 词元，避免解析器误扫）；原规则整行注释掉
                    label = line.split("=", 1)[0].strip().lstrip("#").strip()
                    out.append(f"# [build_modules 已剔除死脚本] {label} -> {u}")
                    continue
            out.append(line)
        (mod_dir / f"{name}.module").write_text("\n".join(out) + "\n", encoding="utf-8")
        total_dropped += len(dropped)
        print(f"  [OK] {name}.module: {len(out)} 行，剔除死脚本 {len(dropped)} 条")
        for u in dropped:
            print(f"         - {u}")
    print(f"\n合计剔除死脚本 {total_dropped} 条 → dist/modules/")


if __name__ == "__main__":
    main()
