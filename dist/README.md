# 自建 QuantumultX 广告清单（多源聚合）

> 由 GitHub Actions 每日自动生成，无需手动维护。

## 上游源（广告）
anti-ad-quanx:102714 · nobyda-adrule:7954 · hwind-splash-killer:415 · hwind-antihijack:186 · hwind-privacy:39895 · hwind-blockhttpdns:21 · easylistchina:5964 · easylist-intl:49048 · easyprivacy:43835 · adguard-base:511 · adguard-mobile:911 · adguard-annoyance:262 · adguard-social:62829 · adguard-tracking:128615 · adguard-gaming:206519 · adguard-chinese:6085 · adguard-annoyance2:225 · stevenblack:91948 · 1hosts:202830 · peterlowe:3579 · auto-ruddernation-designs-adobe-url-block-list-hosts:900 · auto-ethanaicode-adobe-block-hosts-list-hosts:7855 · auto-emiliodallatorre-adult-hosts-list-hosts:13178 · auto-qianbinbin-killads-hosts:110294 · auto-bigdargon-hostsvn-hosts:18624 · auto-biroloter-mobile-ad-hosts-hosts:751

## 上游源（解锁模块）
- sooyaaabo/Egern: 45 个模块
- BOBOLAOSHIV587/Rules: 20 个模块
> 每日验证可达性，死链自动剔除。

## 文件（对外交付）
- `qx/adblock-01.list` … `qx/adblock-11.list` —— 广告分流分片（QX 原生 host-suffix，331030 个域名切 11 片，单片 ≤1.3 MB）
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
整份可用配置：`https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/quantumultx.conf`
（分流 1 条聚合 + 11 条广告分片，重写 1 条聚合 + 11 条跨平台模块，全部 opt-parser 按需设置）

```ini
[filter_remote]
# 广告分流 11 片见 dist/qx-filter-remote.txt，force-policy=reject, opt-parser=false
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/rules-merged.list, tag=业务分流聚合, update-interval=28800, opt-parser=false, enabled=true

[rewrite_remote]
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/rewrite-merged.conf, tag=重写聚合, update-interval=86400, opt-parser=false, enabled=true
```

> 分流是 QX 原生 `host-suffix`，必须 `opt-parser=false`，并且用 `qx/` 分片（整份 331030 行手机装不下）。
> 跨平台 Surge `.module`（sooyaaabo 8 个）与 SubStore / BoxJs / TikTok 需 `opt-parser=true`，见根配置。

## 解锁模块
127 个模块合并（BOBOLAOSHIV QX 原生 + sooyaaabo Surge 转 QX + yqc007 裸脚本），1661 + 184 + 78 条规则，hostname 1054 个。

## 原作者致谢
本仓库聚合了以下上游开源项目的成果，**向每一位原作者致谢**（完整清单见 `CREDITS.md`）：
- 广告域名：anti-AD / hwind2021 / NobyDa / AdGuard 全系 / EasyList 中英 / EasyPrivacy / StevenBlack / 1Hosts / PeterLowe
- 解锁模块：BOBOLAOSHIV587 / app2smile / NobyDa / sooyaaabo(Egern) / yqc007
- 自动检索新增源见 `DISCOVERED.md`（由 discover_sources.py 每日 GitHub 搜索验证后收录）

## 统计
- 聚合广告域名: 331030 个（切 11 片）
- 业务分流聚合: 由 build_merge.py 另生成
- 重写聚合: 由 build_rewrite.py 另生成
- 有效解锁模块: 127 个（合并 1661+184+78 条规则）

最后生成: 2026-12-19 10:09:35 UTC
