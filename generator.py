#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QuantumultX 广告资源自动生成器 (v2 · 多源聚合)
================================================
每天定时拉取多个上游广告资源，聚合去重，生成：
  对外交付（进仓库，QX 直接引用）：
  - dist/qx/adblock-01..11.list 广告分流分片（QX 原生，opt-parser=false）
  - dist/clash-adblock.list     Clash 规则集（DOMAIN-SUFFIX，rule-providers 用）
  - dist/splash-killer.js       脚本本体（rewrite-merged.conf 的 script-response-body 引用）
  聚合中间产物（不进仓库，仅在同一次 CI 运行内供 build_rewrite.py 消费）：
  - dist/adblock-splash.conf / adblock-feed.conf / adblock-script.conf
  - dist/unlock-merged.conf
  - dist/README.md              使用说明 + 时间戳 + 统计
  说明：不再生成 dist/splash-killer.list（与 qx/ 分片内容完全相同，13MB 无人引用）。

上游源（多源聚合，可在线访问的才会合并，死链自动跳过）：
  - anti-AD            ~10 万条广告域名（每日更新，最强覆盖）
  - hwind2021          Splash-Killer 开屏 SDK + 重写规则 + 脚本
  - NobyDa             AdRule.list 补充广告域名

用法：
  python generator.py                 # 全部生成
  python generator.py --check-only    # 只检测上游可达性，不写文件
"""
import os
import re
import sys
import time
import json
import urllib.request
import urllib.error
import socket
from pathlib import Path
from collections import OrderedDict

OUT = Path(__file__).parent / "dist"

# ========== 多源上游定义 ==========
# 分流域名源：返回域名集合
FILTER_SOURCES = {
    # anti-ad-quanx 与 anti-ad-surge 是同一份数据的两种排版，只需一份（原先两份都拉，白跑 10 万行）
    "anti-ad-quanx": "https://raw.githubusercontent.com/privacy-protection-tools/anti-AD/master/anti-ad-quanx.txt",
    "nobyda-adrule": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/AdRule.list",
    "hwind-splash-killer": "https://raw.githubusercontent.com/hwind2021/QuantumultX-AdBlock-CN/main/quantumultx/filter/Splash-Killer.list",
    "hwind-antihijack": "https://raw.githubusercontent.com/hwind2021/QuantumultX-AdBlock-CN/main/quantumultx/filter/AdBlock-AntiHijack.list",
    "hwind-privacy": "https://raw.githubusercontent.com/hwind2021/QuantumultX-AdBlock-CN/main/quantumultx/filter/AdBlock-Privacy.list",
    "hwind-blockhttpdns": "https://raw.githubusercontent.com/hwind2021/QuantumultX-AdBlock-CN/main/quantumultx/filter/BlockHttpDNS.list",
    # 国际源（Adblock Plus 语法 ||domain^）
    "easylistchina": "https://raw.githubusercontent.com/easylist/easylistchina/master/easylistchina.txt",
    "easylist-intl": "https://easylist.to/easylist/easylist.txt",
    "easyprivacy": "https://easylist.to/easylist/easyprivacy.txt",
    "adguard-base": "https://filters.adtidy.org/extension/ublock/filters/1.txt",
    "adguard-mobile": "https://filters.adtidy.org/extension/ublock/filters/11.txt",
    "adguard-annoyance": "https://filters.adtidy.org/extension/ublock/filters/14.txt",
    "adguard-social": "https://filters.adtidy.org/extension/ublock/filters/2.txt",
    "adguard-tracking": "https://filters.adtidy.org/extension/ublock/filters/3.txt",
    "adguard-gaming": "https://filters.adtidy.org/extension/ublock/filters/15.txt",
    "adguard-chinese": "https://filters.adtidy.org/extension/ublock/filters/224.txt",
    "adguard-annoyance2": "https://filters.adtidy.org/extension/ublock/filters/6.txt",
    # hosts 格式源（0.0.0.0 domain / 127.0.0.1 domain）
    "stevenblack": "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
    "1hosts": "https://raw.githubusercontent.com/badmojr/1Hosts/master/Lite/hosts.txt",
    "peterlowe": "https://pgl.yoyo.org/adservers/serverlist.php?hostformat=hosts&showintro=0&mimetype=plaintext",
}

# 这些源用 ABP 语法解析（||domain^），其余用 parse_domains
ABP_SOURCES = {"easylistchina", "easylist-intl", "easyprivacy", "adguard-base", "adguard-mobile",
               "adguard-annoyance", "adguard-social", "adguard-tracking", "adguard-gaming",
               "adguard-chinese", "adguard-annoyance2"}

# 这些源是 hosts 格式（0.0.0.0 domain / 127.0.0.1 domain），用 parse_hosts
HOSTS_SOURCES = {"stevenblack", "1hosts", "peterlowe"}

# 重写层源：返回原始规则文本（末尾自动补 hostname）
REWRITE_SOURCES = {
    "adblock_splash": "https://raw.githubusercontent.com/hwind2021/QuantumultX-AdBlock-CN/main/quantumultx/rewrite/AdBlock-Splash.conf",
    "adblock_feed": "https://raw.githubusercontent.com/hwind2021/QuantumultX-AdBlock-CN/main/quantumultx/rewrite/AdBlock-Feed.conf",
}

# 脚本层源
SCRIPT_SOURCES = {
    "adblock_script": "https://raw.githubusercontent.com/hwind2021/QuantumultX-AdBlock-CN/main/quantumultx/rewrite/AdBlock-Script.conf",
}

# 脚本本体（只保留被 rewrite-merged.conf 实际引用的 splash-killer.js）
SCRIPTS = {
    "splash-killer.js": "https://raw.githubusercontent.com/hwind2021/QuantumultX-AdBlock-CN/main/quantumultx/script/splash-killer.js",
}

# ========== 解锁模块（破解功能脚本，远程引用，每日验证可达性，死链自动剔除）==========
# sooyaaabo/Egern 45 个
UNLOCK_SOOYA = {
    "RevenueCat": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/RevenueCat.module",
    "Bilibili": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Bilibili.module",
    "QQMusic": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/QQMusic.module",
    "NeteaseMusic": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/NeteaseMusic.module",
    "Spotify": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Spotify.module",
    "KuwoMusic": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/KuwoMusic.module",
    "YoukuVideo": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/YoukuVideo.module",
    "IQIYI": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/IQIYI.module",
    "MangoTV": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/MangoTV.module",
    "HimalayaFM": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/HimalayaFM.module",
    "Zhihu": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Zhihu.module",
    "RedNote": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/RedNote.module",
    "Keep": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Keep.module",
    "Fenbi": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Fenbi.module",
    "Railway12306": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Railway12306.module",
    "DiDi": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/DiDi.module",
    "QuarkBrowser": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/QuarkBrowser.module",
    "ThunderCloudDisk": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/ThunderCloudDisk.module",
    "BodianMusic": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/BodianMusic.module",
    "SodaMusic": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/SodaMusic.module",
    "Listenify": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Listenify.module",
    "VVebo": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/VVebo.module",
    "Weibo": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Weibo.module",
    "Soul": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Soul.module",
    "LuckinCoffee": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/LuckinCoffee.module",
    "Cainiao": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Cainiao.module",
    "Alipan": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Alipan.module",
    "BaiduTieba": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/BaiduTieba.module",
    "ColorfulCloudsWeatherPro": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/ColorfulCloudsWeatherPro.module",
    "QQ": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/QQ.module",
    "IThome": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/IThome.module",
    "HUPU": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/HUPU.module",
    "Ezviz": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Ezviz.module",
    "Fanshu": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Fanshu.module",
    "KDocs": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/KDocs.module",
    "ChinaMobile": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/ChinaMobile.module",
    "ChinaUnicom": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/ChinaUnicom.module",
    "Bank": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Bank.module",
    "Amap": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Amap.module",
    "Goofish": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Goofish.module",
    "smzdm": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/smzdm.module",
    "iTunes": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/iTunes.module",
    "Google": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/Google.module",
    "YouTube": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/YouTube.module",
    "AppRaven": "https://github.com/sooyaaabo/Egern/raw/refs/heads/main/Module/AppRaven.module",
}

# BOBOLAOSHIV 20 个
UNLOCK_BOBOLA = {
    "AdGuard": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/AdGuard/AdGuard.conf",
    "Audiomack": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Audiomack/Audiomack.conf",
    "Boom": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Boom/Boom.conf",
    "FilmicPro": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/FilmicPro/FilmicPro.conf",
    "Filmix": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Filmix/Filmix.conf",
    "IFTTT": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/IFTTT/IFTTT.conf",
    "LeicaLUX": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/LeicaLUX/LeicaLUX.conf",
    "MIX": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/MIX/MIX.conf",
    "MuBu": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/MuBu/MuBu.conf",
    "Notability": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Notability/Notability.conf",
    "Perfect365": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Perfect365/Perfect365.conf",
    "Photomator": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Photomator/Photomator.conf",
    "ProCamera": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/ProCamera/ProCamera.conf",
    "Snailsleep": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Snailsleep/Snailsleep.conf",
    "WPS": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/WPS/WPS.conf",
    "iLovePDF": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/iLovePDF/iLovePDF.conf",
    "GunDongJiePing": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/GunDongJiePing/GunDongJiePing.conf",
    "Picsart": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Picsart/Picsart.conf",
    "CamScanner": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/CamScanner/CamScanner.conf",
    "Goodnotes6": "https://raw.githubusercontent.com/BOBOLAOSHIV587/Rules/main/JS/Goodnotes6/Goodnotes6.conf",
}

# 平铺 QX 格式解锁/去广告模块（无 [rewrite_local] 头，直接收集所有 " url " 行）
UNLOCK_QX_FLAT = {
    # app2smile（应用去广告/解锁，QX 格式）
    "app2smile-spotify": "https://raw.githubusercontent.com/app2smile/rules/master/module/spotify.conf",
    "app2smile-bilibili": "https://raw.githubusercontent.com/app2smile/rules/master/module/bilibili-qx.conf",
    "app2smile-zhihu": "https://raw.githubusercontent.com/app2smile/rules/master/module/zhihu.conf",
    "app2smile-qidian": "https://raw.githubusercontent.com/app2smile/rules/master/module/qidian.conf",
    "app2smile-qqnews": "https://raw.githubusercontent.com/app2smile/rules/master/module/qqnews.conf",
    "app2smile-tieba": "https://raw.githubusercontent.com/app2smile/rules/master/module/tieba-qx.conf",
    "app2smile-vgtime": "https://raw.githubusercontent.com/app2smile/rules/master/module/vgtime.conf",
    "app2smile-youtube": "https://raw.githubusercontent.com/app2smile/rules/master/module/youtube-qx.conf",
    "app2smile-adsense": "https://raw.githubusercontent.com/app2smile/rules/master/module/adsense.conf",
    # NobyDa（去广告/VIP，QX 格式，无 section 头）
    "nobyda-js": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/Js.conf",
    "nobyda-testflight": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/TestFlightDownload.conf",
}

# NobyDa/File 裸脚本（头部注释内嵌 QX [rewrite_local] 规则 + [mitm] hostname，自动提取）
UNLOCK_NOBYDA_FILE = {
    "nobyda-file-91": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/File/91.js",
    "nobyda-file-wechat": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/File/Wechat.js",
    "nobyda-file-zymh": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/File/Zymh.js",
    "nobyda-file-vsco": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/File/vsco.js",
    "nobyda-file-wnyd": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/File/wnyd.js",
    "nobyda-file-xjsp": "https://raw.githubusercontent.com/NobyDa/Script/master/QuantumultX/File/xjsp.js",
}

# NobyDa/File 脚本头部缺少 [mitm] 时手动补 hostname（如 91.js 只有 Surge force-http-engine-hosts）
NOBYDA_FILE_HOST_SUPPLEMENT = {
    "nobyda-file-91": ["my10api.com", "my10api.tips", "my10api.app", "my10api.xyz"],
}

# ========== 原作者致谢 ==========
# 每个源 tag → (作者/仓库, 仓库链接, 说明)。用于生成 dist/CREDITS.md + 文件头部致谢。
# 自动检索发现的动态源（sources.json）无需在此登记，作者直接从仓库 owner 推导。
CREDIT_NOTES = {
    # 广告域名源
    "anti-ad-quanx": ("privacy-protection-tools/anti-AD", "https://github.com/privacy-protection-tools/anti-AD", "国内最强广告拦截清单（每日更新）"),
    "anti-ad-surge": ("privacy-protection-tools/anti-AD", "https://github.com/privacy-protection-tools/anti-AD", "anti-AD Surge 格式"),
    "nobyda-adrule": ("NobyDa/Script", "https://github.com/NobyDa/Script", "去广告规则补充"),
    "hwind-splash-killer": ("hwind2021/QuantumultX-AdBlock-CN", "https://github.com/hwind2021/QuantumultX-AdBlock-CN", "开屏 SDK 拦截"),
    "hwind-antihijack": ("hwind2021/QuantumultX-AdBlock-CN", "https://github.com/hwind2021/QuantumultX-AdBlock-CN", "防劫持"),
    "hwind-privacy": ("hwind2021/QuantumultX-AdBlock-CN", "https://github.com/hwind2021/QuantumultX-AdBlock-CN", "隐私追踪"),
    "hwind-blockhttpdns": ("hwind2021/QuantumultX-AdBlock-CN", "https://github.com/hwind2021/QuantumultX-AdBlock-CN", "HTTPDNS 拦截"),
    "easylistchina": ("easylist/easylistchina", "https://github.com/easylist/easylistchina", "EasyList 中国版"),
    "easylist-intl": ("easylist/easylist", "https://github.com/easylist/easylist", "EasyList 国际"),
    "easyprivacy": ("easylist/easylist", "https://github.com/easylist/easylist", "EasyPrivacy 隐私追踪"),
    "adguard-base": ("AdguardTeam/AdguardFilters", "https://github.com/AdguardTeam/AdguardFilters", "AdGuard 基础过滤"),
    "adguard-mobile": ("AdguardTeam/AdguardFilters", "https://github.com/AdguardTeam/AdguardFilters", "AdGuard 移动端"),
    "adguard-annoyance": ("AdguardTeam/AdguardFilters", "https://github.com/AdguardTeam/AdguardFilters", "AdGuard 恼人元素"),
    "adguard-social": ("AdguardTeam/AdguardFilters", "https://github.com/AdguardTeam/AdguardFilters", "AdGuard 社交"),
    "adguard-tracking": ("AdguardTeam/AdguardFilters", "https://github.com/AdguardTeam/AdguardFilters", "AdGuard 追踪"),
    "adguard-gaming": ("AdguardTeam/AdguardFilters", "https://github.com/AdguardTeam/AdguardFilters", "AdGuard 游戏"),
    "adguard-chinese": ("AdguardTeam/AdguardFilters", "https://github.com/AdguardTeam/AdguardFilters", "AdGuard 中文"),
    "adguard-annoyance2": ("AdguardTeam/AdguardFilters", "https://github.com/AdguardTeam/AdguardFilters", "AdGuard 恼人元素(过滤6)"),
    "stevenblack": ("StevenBlack/hosts", "https://github.com/StevenBlack/hosts", "国际广告/恶意域名 hosts"),
    "1hosts": ("badmojr/1Hosts", "https://github.com/badmojr/1Hosts", "1Hosts Lite hosts"),
    "peterlowe": ("pgl.yoyo.org", "https://pgl.yoyo.org/adservers/", "Peter Lowe 广告服务器列表"),
    # 重写/脚本层
    "adblock_splash": ("hwind2021/QuantumultX-AdBlock-CN", "https://github.com/hwind2021/QuantumultX-AdBlock-CN", "开屏广告重写"),
    "adblock_feed": ("hwind2021/QuantumultX-AdBlock-CN", "https://github.com/hwind2021/QuantumultX-AdBlock-CN", "信息流/弹窗重写"),
    "adblock_script": ("hwind2021/QuantumultX-AdBlock-CN", "https://github.com/hwind2021/QuantumultX-AdBlock-CN", "脚本层去广告"),
    # 解锁模块（按组登记，URL 不逐一列）
    "UNLOCK_BOBOLA": ("BOBOLAOSHIV587/Rules", "https://github.com/BOBOLAOSHIV587/Rules", "QX 原生解锁模块（20 个）"),
    "UNLOCK_SOOYA": ("sooyaaabo/Egern", "https://github.com/sooyaaabo/Egern", "Surge 转 QX 解锁模块（45 个）"),
    "UNLOCK_QX_FLAT": ("app2smile + NobyDa", "https://github.com/app2smile/rules", "平铺 QX 解锁模块（app2smile 9 + NobyDa 2）"),
    "UNLOCK_NOBYDA_FILE": ("NobyDa/Script", "https://github.com/NobyDa/Script", "NobyDa/File 裸脚本（6 个）"),
}


def repo_from_url(url):
    """从 raw URL 推导 GitHub 仓库 owner/repo，非 GitHub 源返回 None。"""
    m = re.match(r"https?://(?:raw\.)?githubusercontent?\.com/([^/]+)/([^/]+)", url)
    if m:
        return f"{m.group(1)}/{m.group(2)}"
    m2 = re.match(r"https?://github\.com/([^/]+)/([^/]+)", url)
    if m2:
        return f"{m2.group(1)}/{m2.group(2)}"
    return None


def load_dynamic_sources():
    """读取自动检索发现的源（dist/sources.json）。
    返回 (dyn_ad, dyn_ad_parser, dyn_unlock, dyn_unlock_format)。
    文件缺失/损坏返回空，失败源由调用方 try/except 跳过。"""
    dyn_ad, dyn_ad_parser = {}, {}
    dyn_unlock, dyn_unlock_format = {}, {}
    sp = OUT / "sources.json"
    if not sp.exists():
        return dyn_ad, dyn_ad_parser, dyn_unlock, dyn_unlock_format
    try:
        data = json.loads(sp.read_text(encoding="utf-8"))
    except Exception:
        return dyn_ad, dyn_ad_parser, dyn_unlock, dyn_unlock_format
    for s in data.get("ad", []):
        tag, url = s.get("tag"), s.get("url")
        if tag and url:
            dyn_ad[tag] = url
            dyn_ad_parser[tag] = s.get("parser", "plain")
    for s in data.get("unlock", []):
        tag, url = s.get("tag"), s.get("url")
        if tag and url:
            dyn_unlock[tag] = url
            dyn_unlock_format[tag] = s.get("format", "qx-flat")
    return dyn_ad, dyn_ad_parser, dyn_unlock, dyn_unlock_format


def gen_credits_md(dyn_ad, dyn_unlock):
    """生成 dist/CREDITS.md：汇总全部上游原作者致谢（静态 + 自动检索动态源）。
    同一仓库按分类合并为一行（去重），作者/主页优先用 CREDIT_NOTES，GitHub 源自动推导。"""
    groups = {}  # (category, author, repo) -> [descs]
    def add_group(dic, category, note_key=None):
        for tag, url in dic.items():
            note = CREDIT_NOTES.get(tag) or CREDIT_NOTES.get(note_key)
            if note:
                author, repo, desc = note
                link = repo  # CREDIT_NOTES 里是主页链接（GitHub 官网 / 上游官网）
            else:
                repo = repo_from_url(url)
                author = repo.split("/")[0] if repo else "原作者"
                link = url
                desc = ""
            key = (category, author, repo)
            groups.setdefault(key, [])
            if desc and desc not in groups[key]:
                groups[key].append(desc)
    add_group(FILTER_SOURCES, "广告域名")
    add_group(REWRITE_SOURCES, "广告重写")
    add_group(SCRIPT_SOURCES, "广告脚本")
    add_group(UNLOCK_BOBOLA, "解锁模块", "UNLOCK_BOBOLA")
    add_group(UNLOCK_SOOYA, "解锁模块", "UNLOCK_SOOYA")
    add_group(UNLOCK_QX_FLAT, "解锁模块", "UNLOCK_QX_FLAT")
    add_group(UNLOCK_NOBYDA_FILE, "解锁模块", "UNLOCK_NOBYDA_FILE")
    # 自动检索动态源：从 sources.json 读完整元数据（author/repo/desc）
    sp = OUT / "sources.json"
    if sp.exists():
        try:
            sj = json.loads(sp.read_text(encoding="utf-8"))
            for s in sj.get("ad", []):
                key = ("广告域名(自动检索)", s.get("author", "原作者"), s.get("repo", ""))
                groups.setdefault(key, [])
                if s.get("desc"):
                    groups[key].append(s["desc"])
            for s in sj.get("unlock", []):
                key = ("解锁模块(自动检索)", s.get("author", "原作者"), s.get("repo", ""))
                groups.setdefault(key, [])
                if s.get("desc"):
                    groups[key].append(s["desc"])
        except Exception:
            pass
    lines = ["# 原作者致谢（CREDITS）\n",
             "> 本仓库聚合了以下上游开源项目的成果。**在此向每一位原作者致谢！**\n",
             "> 由 generator.py 自动生成，随 Actions 每日更新。\n",
             "", "| 分类 | 原作者/仓库 | 说明 | 链接 |", "|---|---|---|---|"]
    for (category, author, repo), descs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        desc = "; ".join(descs) if descs else ""
        link = f"[{repo}]({repo})" if repo.startswith("http") else (repo or "—")
        lines.append(f"| {category} | {author} | {desc} | {link} |")
    return "\n".join(lines)


def surge_rule_to_qx(line):
    """把 Surge 的 [Script] / [URL Rewrite] 规则行转成 QX rewrite 规则。
    返回 (qx_line, ok)。
    """
    line = line.strip()
    if not line or line.startswith("#"):
        return None, False
    # 去掉 "名称 = " 前缀（名称可能含中文/{{{}}}，以 type= 或 pattern= 结尾才处理）
    m = re.match(r"^(.+?)\s*=\s*(type=.*)$", line)
    if m:
        line = m.group(2)
    # 去掉 {{{...}}} 占位符
    line = re.sub(r"\{\{\{[^}]*\}\}\}", "", line)
    m_type = re.search(r"type=(http-request|http-response)", line)
    m_pat = re.search(r"pattern=([^,]+)", line)
    m_script = re.search(r"script-path=([^,\s]+)", line)
    if not m_type or not m_pat or not m_script:
        return None, False
    typ = m_type.group(1)
    pat = m_pat.group(1).strip()
    script = m_script.group(1).strip()
    qx_type = {"http-request": "script-request-body", "http-response": "script-response-body"}.get(typ)
    if not qx_type:
        return None, False
    # 清理 pattern：去掉尾随无意义 ? 和悬空转义反斜杠（skin\? → skin\ 的残留 \，会使解析器报 invalid Line）
    pat = pat.rstrip("?").strip()
    pat = re.sub(r"\\+$", "", pat).strip()
    return f"{pat} url {qx_type} {script}", True


def surge_rewrite_reject_to_qx(line):
    """把 Surge [URL Rewrite] 的 reject 规则转 QX reject。"""
    line = line.strip()
    if not line or line.startswith("#"):
        return None, False
    m = re.match(r"^(.+?)\s*=\s*(.*)$", line)
    body = m.group(2) if m else line
    body = re.sub(r"\{\{\{[^}]*\}\}\}", "", body)
    m_pat = re.search(r"pattern=([^,]+)", body)
    if not m_pat:
        return None, False
    if "reject" in body.lower():
        pat = m_pat.group(1).strip().rstrip("?").strip()
        pat = re.sub(r"\\+$", "", pat).strip()
        return f"{pat} url reject", True
    return None, False


KNOWN_SECTIONS = {
    "script", "url rewrite", "rule", "mitm", "map local", "body rewrite", "header rewrite",
    "local dns", "host", "general", "rewrite", "rewrite local", "rewrite remote",
    "replication", "script", "task", "filter remote", "filter local",
    # 下划线变体（QX 原生）
    "rewrite_local", "rewrite_remote", "filter_local", "filter_remote", "task_local", "task_remote",
    "server_local", "server_remote", "http_backend", "dns", "policy",
}


def is_section(line):
    """判断一行是否为 section 头（已知 section 名，避免把 [模块名]xxx 误判）。"""
    s = line.strip()
    if not s.startswith("[") or not s.endswith("]"):
        return False
    inner = s[1:-1].strip().lower()
    return inner in KNOWN_SECTIONS


def extract_surge_mitm_hosts(text):
    """从 Surge [MITM] 提取 hostname（处理 %APPEND% 前缀，净化非法项）。"""
    hosts = set()
    for line in text.splitlines():
        line = line.strip()
        if line.lower().startswith("hostname"):
            val = line.split("=", 1)[1] if "=" in line else ""
            val = val.replace("%APPEND%", "").strip()
            for h in val.split(","):
                s = sanitize_hostname(h)
                if s:
                    hosts.add(s)
    return hosts


def extract_qx_flat(txt):
    """提取平铺 QX 重写模块的规则行 + hostname（无 [rewrite_local] 头，直接收集所有 " url " 行）。
    规则行必须以 ^ 开头（真 QX 正则规则，避免把代码里的 " url " 子串误判）。
    返回 (rules, hosts)。"""
    rules = []
    hosts = set()
    for line in txt.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        # 真 QX 规则：以 ^ 开头且含 " url "（排除 var url = $request.url 之类代码子串）
        if s.startswith("^") and " url " in s:
            rules.append(s)
        elif s.lower().startswith("hostname"):
            val = s.split("=", 1)[1] if "=" in s else ""
            for h in val.split(","):
                s2 = sanitize_hostname(h)
                if s2:
                    hosts.add(s2)
    return rules, hosts


def gen_unlock_merged(bobola_lines, sooya_rule_lines, yqc_rule_lines, all_hosts, repo_raw):
    """合并所有解锁模块为单个 QX conf（rewrite_local + mitm hostname）。"""
    bobola_lines = filter_live_scripts(clean_rewrite_rules(bobola_lines))
    sooya_rule_lines = filter_live_scripts(clean_rewrite_rules(sooya_rule_lines))
    yqc_rule_lines = filter_live_scripts(clean_rewrite_rules(yqc_rule_lines))
    out = [
        "# NAME: Unlock-Merged (自建聚合)",
        "# DESC: 90+ 解锁/去广告模块合并（BOBOLAOSHIV + app2smile + NobyDa + sooyaaabo + yqc007 + 自动检索）",
        "# 由 generator.py 自动生成，QX 一键引用",
        "# 原作者致谢: 见 dist/CREDITS.md",
        "",
        "[rewrite_local]",
        "# ===== BOBOLAOSHIV + app2smile + NobyDa（原生 QX 格式）=====",
    ]
    out += bobola_lines
    out += ["", "# ===== sooyaaabo（Surge 转 QX）====="]
    out += sooya_rule_lines
    out += ["", "# ===== yqc007（裸脚本头部内嵌 QX 规则）====="]
    out += yqc_rule_lines
    out += ["", "[mitm]"]
    out.append("hostname = " + ", ".join(sorted(all_hosts)))
    return "\n".join(out)


# ===== yqc007 裸脚本解锁（头部内嵌 QX 规则自动提取）=====
YQC007_API = "https://api.github.com/repos/yqc007/QuantumultX/contents"
YQC007_HTML_TREE = "https://github.com/yqc007/QuantumultX/tree/master"
YQC007_RAW = "https://raw.githubusercontent.com/yqc007/QuantumultX/master/"

# QX [rewrite_local] 支持的 action 白名单（完整）。排除 Surge/Loon 专属：script-analyze-echo-response、reject-array 等。
QX_REWRITE_ACTIONS = {
    "script-request-header", "script-request-body",
    "script-response-header", "script-response-body",
    "script-error-response", "script-echo-response",
    "reject", "reject-200", "reject-403", "reject-404", "reject-406",
    "reject-408", "reject-410", "reject-451", "reject-img", "reject-dict",
    "302", "307", "request-header", "response-header",
}


KNOWN_TLDS = {
    "com", "cn", "net", "org", "io", "co", "me", "cc", "tv", "xyz", "top", "vip", "fun",
    "app", "mobi", "info", "biz", "site", "online", "tech", "store", "cloud", "dev", "pro",
    "live", "life", "world", "plus", "club", "shop", "art", "work", "news", "media", "video",
    "music", "link", "ltd", "group", "team", "space", "icu", "xin", "wang", "gov", "edu",
    "mil", "int", "asia", "fm", "im", "ly", "to", "name", "ren", "ink", "wiki", "design",
    "agency", "digital", "email", "gg", "je", "la", "vc", "ws", "pw", "tk", "nu", "run",
    "one", "two", "six", "red", "blue", "gold", "cool", "best", "love", "wine", "beer",
}

# 已知占位/垃圾域名（源模块里的占位符或明显非法碎片），直接剔除
GARBAGE_HOSTS = {
    "example.com", "example.org", "example.net",
    "localhost", "s.com", "mt.com", "tx.com", "hlw.d",
    "api.meiease", "api.picsart", "h5.you",
    "api.example.com", "www.example.com",
}


def sanitize_hostname(h):
    """净化 hostname：去端口、去错位通配符/问号、去前导 -、去纯 IP、校验真实 TLD、剔垃圾；
    返回合法域名或 None。"""
    h = (h or "").strip().lower().rstrip(".")
    if not h:
        return None
    h = re.sub(r":\d+$", "", h)  # 去端口
    if h.startswith("*."):
        body = h[2:]
        if re.fullmatch(r"[a-z0-9]([a-z0-9\-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9\-]*[a-z0-9])?)+", body):
            if _valid_tld(body):
                return h  # 合法通配子域，保留
        return sanitize_hostname(body)
    h = h.replace("*", "").replace("?", "")  # 去错位通配符/问号
    h = h.lstrip("-")
    h = re.sub(r"\.{2,}", ".", h).strip(".")
    if not re.fullmatch(r"[a-z0-9]([a-z0-9\-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9\-]*[a-z0-9])?)+", h):
        return None
    # 拒绝纯 IP
    if all(re.fullmatch(r"\d+", lab) for lab in h.split(".")):
        return None
    # 校验真实 TLD
    if not _valid_tld(h):
        return None
    # 剔垃圾/占位域名
    if h in GARBAGE_HOSTS:
        return None
    return h


def _valid_tld(domain):
    """校验域名最后一段是真实 TLD（2 字母 ccTLD 或已知 TLD）。"""
    last = domain.rsplit(".", 1)[-1] if "." in domain else domain
    return (len(last) == 2 and last.isalpha()) or last in KNOWN_TLDS


def _js_regex_valid(pat):
    """检查 pattern 是否为 QX/JavaScript 合法正则。
    QX 用 JS 正则引擎：不支持 (?i) 内联旗标，也不支持 lookbehind。
    一条非法正则会让整份远程重写解析失败。"""
    if re.search(r"\(\?<[=!]", pat):
        return False
    test = re.sub(r"\(\?[imsx]+\)", "", pat)
    try:
        re.compile(test)
        return True
    except re.error:
        return False


_SURGE_INLINE_OPT = re.compile(
    r"(?:^|[\s,，;；]+)(?:requires-body|binary-body-mode|max-size|timeout|script-path|pattern|ability|argument)\s*=\s*\S+",
    re.I,
)


def _scrub_rewrite_pattern(pat):
    """把漏进 pattern 的 Surge 参数和全角标点清掉。

    QX 遇到 pattern 里的全角逗号会把它当成参数分隔符，
    ``json，requires-body=1 url script-...`` 会被判 invalid Line，整份远程重写失败。
    """
    pat = pat.replace("，", " ").replace("；", " ")
    while True:
        new = _SURGE_INLINE_OPT.sub(" ", pat)
        if new == pat:
            break
        pat = new
    pat = re.sub(r"\s+", " ", pat).strip(" \t,，;")
    pat = re.sub(r"\\+$", "", pat).strip()
    pat = re.sub(r"^\(\?[imsx]+\)", "", pat).strip()
    return pat


def clean_rewrite_rules(lines):
    """过滤未知 action + 按 pattern 去重（保留第一条），用于所有 rewrite conf。
    同时剔除 QX/JS 无法编译的正则（如 (?i) 内联旗标），并清掉会让整行非法的 Surge 残留。"""
    out = []
    seen = set()
    for ln in lines:
        if " url " not in ln:
            out.append(ln)
            continue
        m = re.search(r"\surl\s([a-z-]+)(?:\s|$)", ln)
        if not (m and m.group(1) in QX_REWRITE_ACTIONS):
            continue  # 剔除未知 action（如 reject-array）
        # 剔除引用裸脚本名（非 URL）的规则：单文件合并后这些脚本不在 dist/，QX 会 404
        act = m.group(1)
        if act.startswith("script"):
            rest = ln.split(" url ", 1)[1]
            sm = re.search(r"\b(?:script-(?:response|request)-(?:body|header)|script-response|script-request)\s+(\S+)", rest)
            if sm:
                sarg = sm.group(1)
                if sarg and not sarg.startswith("http"):
                    continue  # 裸脚本名（如 bilibili-filter.js），剔除
        pat = _scrub_rewrite_pattern(ln.split(" url ")[0].strip())
        if not pat or not _js_regex_valid(pat):
            continue  # 剔除空 pattern 或 QX/JS 无法编译的正则
        key = re.sub(r"^\^http", "http", pat)  # 去 ^ 前缀后去重
        if key in seen:
            continue
        seen.add(key)
        rest = ln.split(" url ", 1)[1].replace("，", ",")
        rest = re.sub(r"requires-body\s*=\s*1\b", "requires-body=true", rest, flags=re.I)
        rest = re.sub(r"binary-body-mode\s*=\s*1\b", "binary-body-mode=true", rest, flags=re.I)
        out.append(pat + " url " + rest)
    return out

# 对部分正则较复杂但域名明确的模式，手动补 hostname（片段匹配）
YQC007_HOST_SUPPLEMENT = [
    (r"api_2496\.kuwo\.cn", "kuwo.cn"),
    (r"api\.(meiease|picsart)\.cn", "meiease.cn"),
    (r"api\.(meiease|picsart)\.cn", "picsart.cn"),
    (r"apiios_dq\.xiangha\.com", "xiangha.com"),
]

_YQC_DOMAIN_RE = re.compile(r"^(\*\.)?[a-z0-9]([a-z0-9\-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9\-]*[a-z0-9])?)+$")


def _unescape(s):
    return re.sub(r"\\(.)", r"\1", s)


def _expand_alt(seg):
    """递归展开 (a|b|c) 与 (x)? 可选分组，返回所有展开变体。"""
    m = re.search(r"\(([^()]*\|[^()]*)\)", seg)
    if m:
        out = []
        for alt in m.group(1).split("|"):
            out.extend(_expand_alt(seg[:m.start()] + alt + seg[m.end():]))
        return out
    m = re.search(r"\(([^()]*)\)\?", seg)
    if m:
        inner = m.group(1)
        return (_expand_alt(seg[:m.start()] + inner + seg[m.end():])
                + _expand_alt(seg[:m.start()] + seg[m.end():]))
    return [seg]


def _trailing_literal_domain(variant):
    """取最后一个通配符(.* .+ *. )之后的字面域，净化后返回合法域名或 None。"""
    matches = list(re.finditer(r"\.\*|\.\+|\*\.", variant))
    if not matches:
        return None
    cand = variant[matches[-1].end():]
    cand = re.sub(r"^[.*+?()]+", "", cand).lstrip(".").strip(".")
    return sanitize_hostname(cand)


def extract_yqc_hosts(pat):
    """从 yqc007 URL 模式提取 hostname。
    - 纯字面域名（无通配/元字符）→ 直接添加。
    - 含 .* / .+ / *. 通配 → 提取最后一个通配符之后的字面域（→ *.domain + domain）。
    - 含 (a|b) / (x)? → 展开后逐个处理。
    只接受真实 TLD 校验通过的完整域名；拒绝 IP、垃圾碎片。
    返回 (hosts, wild_domains)。"""
    hosts = set()
    wild = set()
    s = _unescape(re.sub(r"^\^", "", pat))
    if "://" not in s:
        return hosts, wild
    seg = s.split("://", 1)[1].split("/")[0]
    seg = re.sub(r":.*$", "", seg)  # 去端口(:d{4} / :9293 / :443 等)
    for variant in _expand_alt(seg):
        variant = variant.replace("_", "")  # 下划线非合法域名字符
        # 情况A：纯字面域名（无任何通配符/元字符）
        if re.fullmatch(r"[a-z0-9.\-]+", variant):
            s2 = sanitize_hostname(variant)
            if s2:
                hosts.add(s2)
            continue
        # 情况B：含通配符/元字符 → 提取最后一个通配符之后的字面域
        s2 = _trailing_literal_domain(variant)
        if s2 and s2.count(".") >= 1:
            hosts.add("*." + s2)
            hosts.add(s2)
    return hosts, wild


def _yqc_script_list():
    """获取 yqc007 仓库的 .js 文件列表。优先 GitHub API，失败则解析 HTML tree。"""
    names = []
    try:
        data = json.loads(fetch(YQC007_API))
        names = [x["name"] for x in data if x.get("type") == "file" and x["name"].endswith(".js")]
        if names:
            return names
    except Exception:
        pass
    # 回退：解析 HTML tree（无 API 限流）
    try:
        html = fetch(YQC007_HTML_TREE)
        names = sorted(set(re.findall(r'([A-Za-z0-9._\-]+\.js)"', html)))
        if names:
            return names
    except Exception:
        pass
    return names


def extract_yqc007(existing_patterns):
    """枚举 yqc007 裸脚本，从头部提取内嵌 QX 规则 + hostname，去重。
    返回 (rules, hosts)。rules 为 [(pattern, action, script)]。"""
    rules = []
    hosts = set()
    seen = set()
    scripts = _yqc_script_list()
    for name in scripts:
        try:
            txt = fetch(YQC007_RAW + name)
        except Exception:
            continue
        for line in txt.splitlines():
            line = line.strip()
            if not (line.startswith("^") and " url script-" in line):
                continue
            parts = line.split(" url ")
            pat = parts[0].strip()
            rest = parts[1].strip()
            rp = rest.split(None, 1)
            if len(rp) != 2 or not rp[0].startswith("script-") or "https://" not in rp[1]:
                continue
            action = rp[0]
            script = rp[1].split()[0].rstrip(",").strip()
            if action not in QX_REWRITE_ACTIONS:
                continue  # 过滤非 QX 支持的 action（如 Surge 专属 script-analyze-echo-response）
            if pat in existing_patterns or pat in seen:
                continue
            # 提取 hostname；无 host 的规则无法被 MITM，跳过（避免死规则）
            hs, wl = extract_yqc_hosts(pat)
            has_supplement = any(re.search(frag, pat) for frag, _ in YQC007_HOST_SUPPLEMENT)
            if not hs and not wl and not has_supplement:
                continue
            seen.add(pat)
            rules.append((pat, action, script))
            hosts |= hs
            hosts |= {"*." + w for w in wl}
    # 手动补充 hostname
    for frag, host in YQC007_HOST_SUPPLEMENT:
        if any(re.search(frag, p) for p, _, _ in rules):
            hosts.add(host)
    return rules, hosts

# 本仓库 raw 目录（脚本在 dist/，不是 script/）。Actions 用环境变量 REPO_RAW 注入。
def resolve_repo_raw():
    raw = os.environ.get("REPO_RAW", "").strip().rstrip("/")
    if (not raw) or raw.startswith("$") or "OWNER/REPO" in raw:
        raw = "https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist"
    if raw.endswith("/script"):
        raw = raw[: -len("/script")] + "/dist"
    return raw


_SCRIPT_STATUS = {}


def _script_http_status(url):
    """探测脚本是否能被 QX 拉到。
    偶发超时、连接重置返回 0（保留规则）。
    域名根本不存在（EAI_NONAME）返回 404：QX 预下载会报
    「未能找到使用指定主机名的服务器」，整份远程重写更新失败。
    """
    if url in _SCRIPT_STATUS:
        return _SCRIPT_STATUS[url]
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "QuantumultX/1.5.3 (iPhone; iOS 18.0)",
            "Range": "bytes=0-64",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except urllib.error.URLError as e:
        errno = getattr(getattr(e, "reason", None), "errno", None)
        code = 404 if errno in (getattr(socket, "EAI_NONAME", -2), -2) else 0
    except Exception:
        code = 0
    _SCRIPT_STATUS[url] = code
    return code


def filter_live_scripts(lines):
    """去掉脚本地址 403/404/410 的规则。QX 更新重写时会预下载全部脚本，死链会让整份远程报错。"""
    import concurrent.futures

    urls = []
    seen = set()
    for ln in lines:
        if " url script-" not in ln:
            continue
        rest = ln.split(" url ", 1)[1]
        m = re.search(r"https?://\S+", rest)
        if not m:
            continue
        u = m.group(0).rstrip(",;")
        if u not in seen:
            seen.add(u)
            urls.append(u)
    dead = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as ex:
        for u, code in zip(urls, ex.map(_script_http_status, urls)):
            if code in (403, 404, 410):
                dead.add(u)
    if not dead:
        return lines
    kept = []
    dropped = 0
    for ln in lines:
        if " url script-" in ln:
            rest = ln.split(" url ", 1)[1]
            m = re.search(r"https?://\S+", rest)
            u = m.group(0).rstrip(",;") if m else ""
            if u in dead:
                dropped += 1
                continue
        kept.append(ln)
    print(f"  [脚本探活] 剔除死链规则 {dropped} 条（{len(dead)} 个 URL）")
    return kept


def write_qx_chunks(all_domains, chunk_size=30000):
    """再切成小分片。整份装不下时，用 dist/qx/adblock-XX.list 替换那一条分流，仍然 opt-parser=false。"""
    minimized = sorted(minimize_domains(all_domains))
    qx_dir = OUT / "qx"
    qx_dir.mkdir(parents=True, exist_ok=True)
    for old in qx_dir.glob("adblock-*.list"):
        old.unlink()
    header = [
        "# NAME: Splash-Killer chunk",
        "# QX 原生 host-suffix，opt-parser=false",
        "",
    ]
    names = []
    for i in range(0, len(minimized), chunk_size):
        part = minimized[i:i + chunk_size]
        n = len(names) + 1
        name = f"adblock-{n:02d}.list"
        body = header + [f"host-suffix, {d}, reject" for d in part]
        (qx_dir / name).write_text("\n".join(body) + "\n", encoding="utf-8")
        names.append(name)
    lines = []
    for n, name in enumerate(names, 1):
        lines.append(
            "https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/qx/"
            f"{name}, tag=自建-广告分流-{n:02d}, force-policy=reject, update-interval=28800, opt-parser=false, enabled=true"
        )
    (OUT / "qx-filter-remote.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  [OK] qx chunks: {len(names)} × ≤{chunk_size}")
    return names


def fetch(url, timeout=30, retries=3):
    """带退避重试的下载。上游偶发 504/读超时，一次失败就丢掉 20 万域名不值得。"""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "adblock-gen/2.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001 上游任何异常都重试
            last = e
            if i < retries - 1:
                time.sleep(3 * (i + 1))
    raise last


def norm(line):
    line = line.strip()
    if not line or line.startswith("#") or line.startswith("!"):
        return None
    return line


# 垃圾/假 TLD（非真实顶级域），清洗时直接剔除
FAKE_TLDS = {
    "playtop", "form", "clays", "example0101", "test", "invalid", "localhost",
    "example", "onion", "local", "home", "lan", "internal", "corp", "none",
    "bar", "foo", "host", "dummy", "fake", "sample",
}

# ========== 保护域（广告 reject 的硬红线）==========
# 这些是主流服务的入口域。上游 ad 源（尤其 AdGuard DNS 版）会写上 `||netflix.com^$third-party`
# 这类带条件的目标，一旦被当成无条件 HOST-SUFFIX 就是整站 reject —— Netflix / 微信 / 淘宝全废。
# 这里按「入口域 + 关键子域」双层保护：只拦入口，子域照旧可以拦。
PROTECTED_APEX = {
    # Apple
    "apple.com", "icloud.com", "mzstatic.com", "cdn-apple.com", "apple-dns.net",
    # Google / YouTube
    "google.com", "gstatic.com", "googleapis.com", "googlevideo.com", "youtube.com",
    "ytimg.com", "ggpht.com", "googleusercontent.com", "android.com", "gmail.com",
    # Netflix
    "netflix.com", "nflxvideo.net", "nflximg.net", "nflxext.com", "nflxso.net",
    # Microsoft
    "microsoft.com", "live.com", "office.com", "office365.com", "windowsupdate.com",
    "msftconnecttest.com", "msn.com", "bing.com", "xboxlive.com", "skype.com",
    "sharepoint.com", "visualstudio.com",
    # Amazon
    "amazon.com", "amazonaws.com", "media-amazon.com", "ssl-images-amazon.com",
    # Telegram
    "telegram.org", "t.me", "telegram.me", "tdesktop.com", "telegram-cdn.org",
    # 海外社交
    "facebook.com", "fbcdn.net", "instagram.com", "cdninstagram.com", "whatsapp.com",
    "whatsapp.net", "twitter.com", "x.com", "twimg.com", "linkedin.com", "licdn.com",
    "reddit.com", "redd.it", "discord.com", "discordapp.com", "pinterest.com",
    # 国内主力
    "qq.com", "wechat.com", "tencent.com", "myqcloud.com", "gtimg.com", "qpic.cn",
    "taobao.com", "tmall.com", "alipay.com", "alibaba.com", "alicdn.com",
    "aliyuncs.com", "aliyun.com", "jd.com", "360buyimg.com",
    "baidu.com", "bdstatic.com", "bilibili.com", "hdslb.com", "bilivideo.com",
    "zhihu.com", "zhimg.com", "weibo.com", "sinaimg.cn",
    "douyin.com", "douyinvod.com", "ixigua.com", "toutiao.com", "bytedance.com",
    "snssdk.com", "pstatp.com", "netease.com", "126.net", "163.com",
    "mi.com", "xiaomi.com", "huawei.com", "hicloud.com", "xunlei.com",
    "kugou.com", "y.qq.com", "music.163.com", "iqiyi.com", "youku.com",
    # AI / 开发
    "openai.com", "chatgpt.com", "oaistatic.com", "anthropic.com", "claude.ai",
    "deepseek.com", "github.com", "githubusercontent.com", "gitlab.com",
    "npmjs.org", "pypi.org",
    # 游戏 / 流媒体
    "steampowered.com", "steamstatic.com", "epicgames.com", "playstation.net",
    "xbox.com", "spotify.com", "scdn.co", "disneyplus.com", "bamgrid.com",
    "primevideo.com", "hulu.com", "twitch.tv", "ttvnw.net",
    # 基础设施（CDN 顶点域绝不能整域 reject：一个 cloudfront.net 就打死一片 App 的图片/接口）
    "cloudflare.com", "cloudflare-dns.com", "cdnjs.cloudflare.com",
    "cloudfront.net", "akamaihd.net", "akamai.net", "akamaized.net",
    "edgekey.net", "edgesuite.net", "edgecastcdn.net", "fastly.net",
    "azureedge.net", "azurewebsites.net", "amazonaws.com",
    "jsdelivr.net", "unpkg.com", "bootcdn.net", "staticfile.org",
}

# 保护域下必须放行的关键子域（各家 API / 登录 / 支付入口）
PROTECTED_HOSTS = {
    "weixin.qq.com", "mp.weixin.qq.com", "api.weixin.qq.com", "wx.qq.com",
    "dl.google.com", "update.googleapis.com", "accounts.google.com",
    "api.github.com", "codeload.github.com", "objects.githubusercontent.com",
    "api.openai.com", "chat.openai.com", "api.anthropic.com",
    "login.microsoftonline.com", "account.microsoft.com",
    "api.telegram.org", "core.telegram.org",
}

# 这些一级标签出现在保护域之前时视为服务入口，一并放行（api.zhihu.com 之类）
CRITICAL_LABELS = {"api", "www", "login", "auth", "m", "app", "open", "pay", "mp", "im", "sso", "passport"}

# 源名称里的分流表特征：命中的源整源丢弃（不是广告表）
# 用前后边界避免误伤 adguard-chinese（chinese 不是 china）、nobyda-adrule 等
ROUTING_NAME_RE = re.compile(
    r"(?<![a-z])(china|apple|direct|proxy|streaming|media|geoip|telegram|netflix|youtube|"
    r"global|whitelist|allowlist)(?![a-z])"
)


def is_protected(d):
    """域名是否属于「不许 reject」的保护域。"""
    if d in PROTECTED_HOSTS or d in PROTECTED_APEX:
        return True
    head, _, rest = d.partition(".")
    return rest in PROTECTED_APEX and head in CRITICAL_LABELS


def clean_ad_domain(d):
    """严格清洗广告域名：拒绝转义/路径垃圾、非法标签、假 TLD、纯 IP、下划线。
    返回合法域名或 None（punycode xn-- 视为合法保留）。"""
    d = (d or "").strip().lower().rstrip(".")
    if not d or "." not in d:
        return None
    # 拒绝转义/路径/下划线/通配/花括号等垃圾
    if re.search(r"[\\/{}?\[\]@_*]|\.json$|^\.|\.$", d):
        return None
    # 拒绝 hosts 文件 IP 粘连垃圾（0.0.0.0.domain / 127.0.0.1.domain）
    if re.match(r"^\d{1,3}(?:\.\d{1,3}){3}\.", d):
        return None
    # 拒绝含非域名字符
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", d):
        return None
    labels = d.split(".")
    # 拒绝以连字符开头/结尾的标签、空标签
    if any(not l or l.startswith("-") or l.endswith("-") for l in labels):
        return None
    # 拒绝假 TLD
    if labels[-1] in FAKE_TLDS:
        return None
    # 拒绝纯 IP
    if all(re.fullmatch(r"\d+", l) for l in labels):
        return None
    return d


def parse_abp_domains(text):
    """从 Adblock Plus 语法提取 ||domain^ 域名。
    只收「无条件整域规则」：带 $ 修饰符（$third-party / $domain= / $script …）的规则是条件拦截，
    降级成 HOST-SUFFIX 等于无差别封站（netflix.com / taobao.com 就是这么被误杀的），一律跳过。
    同时收集 @@ 例外规则，最后从结果里剔除。"""
    domains = set()
    exceptions = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("!") or line.startswith("["):
            continue
        low = line.lower()
        # 例外规则 @@||domain^
        m = re.match(r"^@@\|\|([a-z0-9.-]+)\^", low)
        if m:
            exceptions.add(m.group(1).strip("."))
            continue
        # 带修饰符的条件规则直接丢弃
        if "$" in low:
            continue
        m = re.match(r"^\|\|([a-z0-9.-]+)\^", low)
        if m:
            d = m.group(1).strip(".").lower()
            if d and "." in d and not re.match(r"^\d+(\.\d+){3}$", d) \
               and not re.search(r"[*?\[\]{}]", d) and re.search(r"[a-z]", d):
                s = clean_ad_domain(d)
                if s:
                    domains.add(s)
    for e in exceptions:
        domains.discard(e)
    return domains


def parse_domains(text):
    """从多种格式的文本中提取广告域名（兼容 QX / Surge / 通用）。"""
    domains = set()
    for line in text.splitlines():
        line = norm(line)
        if not line:
            continue
        low = line.lower()
        # 格式: host-suffix,域名,reject | domain-suffix,域名,REJECT | DOMAIN,域名 | HOST-SUFFIX,域名,REJECT
        parts = low.split(",")
        if len(parts) >= 2 and parts[0] in ("host-suffix", "domain-suffix", "host", "domain"):
            d = parts[1].strip().rstrip(".").lower()
            if d and re.search(r"[a-z0-9-]+\.[a-z]{2,}", d):
                s = clean_ad_domain(d)
                if s:
                    domains.add(s)
                continue
        # 兜底：纯域名行（含至少一个点，无路径/通配符）
        if re.match(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$", low):
            s = clean_ad_domain(low)
            if s:
                domains.add(s)
    return domains


def parse_hosts(text):
    """从 hosts 文件提取域名（0.0.0.0 domain / 127.0.0.1 domain / ::1 domain）。"""
    domains = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # 去掉行内注释
        line = line.split("#")[0].strip()
        parts = line.split()
        # hosts 行: IP domain [domain2 ...]
        if len(parts) >= 2 and re.match(r"^(?:\d{1,3}(?:\.\d{1,3}){3}|::1|0:0:0:0:0:0:0:1)$", parts[0]):
            for d in parts[1:]:
                d = d.strip().lower().rstrip(".")
                if d and re.search(r"[a-z0-9-]+\.[a-z]{2,}", d):
                    s = clean_ad_domain(d)
                    if s:
                        domains.add(s)
    return domains


def extract_rewrite_hosts(text):
    r"""从重写规则提取显式域名（含 \. 转义处理）。"""
    hosts = set()
    for line in text.splitlines():
        line = norm(line)
        if not line:
            continue
        m = re.match(r"^(?:\^|\(\?i\))?https?\??:\/\/([^\/\s,]+)", line)
        if not m:
            continue
        h = m.group(1).replace("\\/", "/").replace("\\.", ".").replace("\\d", "d").replace("\\w", "w")
        if not re.search(r"[\[\]?*()\\{}|]", h):
            hosts.add(h.rstrip(".").lower())
    return hosts


def gen_hostname(hosts, max_len=180):
    items = sorted(hosts)
    if not items:
        return ""
    lines, cur = [], ""
    for it in items:
        if len(cur) + len(it) + 1 > max_len:
            lines.append(cur)
            cur = it
        else:
            cur = (cur + "," + it) if cur else it
    if cur:
        lines.append(cur)
    return "hostname = " + ",\n".join(lines)


def gen_hostname_single(hosts):
    """单行 hostname（QX 原生解析把多行 hostname 续行误判为 rewrite 规则）。"""
    items = sorted(hosts)
    if not items:
        return ""
    return "hostname = " + ",".join(items)


def minimize_domains(domains):
    """剔除子域名冗余：若某域名是集合中另一域名的子域名，则剔除。
    （HOST-SUFFIX 父域名会匹配所有子域，保留子域名属于重复，零覆盖损失。）"""
    dset = set(domains)
    keep = set()
    for d in dset:
        parent = d
        redundant = False
        while True:
            idx = parent.find(".")
            if idx == -1:
                break
            parent = parent[idx + 1:]
            if parent in dset:
                redundant = True
                break
        if not redundant:
            keep.add(d)
    return keep


def gen_clash_list(all_domains):
    """生成 Clash 规则集（classical rule-set，DOMAIN-SUFFIX 语义与 QX HOST-SUFFIX 一致）。
    供 rule-providers 引用，RULE-SET,adblock,REJECT。"""
    out = [
        "# NAME: Clash-AdBlock (自建多源聚合，与 QX 分片同源)",
        "# 用法: rule-providers 引用本文件(behavior: classical)，rules 加 RULE-SET,adblock,REJECT",
        "# 由 generator.py 自动生成，DOMAIN-SUFFIX 匹配域名及其所有子域",
        "# 原作者致谢: 见 dist/CREDITS.md",
        "",
    ]
    minimized = minimize_domains(all_domains)
    for d in sorted(minimized):
        out.append(f"DOMAIN-SUFFIX,{d}")
    return "\n".join(out)


def gen_rewrite(text, name, desc, hosts):
    out = [f"# NAME: {name}", f"# DESC: {desc}", "# 由 generator.py 自动生成，含 hostname", ""]
    seen = set()
    raw_lines = []
    for line in text.splitlines():
        line = norm(line)
        if not line:
            continue
        if line not in seen:
            seen.add(line)
            raw_lines.append(line)
    out += clean_rewrite_rules(raw_lines)
    hn = gen_hostname_single(hosts)
    if hn:
        out.append("")
        out.append(hn)
    return "\n".join(out)


def gen_script_conf(text, repo_raw):
    out = [
        "# NAME: AdBlock-Script (自建多源聚合)",
        "# DESC: JS 脚本去广告，引用本仓库脚本",
        "# 由 generator.py 自动生成",
        "",
    ]
    script_url = f"{repo_raw}/splash-killer.js"
    hosts = []
    for line in text.splitlines():
        line = norm(line)
        if not line:
            continue
        if line.lower().startswith("hostname"):
            body = line.split("=", 1)[1] if "=" in line else ""
            for h in body.split(","):
                raw_h = h.strip()
                s = sanitize_hostname(raw_h)
                if s:
                    hosts.append(s)
                # capis*.example.com 这种非法通配，补成 *.example.com，否则子域 MITM 不上
                if "*" in raw_h and not raw_h.startswith("*."):
                    parent = sanitize_hostname(raw_h)
                    if parent and "." in parent:
                        hosts.append("*." + parent.split(".", 1)[-1])
            continue
        line = re.sub(r"https?://\S+\.js", script_url, line)
        if "OWNER/REPO" in line:
            continue
        out.append(line)
    out = clean_rewrite_rules(out)
    if hosts:
        out.append("hostname = " + ",".join(sorted(set(hosts))))
    return "\n".join(out) + "\n"


def main():
    check_only = "--check-only" in sys.argv
    all_ok = True

    # 1) 拉取全部分流域名源
    print("== 分流域名源 ==")
    # 加载自动检索发现的动态源（dist/sources.json），合并进过滤循环
    dyn_ad, dyn_ad_parser, dyn_unlock, dyn_unlock_format = load_dynamic_sources()
    all_filter = dict(FILTER_SOURCES)
    all_filter.update(dyn_ad)
    domain_pool = set()
    src_detail = []
    raw_filter = {}
    for name, url in all_filter.items():
        try:
            txt = fetch(url)
            raw_filter[name] = txt
            if name in dyn_ad_parser:
                parser = dyn_ad_parser[name]
                if parser == "abp":
                    ds = parse_abp_domains(txt)
                elif parser == "hosts":
                    ds = parse_hosts(txt)
                else:
                    ds = parse_domains(txt)
            elif name in ABP_SOURCES:
                ds = parse_abp_domains(txt)
            elif name in HOSTS_SOURCES:
                ds = parse_hosts(txt)
            else:
                ds = parse_domains(txt)
            # 源级闸门：名字像分流表 / 成批出现核心服务入口，说明它是分流或白名单而不是广告表，
            # 整源丢弃（lonecoding 的 China.list / Apple.list 就是这么被当广告源收进来的）。
            # 阈值取 30：真广告表只会零星提到入口域（easyprivacy 7 个、adguard-tracking 5 个），
            # 分流表是成百上千个，只剔那零星几个即可，不能整源丢。
            prot_hits = [d for d in ds if is_protected(d)]
            if ROUTING_NAME_RE.search(name):
                print(f"  [SKIP] {name}: 名称命中分流表特征，整源丢弃")
                src_detail.append(f"{name}:0(skip-routing)")
                continue
            if len(prot_hits) >= 30:
                print(f"  [SKIP] {name}: 命中 {len(prot_hits)} 个核心服务入口域，判定为分流表而非广告源，整源丢弃")
                src_detail.append(f"{name}:0(skip-routing)")
                continue
            # 域名级闸门：个别核心入口域单独剔除，其余照收
            if prot_hits:
                ds -= set(prot_hits)
                print(f"  [GUARD] {name}: 剔除 {len(prot_hits)} 个核心入口域")
            domain_pool |= ds
            src_detail.append(f"{name}:{len(ds)}")
            print(f"  [OK] {name}: {len(ds)} 域名")
        except Exception as e:
            all_ok = False
            print(f"  [FAIL] {name}: {e}")
    print(f"  → 分流域名去重合计: {len(domain_pool)}")
    # 剔除子域名冗余（父域名 HOST-SUFFIX 已覆盖子域，零覆盖损失）
    domain_pool = minimize_domains(domain_pool)
    print(f"  → 子域名冗余剔除后: {len(domain_pool)}")
    # 最后一道闸门：核心服务入口域绝不进 reject 清单
    guarded = {d for d in domain_pool if is_protected(d)}
    if guarded:
        domain_pool -= guarded
        print(f"  [GUARD] 汇总后再剔除核心入口域 {len(guarded)} 个: {sorted(guarded)[:6]}")
    assert not any(is_protected(d) for d in domain_pool), "保护域仍残留在 reject 清单"
    print(f"  → 保护域校验通过: {len(domain_pool)} 域名进入 reject 清单")

    # 2) 拉取重写层
    print("== 重写层源 ==")
    rew_raw = {}
    for name, url in REWRITE_SOURCES.items():
        try:
            rew_raw[name] = fetch(url)
            print(f"  [OK] {name}: {len(rew_raw[name])} bytes")
        except Exception as e:
            all_ok = False
            rew_raw[name] = ""
            print(f"  [FAIL] {name}: {e}")

    # 3) 拉取脚本层
    print("== 脚本层源 ==")
    scr_raw = {}
    for name, url in SCRIPT_SOURCES.items():
        try:
            scr_raw[name] = fetch(url)
            print(f"  [OK] {name}: {len(scr_raw[name])} bytes")
        except Exception as e:
            all_ok = False
            scr_raw[name] = ""
            print(f"  [FAIL] {name}: {e}")

    # 4) 解锁模块同步：下载全部 → BOBOLAOSHIV(QX原生) + sooyaaabo(Surge转QX) → 合并成单个文件
    print("== 解锁模块同步(合并) ==")
    bobola_lines = []   # QX 原生规则
    sooya_rule_lines = []  # Surge 转 QX 规则
    unlock_hosts = set()  # 全部 hostname
    unlock_ok = 0
    unlock_bad = []
    # BOBOLAOSHIV：原生 QX 格式，直接提取 [rewrite_local] 规则 + hostname
    for tag, url in UNLOCK_BOBOLA.items():
        try:
            txt = fetch(url)
            in_rl = False
            for line in txt.splitlines():
                s = line.strip()
                if is_section(s):
                    in_rl = (s[1:-1].strip().lower() == "rewrite_local")
                    continue
                if in_rl and s and not s.startswith("#") and " url " in s:
                    bobola_lines.append(s)
            # 提取 hostname
            for line in txt.splitlines():
                if line.strip().lower().startswith("hostname"):
                    val = line.split("=", 1)[1] if "=" in line else ""
                    for h in val.split(","):
                        s = sanitize_hostname(h)
                        if s:
                            unlock_hosts.add(s)
            unlock_ok += 1
        except Exception as e:
            unlock_bad.append(f"{tag}")
    # app2smile + NobyDa：平铺 QX 格式，直接收集所有 " url " 行 + hostname
    for tag, url in UNLOCK_QX_FLAT.items():
        try:
            txt = fetch(url)
            rules, hosts = extract_qx_flat(txt)
            bobola_lines.extend(rules)
            unlock_hosts |= hosts
            unlock_ok += 1
            print(f"  [OK-QXFLAT] {tag}: {len(rules)} 规则 · {len(hosts)} hostname")
        except Exception as e:
            unlock_bad.append(f"{tag}")
    # NobyDa/File 裸脚本：头部注释内嵌 QX 规则自动提取
    for tag, url in UNLOCK_NOBYDA_FILE.items():
        try:
            txt = fetch(url)
            rules, hosts = extract_qx_flat(txt)
            # 脚本头部缺 [mitm] 时手动补 hostname
            for h in NOBYDA_FILE_HOST_SUPPLEMENT.get(tag, []):
                hosts.add(h)
            bobola_lines.extend(rules)
            unlock_hosts |= hosts
            unlock_ok += 1
            print(f"  [OK-NOBYDAFILE] {tag}: {len(rules)} 规则 · {len(hosts)} hostname")
        except Exception as e:
            unlock_bad.append(f"{tag}")
    # sooyaaabo：Surge 格式，转 QX
    for tag, url in UNLOCK_SOOYA.items():
        try:
            txt = fetch(url)
            in_script = in_urlrewrite = False
            for line in txt.splitlines():
                s = line.strip()
                if is_section(s):
                    lower = s[1:-1].strip().lower()
                    in_script = (lower == "script")
                    in_urlrewrite = (lower == "url rewrite")
                    continue
                if in_script and s and "type=" in s:
                    qx, ok = surge_rule_to_qx(s)
                    if ok and qx:
                        sooya_rule_lines.append(qx)
                elif in_urlrewrite and s and ("reject" in s.lower()):
                    qx, ok = surge_rewrite_reject_to_qx(s)
                    if ok and qx:
                        sooya_rule_lines.append(qx)
            # 提取 MITM hostname
            unlock_hosts |= extract_surge_mitm_hosts(txt)
            unlock_ok += 1
        except Exception as e:
            unlock_bad.append(f"{tag}")
    # 自动检索发现的动态解锁源（dist/sources.json）：qx-flat 平铺 / surge 转 QX
    for tag, url in dyn_unlock.items():
        try:
            txt = fetch(url)
            fmt = dyn_unlock_format.get(tag, "qx-flat")
            if fmt == "surge":
                in_script = in_urlrewrite = False
                for line in txt.splitlines():
                    s = line.strip()
                    if is_section(s):
                        lower = s[1:-1].strip().lower()
                        in_script = (lower == "script")
                        in_urlrewrite = (lower == "url rewrite")
                        continue
                    if in_script and s and "type=" in s:
                        qx, ok = surge_rule_to_qx(s)
                        if ok and qx:
                            sooya_rule_lines.append(qx)
                    elif in_urlrewrite and s and ("reject" in s.lower()):
                        qx, ok = surge_rewrite_reject_to_qx(s)
                        if ok and qx:
                            sooya_rule_lines.append(qx)
                unlock_hosts |= extract_surge_mitm_hosts(txt)
            else:  # qx-flat
                rules, hosts = extract_qx_flat(txt)
                bobola_lines.extend(rules)
                unlock_hosts |= hosts
            unlock_ok += 1
            print(f"  [OK-AUTO] {tag}: {fmt} 处理成功")
        except Exception as e:
            unlock_bad.append(f"{tag}")
    # yqc007：裸脚本，从头部提取内嵌 QX 规则（去重）
    existing_pats = set()
    for ln in list(bobola_lines) + list(sooya_rule_lines):
        if " url " in ln:
            existing_pats.add(ln.split(" url ")[0])
    yqc_rules, yqc_hosts = extract_yqc007(existing_pats)
    yqc_rule_lines = [f"{p} url {a} {s}" for p, a, s in yqc_rules]
    unlock_hosts |= yqc_hosts
    print(f"  [合并] BOBOLAOSHIV规则 {len(bobola_lines)} 条 · sooyaaabo规则 {len(sooya_rule_lines)} 条 · yqc007规则 {len(yqc_rule_lines)} 条 · hostname {len(unlock_hosts)} 个")
    if unlock_bad:
        print(f"  [剔除] {', '.join(unlock_bad)}")

    if check_only:
        print("CHECK:", "PASS" if all_ok else "FAIL")
        return 0 if all_ok else 1

    # 4) 聚合 hostname
    #    关键取舍：分流层用全量 109K+ 域名(REJECT，无需 MITM)切 11 片；
    #    但 hostname 只放"重写规则真正需要 MITM 的域名"——即重写显式域名 + 开屏SDK域名。
    #    不能把全量 anti-AD 塞进 MITM，否则 QX MITM 列表爆炸、拖慢。
    splash_rew = extract_rewrite_hosts(rew_raw.get("adblock_splash", ""))
    feed_rew = extract_rewrite_hosts(rew_raw.get("adblock_feed", ""))
    # 开屏 SDK 域名（hwind Splash-Killer 等，这些是需要 MITM 处理开屏广告的核心）
    mitm_core = parse_domains(raw_filter.get("hwind-splash-killer", "")) | parse_domains(raw_filter.get("hwind-blockhttpdns", ""))
    # hostname 集合 = 重写显式域名 + 开屏SDK域名（有限集合）
    splash_hosts = splash_rew | mitm_core
    feed_hosts = feed_rew | mitm_core

    # 5) 生成文件
    OUT.mkdir(parents=True, exist_ok=True)
    write_qx_chunks(domain_pool)
    (OUT / "clash-adblock.list").write_text(gen_clash_list(domain_pool), encoding="utf-8")
    print(f"  [OK] clash-adblock.list: {len(minimize_domains(domain_pool))} 域名 (Clash DOMAIN-SUFFIX)")
    (OUT / "adblock-splash.conf").write_text(
        gen_rewrite(rew_raw.get("adblock_splash", ""), "AdBlock-Splash", "开屏广告重写（含自动 hostname）", splash_hosts), encoding="utf-8")
    (OUT / "adblock-feed.conf").write_text(
        gen_rewrite(rew_raw.get("adblock_feed", ""), "AdBlock-Feed", "信息流/弹窗重写（含自动 hostname）", feed_hosts), encoding="utf-8")

    repo_raw = resolve_repo_raw()
    print(f"  [repo] {repo_raw}")
    (OUT / "adblock-script.conf").write_text(gen_script_conf(scr_raw.get("adblock_script", ""), repo_raw), encoding="utf-8")

    for fname, url in SCRIPTS.items():
        try:
            (OUT / fname).write_text(fetch(url), encoding="utf-8")
            print(f"  [OK] script {fname}")
        except Exception as e:
            print(f"  [FAIL] script {fname}: {e}")

    # 解锁模块合并文件（单文件，QX 一键引用）
    merged = gen_unlock_merged(bobola_lines, sooya_rule_lines, yqc_rule_lines, unlock_hosts, repo_raw)
    (OUT / "unlock-merged.conf").write_text(merged, encoding="utf-8")
    print(f"  [OK] unlock-merged.conf: {unlock_ok} 模块合并 → {len(bobola_lines)+len(sooya_rule_lines)+len(yqc_rule_lines)} 条规则")

    # 生成原作者致谢（CREDITS.md）
    credits = gen_credits_md(dyn_ad, dyn_unlock)
    (OUT / "CREDITS.md").write_text(credits, encoding="utf-8")
    print(f"  [OK] CREDITS.md: 原作者致谢")

    ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    src_line = " · ".join(src_detail)
    base = repo_raw
    readme = f"""# 自建 QuantumultX 广告清单（多源聚合）

> 由 GitHub Actions 每日自动生成，无需手动维护。

## 上游源（广告）
{src_line}

## 上游源（解锁模块）
- sooyaaabo/Egern: 45 个模块
- BOBOLAOSHIV587/Rules: 20 个模块
> 每日验证可达性，死链自动剔除。

## 文件（对外交付）
- `qx/adblock-01.list` … `qx/adblock-11.list` —— 广告分流分片（QX 原生 host-suffix，{len(domain_pool)} 个域名切 11 片，单片 ≤1.3 MB）
- `rules-merged.list` —— 业务分流聚合（22 个上游规则集，行内自带策略，单条引用）
- `rewrite-merged.conf` —— 重写聚合（开屏/信息流/脚本/解锁 + 第三方去广告，含 hostname）
- `splash-killer.js` —— 开屏/信息流注入脚本（被 rewrite-merged.conf 引用）
- `clash-adblock.list` —— Clash 规则集（DOMAIN-SUFFIX，给电脑端 Clash 用）
- `local-extra.list` / `unlock-local.conf` —— 手工维护的补充分流与本地解锁规则（供聚合消费）
- `CREDITS.md` / `DISCOVERED.md` / `sources.json` —— 上游致谢与自动检索记录

> 中间产物（adblock-splash/feed/script.conf、unlock-merged.conf）只在同一次 CI 运行内供聚合脚本读取，不落仓库。

## 保护域（reject 红线）
广告分片只放行「真广告域」。以下情况会被自动拦下，不会写进 `qx/`：

- 核心服务入口域：`netflix.com` `youtube.com` `taobao.com` `qq.com` `apple.com` `github.com` 这类整域，以及 `weixin.qq.com` / `api.*` / `login.*` 等关键子域。整域 reject 等于整站打死，代价远高于少拦一点广告。
- 带 `$third-party` / `$domain=` 修饰的 ABP 规则：条件拦截降级成 HOST-SUFFIX 就是无差别封站，一律跳过。
- 名为 China / Apple / Direct / Proxy 等分流表特征的源：整源丢弃（这类表是「某地直连」，不是广告表）。
- 广告域本身的子域（`ichnaea.dradis.netflix.com` 之类）照常拦截，不影响精度。

## QX 配置
整份可用配置：`{base.replace("/dist", "")}/quantumultx.conf`
（分流 1 条聚合 + 11 条广告分片，重写 1 条聚合 + 11 条跨平台模块，全部 opt-parser 按需设置）

```ini
[filter_remote]
# 广告分流 11 片见 dist/qx-filter-remote.txt，force-policy=reject, opt-parser=false
{base}/rules-merged.list, tag=业务分流聚合, update-interval=28800, opt-parser=false, enabled=true

[rewrite_remote]
{base}/rewrite-merged.conf, tag=重写聚合, update-interval=86400, opt-parser=false, enabled=true
```

> 分流是 QX 原生 `host-suffix`，必须 `opt-parser=false`，并且用 `qx/` 分片（整份 {len(domain_pool)} 行手机装不下）。
> 跨平台 Surge `.module`（sooyaaabo 8 个）与 SubStore / BoxJs / TikTok 需 `opt-parser=true`，见根配置。

## 解锁模块
{unlock_ok} 个模块合并（BOBOLAOSHIV QX 原生 + sooyaaabo Surge 转 QX + yqc007 裸脚本），{len(bobola_lines)} + {len(sooya_rule_lines)} + {len(yqc_rule_lines)} 条规则，hostname {len(unlock_hosts)} 个。

## 原作者致谢
本仓库聚合了以下上游开源项目的成果，**向每一位原作者致谢**（完整清单见 `CREDITS.md`）：
- 广告域名：anti-AD / hwind2021 / NobyDa / AdGuard 全系 / EasyList 中英 / EasyPrivacy / StevenBlack / 1Hosts / PeterLowe
- 解锁模块：BOBOLAOSHIV587 / app2smile / NobyDa / sooyaaabo(Egern) / yqc007
- 自动检索新增源见 `DISCOVERED.md`（由 discover_sources.py 每日 GitHub 搜索验证后收录）

## 统计
- 聚合广告域名: {len(domain_pool)} 个（切 11 片）
- 业务分流聚合: 由 build_merge.py 另生成
- 重写聚合: 由 build_rewrite.py 另生成
- 有效解锁模块: {unlock_ok} 个（合并 {len(bobola_lines)}+{len(sooya_rule_lines)}+{len(yqc_rule_lines)} 条规则）

最后生成: {ts}
"""
    (OUT / "README.md").write_text(readme, encoding="utf-8")

    print(f"\n完成！生成 {len(list(OUT.glob('*')))} 个文件到 dist/")
    print(f"  聚合域名 {len(domain_pool)} · 开屏 hostname {len(splash_hosts)} · 信息流 hostname {len(feed_hosts)} · 解锁模块 {unlock_ok}（{len(bobola_lines)}+{len(sooya_rule_lines)}+{len(yqc_rule_lines)} 规则）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
