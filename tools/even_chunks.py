#!/usr/bin/env python3
"""把 dist/qx/adblock-*.list 重整成「conf 声明的片数」的等长大片。

为什么要有这一步：generator.py 按 chunk_size=30000 动态切片，而 quantumultx.conf 的
[filter_remote] 是手写的、写死了 adblock-01..NN。域名总数一旦越过 30 万的整数倍，
就会多出第 NN+1 片——那一片没有任何配置引用，等于白名单，拦不到。
反过来片数变少时，conf 里多出来的行会指向 404。

这里以 conf 为准：读 quantumultx.conf 实际引用了几片，就把域名集合均分成几片，
多余的旧分片删掉，并重写 dist/qx-filter-remote.txt。幂等，可每天跑。

同时是 reject 清单的最后一道闸：微信 MM 同步通道（short./long./szlong./dns. 等）
在这里统一剔除。上游广告表只要写上一行 `szlong.weixin.qq.com`，微信就是收消息卡死、
下拉很久刷新不出来，而现象看起来像微信服务器故障，极难自查——所以按主机族拦截，
不按单条域名。

用法：python tools/even_chunks.py
退出码：conf 里一片都没引用 → 1（配置被改坏了）；否则 0。
"""
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QX_DIR = ROOT / "dist" / "qx"
CONF = ROOT / "quantumultx.conf"
MANIFEST = ROOT / "dist" / "qx-filter-remote.txt"
CLASH = ROOT / "dist" / "clash-adblock.list"
RAW = "https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/qx"
HEADER = ["# NAME: Splash-Killer chunk", "# QX 原生 host-suffix，opt-parser=false", ""]

# ========== 微信同步通道（MMTLS 长/短连接 + HTTPDNS）==========
# 微信靠 short./long. 这一族长轮询与短连接收发消息，主机名带地域前缀且随调度变化：
# short / long / szshort / szlong / minorshort / szminorshort / szextshort / extshort /
# shshort / hkshort / dns / vs / wxs ……
# 所以按「一级标签以 short|long 结尾，或命中固定集合」判定，逐个枚举跟不上前缀变化。
WECHAT_ZONES = ("weixin.qq.com", "weixin.qq.com.cn")
WECHAT_SYNC_EXACT = {"dns", "vs", "wxs", "wx", "mmtls", "ext", "szext", "aedns"}


def is_wechat_sync(d):
    """是否为微信 MM 同步通道 / HTTPDNS 主机（reject 掉就等于微信收不到消息）。"""
    d = (d or "").strip().lower()
    for zone in WECHAT_ZONES:
        if d.endswith("." + zone):
            head = d[: -(len(zone) + 1)]
            if "." in head:  # 只保护一级标签，ad./log./report. 这类统计子域照旧可拦
                return False
            return head in WECHAT_SYNC_EXACT or head.endswith(("short", "long"))
    return False


def conf_refs():
    text = io.open(CONF, encoding="utf-8").read()
    return sorted({int(n) for n in re.findall(r"dist/qx/adblock-(\d{2})\.list", text)})


def load_domains():
    doms = set()
    dropped = set()
    for f in QX_DIR.glob("adblock-*.list"):
        for line in io.open(f, encoding="utf-8"):
            s = line.strip()
            if s.lower().startswith("host-suffix,"):
                parts = s.split(",")
                if len(parts) >= 2:
                    d = parts[1].strip().lower()
                    if is_wechat_sync(d):
                        dropped.add(d)
                    else:
                        doms.add(d)
    if dropped:
        print("[GUARD] 微信同步通道剔除（reject 会让微信收不到消息）: %s" % ", ".join(sorted(dropped)))
    return doms


def scrub_clash():
    """同源清单也过一遍闸，避免 Clash 侧把微信同步主机 reject 掉。"""
    if not CLASH.exists():
        return
    lines = io.open(CLASH, encoding="utf-8").read().splitlines()
    keep, gone = [], []
    for ln in lines:
        m = re.match(r"^\s*DOMAIN-SUFFIX,\s*([^,\s]+)\s*$", ln, re.I)
        if m and is_wechat_sync(m.group(1)):
            gone.append(m.group(1).lower())
            continue
        keep.append(ln)
    if gone:
        CLASH.write_text("\n".join(keep) + "\n", encoding="utf-8")
        print("[GUARD] clash-adblock.list 剔除微信同步通道 %d 行: %s" % (len(gone), ", ".join(sorted(set(gone)))))


def main():
    refs = conf_refs()
    if not refs:
        print("[ERROR] quantumultx.conf 的 [filter_remote] 里没有引用任何 adblock 分片")
        return 1
    want = refs[-1]
    if refs != list(range(1, want + 1)):
        print("[ERROR] conf 引用的分片编号不连续：%s" % refs)
        return 1

    doms = sorted(load_domains())
    if not doms:
        print("[ERROR] dist/qx 下没有可用的分片")
        return 1

    before = len(list(QX_DIR.glob("adblock-*.list")))
    for old in QX_DIR.glob("adblock-*.list"):
        old.unlink()

    per = -(-len(doms) // want)  # ceil
    names = []
    for i in range(want):
        part = doms[i * per:(i + 1) * per]
        name = "adblock-%02d.list" % (i + 1)
        body = HEADER + ["host-suffix, %s, reject" % d for d in part]
        (QX_DIR / name).write_text("\n".join(body) + "\n", encoding="utf-8")
        names.append(name)

    MANIFEST.write_text("\n".join(
        "%s/%s, tag=自建-广告分流-%02d, force-policy=reject, update-interval=28800, opt-parser=false, enabled=true"
        % (RAW, n, i + 1) for i, n in enumerate(names)) + "\n", encoding="utf-8")

    scrub_clash()

    print("[CHUNK] conf 声明 %d 片 → 域名 %d 个均分，单片 %d 域名（调整前 %d 片）"
          % (want, len(doms), per, before))
    for i, n in enumerate(names, 1):
        cnt = sum(1 for l in io.open(QX_DIR / n, encoding="utf-8") if l.startswith("host-suffix,"))
        print("        %-16s %6d" % (n, cnt))
    return 0


if __name__ == "__main__":
    sys.exit(main())
