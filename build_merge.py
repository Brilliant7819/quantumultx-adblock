#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""业务分流聚合：把主配置引用的第三方业务规则抓取、格式归一为 QX 原生，行内带策略，
合并进仓库单文件 dist/rules-merged.list。广告 reject 分片仍由 generator.py 维护。"""
import urllib.request, urllib.error, re, sys, time
from pathlib import Path

OUT = Path(__file__).parent / "dist"

# tag, url, policy, parser(qx/surge/yaml)
# 顺序即匹配优先级：专项/细分在前，大类/直连兜底在后。
# 同一域名只保留第一次出现的策略（见 dedupe_by_domain）：QX 对同名域会有
# HOST 优先于 HOST-SUFFIX 的类型抢占，多策略重复留着反而让落点不可预期。
MERGE_FILTERS = [
    ("OpenAI", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/OpenAI/OpenAI.list", "OpenAI", "qx"),
    ("Claude", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Claude/Claude.list", "💻 Ai", "qx"),
    ("Gemini", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Gemini/Gemini.list", "💻 Ai", "qx"),
    ("Copilot", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Copilot/Copilot.list", "💻 Ai", "qx"),
    ("BardAI", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/BardAI/BardAI.list", "💻 Ai", "qx"),
    ("Civitai", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Civitai/Civitai.list", "💻 Ai", "qx"),
    ("aiXcoder", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/aiXcoder/aiXcoder.list", "💻 Ai", "qx"),
    ("Telegram", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Telegram/Telegram.list", "✉️ Telegram", "qx"),
    ("Netflix", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Netflix/Netflix.list", "📺 Netflix", "qx"),
    ("YouTubeMusic", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/YouTubeMusic/YouTubeMusic.list", "🎬 YouTube", "qx"),
    ("Disney", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Disney/Disney.list", "💻 国外影视", "qx"),
    ("HBO", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/HBO/HBO.list", "💻 国外影视", "qx"),
    ("HBOHK", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/HBOHK/HBOHK.list", "💻 国外影视", "qx"),
    ("HBOUSA", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/HBOUSA/HBOUSA.list", "💻 国外影视", "qx"),
    ("HBOAsia", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/HBOAsia/HBOAsia.list", "💻 国外影视", "qx"),
    ("PrimeVideo", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/PrimeVideo/PrimeVideo.list", "💻 国外影视", "qx"),
    ("AmazonPrimeVideo", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/AmazonPrimeVideo/AmazonPrimeVideo.list", "💻 国外影视", "qx"),
    ("Dailymotion", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Dailymotion/Dailymotion.list", "💻 国外影视", "qx"),
    ("Twitch", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Twitch/Twitch.list", "💻 国外影视", "qx"),
    ("AppleTV", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/AppleTV/AppleTV.list", "💻 国外影视", "qx"),
    ("YouTube", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/YouTube/YouTube.list", "🎬 YouTube", "qx"),
    ("Spotify", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Spotify/Spotify.list", "国际媒体", "qx"),
    ("Google", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Google/Google.list", "美国节点", "qx"),
    ("GitHub", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/GitHub/GitHub.list", "全球加速", "qx"),
    ("Steam", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Steam/Steam.list", "全球加速", "qx"),
    ("Epic", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Epic/Epic.list", "全球加速", "qx"),
    ("PlayStation", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/PlayStation/PlayStation.list", "全球加速", "qx"),
    ("Nintendo", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Nintendo/Nintendo.list", "全球加速", "qx"),
    ("Xbox", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Xbox/Xbox.list", "全球加速", "qx"),
    ("Battle", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Battle/Battle.list", "全球加速", "qx"),
    ("Jetbrains", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Jetbrains/Jetbrains.list", "全球加速", "qx"),
    ("Apple", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Apple/Apple.list", "🍎 苹果服务", "qx"),
    ("Microsoft", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Microsoft/Microsoft.list", "direct", "qx"),
    ("NeteaseMusic", "https://raw.githubusercontent.com/GeQ1an/Rules/master/QuantumultX/Filter/Optional/Netease%20Music.list", "Netease Music", "qx"),
    ("Ai.yaml", "https://gist.githubusercontent.com/ddgksf2013/cb4121e8b5c5d865cc949cb8120320c4/raw/Ai.yaml", "💻 Ai", "yaml"),
    ("TikTok", "https://raw.githubusercontent.com/ConnersHua/RuleGo/master/Surge/Ruleset/Extra/Streaming/Video/TikTok.list", "全球加速", "surge"),
    ("WeChat", "https://raw.githubusercontent.com/ConnersHua/RuleGo/master/Surge/Ruleset/Extra/WeChat.list", "direct", "surge"),
    ("Hijacking", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Hijacking/Hijacking.list", "reject", "qx"),
    ("Direct+", "https://raw.githubusercontent.com/ConnersHua/RuleGo/master/Surge/Ruleset/Direct+.list", "direct", "surge"),
    ("!CN", "https://raw.githubusercontent.com/ConnersHua/RuleGo/master/Surge/Ruleset/Extra/Streaming/!CN.list", "国际媒体", "surge"),
    ("CN", "https://raw.githubusercontent.com/ConnersHua/RuleGo/master/Surge/Ruleset/Extra/Streaming/CN.list", "港台番剧", "surge"),
    ("GlobalMedia", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/GlobalMedia/GlobalMedia.list", "💻 国外影视", "qx"),
    ("Global", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Global/Global.list", "🌏 国外网站", "qx"),
    ("Proxy", "https://raw.githubusercontent.com/ConnersHua/RuleGo/master/Surge/Ruleset/Proxy.list", "全球加速", "surge"),
    ("China", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/China/China.list", "direct", "qx"),
    ("ChinaIPs", "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/ChinaIPs/ChinaIPs.list", "direct", "qx"),
]

SURGE_TYPE = {
    "DOMAIN": "HOST", "DOMAIN-SUFFIX": "HOST-SUFFIX", "DOMAIN-KEYWORD": "HOST-KEYWORD",
    "IP-CIDR": "IP-CIDR", "IP-CIDR6": "IP6-CIDR", "GEOIP": "GEOIP",
    "USER-AGENT": "USER-AGENT", "IP-ASN": "IP-ASN",
}
QX_TYPES = {"HOST", "HOST-SUFFIX", "HOST-KEYWORD", "HOST-WILDCARD", "IP-CIDR",
            "IP6-CIDR", "URL-REGEX"}

def fetch(url, timeout=25, retries=3):
    """带退避重试：上游偶发 504，一次失败会让整个策略组当天消失。"""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "QuantumultX/1.5.3"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries - 1:
                time.sleep(2 * (i + 1))
    raise last

def parse_line(line, policy, parser):
    """归一为 (qx_type, value, policy) 或 None。"""
    # 上游常把注释写在规则行内（`HOST-SUFFIX,smoot.apple.com // Spotlight,全球加速`），
    # 不剥掉的话域名会变成 `smoot.apple.com // Spotlight`，QX 当成非法行整条丢弃，
    # 这类行会连带把后面的策略一起带偏（曾出现 9 条坏行）。
    s = re.sub(r"\s+//.*$", "", line.strip())
    if not s or s.startswith("#") or s.startswith("!") or s.startswith("- "):
        if s.startswith("- "):
            s = s[2:].strip()
        else:
            return None
    if s.startswith("payload:") or s.lower().startswith("hostname"):
        return None
    parts = [p.strip() for p in s.split(",")]
    if len(parts) < 2:
        return None
    typ = parts[0].upper()
    value = parts[1].strip()
    if parser == "surge" or parser == "yaml":
        typ = SURGE_TYPE.get(typ)
        if not typ:
            return None
        pol = policy
    else:  # qx 原生：强制使用主配置登记的策略组（源文件第三段只是作者占位 tag）
        if typ not in QX_TYPES:
            return None
        pol = policy
    if not value:
        return None
    return typ, value, pol

# 少数服务的关键域被上游的大类清单抢走（同一域名在多个源里策略不同），
# 这里按「域名 → 策略」强制钉死，优先级高于任何源。
POLICY_PATCH = {
    "githubcopilot.com": "💻 Ai",
    "api.githubcopilot.com": "💻 Ai",
    "copilot.microsoft.com": "💻 Ai",
    "tv.apple.com": "💻 国外影视",
    "music.youtube.com": "🎬 YouTube",
    "chatgpt.com": "OpenAI",
    "claude.ai": "💻 Ai",
    # snssdk.com 同时被 blackmatrix7 GlobalMedia 当成海外媒体（💻 国外影视 默认走 proxy），
    # 但抖音主接口 aweme.snssdk.com / aweme-hl.snssdk.com、长连接 frontier.snssdk.com、
    # 设备注册 gurd.snssdk.com 全在它下面。抖音不支持代理，走 proxy 会「请检查网络，点击刷新」。
    # 国内抖音用直连，国际版走 isnssdk.com / tiktokv.com，不受影响。
    "snssdk.com": "direct",
    # Apple 智能 PCC 与隐私中继：黑名单里的上游（GlobalMedia 等）把这些域标成「全球加速」，
    # 但 PCC OHTTP 要走支持 UDP·QUIC 的海外节点，且必须早于 Apple 大类的 DIRECT 命中，
    # 否则相册「高质量消除」报 PrivateCloudComputeError 32033。AppleAI 策略组见主配置。
    "apple-relay.apple.com": "AppleAI",
    "apple-relay.cloudflare.com": "AppleAI",
    "apple-relay.fastly-edge.com": "AppleAI",
    "apple-relay.akamaized.net": "AppleAI",
    "apple-relay.mask.apple-dns.net": "AppleAI",
    "apple-carry-relay.cloudflare.com": "AppleAI",
    "cp4.cloudflare.com": "AppleAI",
    "gspe1-ssl.ls.apple.com": "AppleAI",
    "api-siri-prod.apple.com": "AppleAI",
    "smp-device-content.apple.com": "AppleAI",
    "issuer.apple.com": "AppleAI",
    "ropes.apple.com": "AppleAI",
    "app.apple.com": "AppleAI",
    "mask.icloud.com": "AppleAI",
    "mask-h2.icloud.com": "AppleAI",
    "mask-api.icloud.com": "AppleAI",
    # 中文 Siri / Spotlight 必须真 IP 直连（走代理会「我碰到了一点问题」）
    "guzzoni.apple.com": "direct",
    "siri.apple.com": "direct",
    "smoot.apple.com": "direct",
}


def dedupe_by_domain(rules):
    """同一域名只留一条。以出现顺序为准（专项在前），消掉多策略抢占，
    并强制套用 POLICY_PATCH。"""
    owner = {}
    out, dropped = [], 0
    for typ, val, pol in rules:
        key = val.lower()
        pol = POLICY_PATCH.get(key, pol)
        if key in owner:
            dropped += 1
            continue
        owner[key] = pol
        out.append((typ, val, pol))
    print(f"  [DEDUP] 同域多策略合并，剔除重复 {dropped} 条（唯一域名 {len(owner)} 个）")
    return out


def minimize_same_policy(rules):
    """同一策略内做后缀收敛：父域已是 HOST-SUFFIX 时，子域规则纯冗余。
    只在本策略集合内比较，多策略（专项优先）顺序不受影响，语义零变化。
    rules: [(typ, value, pol)] 保持原顺序。"""
    suffix_by_pol = {}
    for typ, val, pol in rules:
        if typ == "HOST-SUFFIX":
            suffix_by_pol.setdefault(pol, set()).add(val.lower())
    out, dropped = [], 0
    for typ, val, pol in rules:
        if typ in ("HOST-SUFFIX", "HOST"):
            s = suffix_by_pol.get(pol, set())
            parts = val.lower().split(".")
            hit = any(".".join(parts[k:]) in s for k in range(1, len(parts)))
            # HOST-SUFFIX 自身不与自己比较：父域必须严格更短
            if typ == "HOST":
                hit = hit or val.lower() in s
            if hit:
                dropped += 1
                continue
        out.append((typ, val, pol))
    print(f"  [MIN] 同策略后缀收敛，剔除冗余子域规则 {dropped} 条")
    return out


def main():
    seen = set()
    out_lines = []
    staged = []
    stat = {}
    for tag, url, policy, parser in MERGE_FILTERS:
        try:
            txt = fetch(url)
        except Exception as e:
            print(f"  [FAIL] {tag}: {e}")
            stat[tag] = -1
            continue
        kept = 0
        for line in txt.splitlines():
            r = parse_line(line, policy, parser)
            if not r:
                continue
            typ, value, pol = r
            key = (typ, value.lower(), pol)
            if key in seen:
                continue
            seen.add(key)
            staged.append((typ, value, pol))
            kept += 1
        stat[tag] = kept
        print(f"  [OK] {tag}: {kept} 条 ({parser})")
    staged = dedupe_by_domain(staged)
    staged = minimize_same_policy(staged)
    out_lines = [f"{t},{v},{p}" for t, v, p in staged]
    header = [
        "# NAME: Rules-Merged (自建业务分流聚合)",
        "# DESC: %d 个上游业务规则集合并，行内自带策略；QX 原生格式，opt-parser=false" % len(MERGE_FILTERS),
        "# 由 build_merge.py 生成；广告 reject 分片见 dist/qx/",
        "",
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "rules-merged.list").write_text("\n".join(header + out_lines) + "\n", encoding="utf-8")
    print(f"\n合计 {len(out_lines)} 条 → dist/rules-merged.list")
    print(f"体积: { (OUT / 'rules-merged.list').stat().st_size } B")

if __name__ == "__main__":
    main()
