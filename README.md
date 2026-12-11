# quantumultx-adblock

个人 QuantumultX 配置 + 每日自动聚合的去广告 / 解锁远程规则。

主配置只保留 4 类远程引用：**1 条业务分流聚合、11 条广告分片、1 条重写聚合、11 条跨平台模块**，仓库本体不含任何内联规则。

## 一份就够：直接拉主配置

```
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/quantumultx.conf
```

QX 里「配置文件 → 下载」拉这一个文件。仓库是公开的，所以两样东西按设计没放进来，导入后把旧的粘回去即可：

1. `[server_remote]` 里的节点订阅
2. `[mitm]` 里的 `passphrase` 与 `p12`

主配置已经包含：策略组、DNS（3 个上游 + 定向解析）、局域网 / VPN / iOS 更新本地规则、定时脚本。

## 只想加远程资源

不换整份配置时按下面四类引用，全部 `opt-parser=false`——文件已是 QX 原生语法，开解析器反而会把合法行改坏。

```ini
[filter_remote]
# 广告域名：30 万条切 11 片，单文件手机装不下才分片
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/qx/adblock-01.list, tag=自建-广告分流-01, force-policy=reject, update-interval=28800, opt-parser=false, enabled=true
# …02 至 11，完整清单见 dist/qx-filter-remote.txt
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/local-extra.list, tag=自建-补充分流, force-policy=reject, update-interval=86400, opt-parser=false, enabled=true

# 业务分流：22 个上游规则集合并成 1 条，行内自带策略，不需要 force-policy
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/rules-merged.list, tag=业务分流聚合, update-interval=28800, opt-parser=false, enabled=true

[rewrite_remote]
# 重写：开屏 / 信息流 / 脚本 / 解锁 + 第三方去广告，规则与 hostname 同文件
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/rewrite-merged.conf, tag=重写聚合, update-interval=86400, opt-parser=false, enabled=true
```

跨平台 Surge/Egern 的 `.module`（sooyaaabo 8 个）、Sub Store、BoxJs、TikTok 解锁用 `script-analyze-echo-response` 或 `[Rule]` / `[Map Local]` 结构，静态合并会丢功能，必须 `opt-parser=true` 单独引用，具体行见主配置 `[rewrite_remote]` 段。

## 产物清单

| 文件 | 内容 | 谁生成 |
|---|---|---|
| `quantumultx.conf` | 主配置（策略 / DNS / 本地规则 / 脚本），不含节点与证书 | 手工维护 |
| `dist/qx/adblock-01..11.list` | 广告域名分流分片（QX `host-suffix`，约 30 万条） | `generator.py` |
| `dist/rules-merged.list` | 业务分流聚合（22 个上游，行内带策略） | `build_merge.py` |
| `dist/rewrite-merged.conf` | 重写聚合（3188 条规则 + 2643 hostname） | `build_rewrite.py` |
| `dist/splash-killer.js` | 开屏 / 信息流注入脚本，被重写聚合引用 | `generator.py` |
| `dist/clash-adblock.list` | Clash 规则集（`DOMAIN-SUFFIX`） | `generator.py` |
| `dist/local-extra.list` | 手工补充广告分流 | 手工维护 |
| `dist/unlock-local.conf` | 手工本地解锁规则，供重写聚合消费 | 手工维护 |
| `dist/CREDITS.md` / `DISCOVERED.md` / `sources.json` | 上游致谢、自动检索记录 | `generator.py` / `discover_sources.py` |

`adblock-splash.conf`、`adblock-feed.conf`、`adblock-script.conf`、`unlock-merged.conf` 仍在 CI 运行内生成，但只作为 `build_rewrite.py` 的输入，已由 `.gitignore` 排除，不再每天提交一份被聚合覆盖的旧副本。`splash-killer.list`（13MB 全量版）与 `feed-killer.js` 已停止生成——前者与 11 个分片内容完全同源且无人引用，后者在重写聚合里被引用 0 次。

## 每日流水线

`每日广告资源聚合`（cron 04:17 UTC = 北京 12:17，也支持手动 `Run workflow`）：

```
discover_sources.py   搜索并验证新的上游源（失败不阻塞）
        ↓
generator.py          聚合广告域名 → qx/ 11 分片 + clash-adblock.list + splash-killer.js
                      同时生成 4 个中间 conf 供下一步读取
        ↓
build_merge.py        22 个业务规则集 → rules-merged.list
build_rewrite.py      中间 conf + 第三方原生 conf → rewrite-merged.conf
        ↓
git commit & push     git add -A dist/
```

本地重跑：

```bash
python generator.py               # 全量重建
python generator.py --check-only  # 只探测上游可达性
python build_merge.py             # 重建业务分流聚合
python build_rewrite.py           # 重建重写聚合
```

## Clash 用法（电脑端）

```yaml
rule-providers:
  adblock:
    type: http
    behavior: classical
    url: https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/clash-adblock.list
    path: ./ruleset/clash-adblock.list
    interval: 86400

rules:
  - RULE-SET,adblock,REJECT
```

只覆盖域名层。QX 的解锁与去开屏靠 `script-response-body` 改写响应体，Clash 系没有这个能力，无法移植。

## 上游与致谢

广告域名来自 anti-AD、hwind2021、NobyDa、AdGuard 全系、EasyList 中英、EasyPrivacy、StevenBlack、1Hosts、PeterLowe 等；
解锁与去广告重写来自 BOBOLAOSHIV587、app2smile、NobyDa、sooyaaabo/Egern、yqc007、ddgksf2013、blackmatrix7、chavyleung 等。
完整清单见 `dist/CREDITS.md`，自动检索新增源见 `dist/DISCOVERED.md`。规则版权归各原作者，本仓库只做聚合与格式转换。
