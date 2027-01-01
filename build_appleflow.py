#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AppleFlow 聚合：抠 Kianuni/AppleFlow 的 QuantumultX 原生规则集（100% 零 MitM），
把「中文 Siri 直连」与「Apple Intelligence PCC 走美区」两类规则单独落盘
dist/apple-ai.list，供主配置 filter_remote 首条引用。

上游只提供 QX 版 Siri-Direct / Apple-PCC / Apple-AI-Ext / AppleFlow-All：
- Siri-Direct：guzzoni / siri / smoot 等必须 DIRECT，否则中文 Siri 报
  「我碰到了一点问题」、Spotlight 搜索失效；
- Apple-PCC：issuer / ropes / mask* / app.apple.com / apple-relay.* 必须走
  支持 UDP·QUIC 的海外节点，否则相册「高质量消除」报 PrivateCloudComputeError 32033；
  这些域名上游一律标 AppleAI —— 本仓库在 quantumultx.conf 里登记了同名策略组
  （static=AppleAI, proxy, direct），本脚本不改策略名，只做格式归一与去重。
- Apple-AI-Ext（OpenAI / Gemini / Anthropic / Grok）不并入：rules-merged.list 里
  blackmatrix7 的 OpenAI / Claude / Gemini 专项已覆盖同一批域名，重复引入只会让
  两处策略名打架。
"""
import re
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).parent / "dist"
RAW = "https://raw.githubusercontent.com/Kianuni/AppleFlow/main/rules/quantumultx/"

SOURCES = [
    ("Siri-Direct", RAW + "Siri-Direct.list"),
    ("Apple-PCC", RAW + "Apple-PCC.list"),
]

QX_TYPES = {"HOST", "HOST-SUFFIX", "HOST-KEYWORD", "HOST-WILDCARD",
            "IP-CIDR", "IP6-CIDR", "URL-REGEX", "GEOIP"}


def fetch(url, timeout=25, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "QuantumultX/1.5.3"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


def parse_line(line):
    """AppleFlow 的行格式：`HOST-SUFFIX,foo.apple.com,AppleAI // 中文注释`。
    先剥掉 ` //` 行内注释，再归一成 (类型, 域名, 策略) 或 None。"""
    s = re.sub(r"\s+//.*$", "", line.strip())
    if not s or s.startswith("#") or s.startswith(";"):
        return None
    parts = [p.strip() for p in s.split(",")]
    if len(parts) < 3:
        return None
    typ, value, pol = parts[0].upper(), parts[1].lower(), parts[2]
    if typ not in QX_TYPES or not value:
        return None
    if pol.upper() in ("DIRECT", "REJECT"):
        pol = pol.lower()
    return typ, value, pol


def main():
    staged, seen = [], set()
    for tag, url in SOURCES:
        try:
            txt = fetch(url)
        except Exception as e:  # noqa: BLE001
            print(f"  [FAIL] {tag}: {e}")
            sys.exit(1)  # 关键规则缺失宁可不推，也不要推一份掉了 Siri/PCC 的清单
        kept = 0
        for line in txt.splitlines():
            r = parse_line(line)
            if not r:
                continue
            key = (r[0], r[1])
            if key in seen:
                continue
            seen.add(key)
            staged.append(r)
            kept += 1
        print(f"  [OK] {tag}: {kept} 条")

    # 同策略内后缀收敛：父域已是 HOST-SUFFIX，子域规则纯冗余
    suffix_by_pol = {}
    for typ, val, pol in staged:
        if typ == "HOST-SUFFIX":
            suffix_by_pol.setdefault(pol, set()).add(val)
    out, dropped = [], 0
    for typ, val, pol in staged:
        if typ in ("HOST-SUFFIX", "HOST"):
            s = suffix_by_pol.get(pol, set())
            parts = val.split(".")
            hit = any(".".join(parts[k:]) in s for k in range(1, len(parts)))
            if hit:
                dropped += 1
                continue
        out.append((typ, val, pol))
    print(f"  [MIN] 同策略后缀收敛，剔除冗余子域 {dropped} 条")

    header = [
        "# NAME: Apple-AI (AppleFlow 零 MitM 分流)",
        "# DESC: 中文 Siri 直连 + Apple Intelligence PCC 走 AppleAI（美区）策略组",
        "# 上游: https://github.com/Kianuni/AppleFlow（MIT License）",
        "# 由 build_appleflow.py 生成；必须排在 rules-merged.list / 广告分片之前引用",
        "",
    ]
    lines = [f"{t},{v},{p}" for t, v, p in out]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "apple-ai.list").write_text("\n".join(header + lines) + "\n", encoding="utf-8")

    direct = sum(1 for _, _, p in out if p == "direct")
    print(f"\n合计 {len(lines)} 条（direct {direct} / AppleAI {len(lines) - direct}）"
          f" → dist/apple-ai.list, {(OUT / 'apple-ai.list').stat().st_size} B")


if __name__ == "__main__":
    main()
