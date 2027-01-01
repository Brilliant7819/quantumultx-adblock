# quantumultx-adblock

个人 QuantumultX 配置 + 每日自动聚合的去广告 / 解锁远程规则。

主配置只保留 5 类远程引用：**1 条 Apple 智能分流、12 条广告分片、1 条业务分流聚合、1 条重写聚合、11 条跨平台模块**，仓库本体不含任何内联规则。

## 一份就够：直接拉主配置

```
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/quantumultx.conf
```

QX 里「配置文件 → 下载」拉这一个文件。仓库是公开的，所以两样东西按设计没放进来，导入后把旧的粘回去即可：

1. `[server_remote]` 里的节点订阅
2. `[mitm]` 里的 `passphrase` 与 `p12`

主配置已经包含：策略组、DNS（3 个上游 + 定向解析）、局域网 / VPN / iOS 更新本地规则、定时脚本。

## 分片数只有一个真源：主配置

`generator.py` 按 3 万域名一片动态切片，切出几片取决于当天域名总量；而 `[filter_remote]` 是手写的固定条数。两边一旦错位，多出来的片没人引用（等于白生成），少了的片直接 404。

现在由 `tools/even_chunks.py` 每天对账：**读 `quantumultx.conf` 里 `adblock-NN.list` 有几条 → 就把域名均分成几片 → 删掉多余的旧片 → 重写 `dist/qx-filter-remote.txt`**。改片数只改 conf，不用碰生成器；conf 里编号不连续或一条都没有，脚本直接 `exit 1` 让构建失败。当前 12 片 × 27,742 = 332,904 域名。

## 广告分流的红线：核心服务入口域不进 reject

广告分片排在最前且 `force-policy=reject`，一旦某个源里出现裸入口域（比如 `host-suffix, netflix.com, reject`），就是整站打死——Netflix 打不开、微信图片加载不出、淘宝白屏。生成链路现在有四道闸：

| 闸门 | 拦什么 | 例子 |
|---|---|---|
| `parse_abp_domains` | 带 `$third-party` / `$domain=` 的条件规则一律跳过，不再降级成无条件整域 reject | `\|\|netflix.com^$third-party` |
| `@@` 例外 | EasyList 的 `@@\|\|domain^` 白名单域名从结果里剔除 | `@@\|\|example.com^` |
| 源级 `[SKIP]` | 源名像分流表（china / apple / direct / proxy / global …）或成批出现入口域（≥30）→ 整源丢弃 | lonecoding 的 `China.list` |
| 域名级 `[GUARD]` | 真广告源里零星出现的入口域单独剔除，其余照收 | easyprivacy 的 12 个 |

保护名单覆盖约 150 个主流服务入口域（含 `cloudfront.net` / `akamaihd.net` / `azureedge.net` 这类 CDN 顶点域），以及 `weixin.qq.com` / `api.github.com` / `login.*` / `pay.*` 等关键子域；**子域广告照旧拦截**（`ads.zhihu.com`、`ichnaea.dradis.netflix.com` 仍在清单内）。生成结束前还有一条 `assert` 兜底，保护域残留在清单里就直接构建失败，不会推上去。

## 业务分流的合并规则

46 个上游规则集按优先级串成一条清单，同一域名只保留**第一次出现**的策略（专项源排在前面就专项胜出），否则 QX 的 `HOST` 优先于 `HOST-SUFFIX` 会让大类抢走专项落点（`tv.apple.com` 被「全球加速」抢走就是这个问题）。

易被抢的关键域用 `POLICY_PATCH` 钉死：`githubcopilot.com` / `api.githubcopilot.com` / `copilot.microsoft.com` / `claude.ai` → `💻 Ai`，`tv.apple.com` → `💻 国外影视`，`music.youtube.com` → `🎬 YouTube`，`chatgpt.com` → `OpenAI`，`snssdk.com` → `direct`（抖音主接口 `aweme.snssdk.com` 等都在它下面，GlobalMedia 把它划进海外影视走 proxy 会让抖音「请检查网络」），以及 Apple 智能 PCC 整组 → `AppleAI`、中文 Siri 整组 → `direct`。

类型白名单只留 QX 认的 `HOST` / `HOST-SUFFIX` / `HOST-KEYWORD` / `HOST-WILDCARD` / `IP-CIDR` / `IP6-CIDR` / `GEOIP`——上游里混着的 `USER-AGENT`、`IP-ASN` 在 QX 里是非法行，之前整理出过 190 条垃圾行。

## 只想加远程资源

不换整份配置时按下面四类引用，全部 `opt-parser=false`——文件已是 QX 原生语法，开解析器反而会把合法行改坏。

```ini
[filter_remote]
# Apple 智能：中文 Siri 直连 + PCC 走 AppleAI，必须排第一行
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/apple-ai.list, tag=自建-Apple智能, update-interval=86400, opt-parser=false, enabled=true

# 广告域名：33 万条切 12 片，单文件手机装不下才分片
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/qx/adblock-01.list, tag=自建-广告分流-01, force-policy=reject, update-interval=28800, opt-parser=false, enabled=true
# …02 至 12，完整清单见 dist/qx-filter-remote.txt
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/local-extra.list, tag=自建-补充分流, force-policy=reject, update-interval=86400, opt-parser=false, enabled=true

# 业务分流：46 个上游规则集合并成 1 条，行内自带策略，不需要 force-policy
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/rules-merged.list, tag=业务分流聚合, update-interval=28800, opt-parser=false, enabled=true

[rewrite_remote]
# 重写：开屏 / 信息流 / 脚本 / 解锁 + 第三方去广告，规则与 hostname 同文件
https://raw.githubusercontent.com/Brilliant7819/quantumultx-adblock/main/dist/rewrite-merged.conf, tag=重写聚合, update-interval=86400, opt-parser=false, enabled=true
```

跨平台 Surge/Egern 的 `.module`、Sub Store、BoxJs、TikTok 解锁用 `script-analyze-echo-response` 或 `[Rule]` / `[Map Local]` 结构，静态合并会丢功能，必须 `opt-parser=true` 单独引用。其中 sooyaaabo/Egern 的 8 个模块由 `build_modules.py` 每天抓上游原文、把 `script-path=` 指向死链脚本的行注释掉（如已停止解析的 `loon.103516.xyz`：`replace-body.js`、`JD_Price.js`），落盘 `dist/modules/<name>.module`，主配置引用的是仓内副本；Sub Store / BoxJs / TikTok 三条仍直接引用上游。

死脚本判定：域名在 `DEAD_HOSTS`、DNS 解析失败、HTTP 404/410。HTTP 403（如 `kelee.one` 对机房 IP 的 Cloudflare 拦截）不算死，真实设备能拉到，保留。

字节系（`snssdk` / `amemv` / `douyin` / `pstatp` / `toutiao` / `pglstatp` / `pangolin` / `bytedance` / `ixigua` / `zijieapi` / `tiktokv` / `pglstatp` / `fqnovel` / `byteimg` / `musical`）自带 SSL Pinning，域名进了 `[mitm] hostname` 会让 QX 握手失败（网络活动里 N/A + 红锁、0B），抖音直接「请检查网络」。`build_rewrite.py` 的 `NO_MITM_TOKENS` 把这些域名整族剔除出 MITM，对应重写规则一并删掉。

## Apple 智能（AppleFlow，零 MitM）

上游 [Kianuni/AppleFlow](https://github.com/Kianuni/AppleFlow) 只做「不用解密也能救活 Apple 智能」的精准域名分流，`build_appleflow.py` 每天抓它的 QX 版规则，落盘 `dist/apple-ai.list`（22 条），主配置把它排在 `[filter_remote]` **第一行**：

| 分组 | 规则 | 策略 | 为什么 |
|---|---|---|---|
| 中文 Siri | `guzzoni` / `siri` / `dejavu` / `sequoia` / `smoot` 等 5 条 | `direct` | 走代理或 Fake-IP 会立刻「我碰到了一点问题」，Spotlight 搜索也会报错 |
| Apple PCC | `issuer` / `ropes` / `mask*` / `app.apple.com` / `apple-relay.*` / `gspe1-ssl.ls.apple.com` 等 17 条 | `AppleAI` | 盲签名签发与 OHTTP 中继必须走支持 **UDP·QUIC** 的美区节点，直连会泄 CN IP，相册「高质量消除」报 `PrivateCloudComputeError 32033` |

- 策略组 `static=AppleAI, proxy, direct`：默认取顶部手动节点（建议美区、放行 UDP 443），切 `direct` 就等于放弃 PCC。
- 该清单**必须排在 `HOST-SUFFIX,apple.com,🍎 苹果服务` 之前**，否则 `app.apple.com`、`issuer.apple.com` 会被 Apple 大类抢走直连。
- 上游的 `Apple-AI-Ext`（OpenAI / Gemini / Anthropic / Grok）没有并入：这些域名 `rules-merged.list` 里 blackmatrix7 的专项已经覆盖，重复引入只会让两处策略名打架。Siri 里的 ChatGPT 扩展要用 `OpenAI` / `💻 Ai` 组，把该组选到代理即可。
- 全程 **零 MitM、零脚本**：`gspe1-ssl.ls.apple.com`（iOS 27.2+ 起强证书固定）与 `*.smoot.apple.com` 千万不要再加进 `[mitm] hostname`，加了反而断准入、坏 Spotlight。

另外修掉了一处线上长期存在的坏行：上游把注释写在规则行内（`HOST-SUFFIX,smoot.apple.com // Spotlight,全球加速`），`build_merge.py` 原来不剥行内 `//`，导致 9 条规则域名被污染成 `xxx // 注释` 被 QX 当非法行丢弃（`smoot`、`appsto.re`、`facetime.apple.com`、`apple-relay.apple.com` 等）。现在 `parse_line` 先剥 ` //` 再解析，`POLICY_PATCH` 同时把 PCC 域钉到 `AppleAI`、Siri 域钉到 `direct`。

## 产物清单

| 文件 | 内容 | 谁生成 |
|---|---|---|
| `quantumultx.conf` | 主配置（策略 / DNS / 本地规则 / 脚本），不含节点与证书 | 手工维护 |
| `dist/qx/adblock-01..12.list` | 广告域名分流分片（QX `host-suffix`，332,904 条，每片 27,742 条 / 约 1.2 MB） | `generator.py` + `even_chunks.py` 均分 |
| `dist/qx-filter-remote.txt` | 上表 12 条分片的可复制引用清单 | `even_chunks.py` |
| `dist/apple-ai.list` | AppleFlow 零 MitM 分流（中文 Siri 直连 + Apple PCC 走 `AppleAI`，22 条） | `build_appleflow.py` |
| `dist/rules-merged.list` | 业务分流聚合（46 个上游，56,400 条，行内带策略；行内 `//` 注释已剥离） | `build_merge.py` |
| `dist/rewrite-merged.conf` | 重写聚合（3,120 条规则 + 2,223 hostname，通配压缩后 367 KB；字节系域名不进 MITM） | `build_rewrite.py` |
| `dist/modules/*.module` | 8 个 sooyaaabo/Egern 模块的仓内副本（已注释死链脚本行，仍靠 QX 在线解析器转换） | `build_modules.py` |
| `dist/splash-killer.js` | 开屏 / 信息流注入脚本，被重写聚合引用 | `generator.py` |
| `dist/clash-adblock.list` | Clash 规则集（`DOMAIN-SUFFIX`） | `generator.py` |
| `dist/local-extra.list` | 手工补充广告分流（含 新2048 广告 `adsbidding.togothermany.cn`、`szminorshort.weixin.qq.com`、`szextshort.weixin.qq.com`） | 手工维护 |
| `dist/unlock-local.conf` | 手工本地解锁规则，供重写聚合消费 | 手工维护 |
| `dist/CREDITS.md` / `DISCOVERED.md` / `sources.json` | 上游致谢、自动检索记录 | `generator.py` / `discover_sources.py` |

`adblock-splash.conf`、`adblock-feed.conf`、`adblock-script.conf`、`unlock-merged.conf` 仍在 CI 运行内生成，但只作为 `build_rewrite.py` 的输入，已由 `.gitignore` 排除，不再每天提交一份被聚合覆盖的旧副本。`splash-killer.list`（13MB 全量版）与 `feed-killer.js` 已停止生成——前者与分片内容完全同源且无人引用，后者在重写聚合里被引用 0 次。

## 每日流水线

`每日广告资源聚合`（cron 04:17 UTC = 北京 12:17，也支持手动 `Run workflow`）：

```
discover_sources.py   搜索并验证新的上游源（失败不阻塞）
        ↓
generator.py          聚合广告域名 → qx/ 分片 + clash-adblock.list + splash-killer.js
                      同时生成 4 个中间 conf 供下一步读取
        ↓
even_chunks.py        按 conf 声明的片数均分域名、删旧片、重写 qx-filter-remote.txt
        ↓
build_merge.py        46 个业务规则集 → rules-merged.list
build_rewrite.py      中间 conf + 第三方原生 conf → rewrite-merged.conf
build_appleflow.py    Kianuni/AppleFlow 的 QX 规则 → apple-ai.list（Siri 直连 + PCC 走 AppleAI）
build_modules.py      8 个 Egern .module → dist/modules/（剔死链脚本）
        ↓
git commit & push     git add -A dist/
```

本地重跑：

```bash
python generator.py               # 全量重建（约 10 分钟，拉 300+ 上游）
python generator.py --check-only  # 只探测上游可达性
python tools/even_chunks.py       # 按 conf 片数均分（幂等，片数不变时 md5 不变）
python build_merge.py             # 重建业务分流聚合
python build_rewrite.py           # 重建重写聚合
python build_appleflow.py         # 重建 Apple 智能分流（上游 AppleFlow，22 条）
python build_modules.py           # 重建 8 个跨平台模块副本（剔死链脚本）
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
业务分流来自 blackmatrix7 的 46 个细分规则集（AI / 影视 / 游戏 / 开发工具 / 音乐各有专项）与 ConnersHua RuleGo；
解锁与去广告重写来自 BOBOLAOSHIV587、app2smile、NobyDa、sooyaaabo/Egern、yqc007、ddgksf2013、blackmatrix7、chavyleung 等；
Apple 智能与中文 Siri 分流来自 Kianuni/AppleFlow（MIT，零 MitM 方案与 PCC 域名集）。
完整清单见 `dist/CREDITS.md`，自动检索新增源见 `dist/DISCOVERED.md`。规则版权归各原作者，本仓库只做聚合与格式转换。
