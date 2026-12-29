# 出海罗盘 · Overseas Compass

🚀 **在线演示（点开就能玩）**：https://aurora-gift.github.io/overseas-compass/prototype/

**公开信号驱动的中资企业出海信息平台** —— 从公告、招聘与新闻信号中发现企业出海计划，为银行客户经理提供可审计的出海阶段判断、跨境金融需求预测与风险预警。

> **English summary**: Overseas Compass is a public-signal platform that tracks Chinese new-energy companies expanding into Southeast Asia and the Middle East. It turns announcements, official hiring pages and news into auditable evidence chains, an explainable "expansion intention index", a validated logistic-regression model (PR-AUC 0.416, Precision@10 60% on a time-split test), and near-real-time monitoring (GDELT news, FX moves, OFAC list changes). The prototype runs fully offline in the browser. Feedback via Issues is very welcome — see the question list below.

![status](https://img.shields.io/badge/status-prototype-orange) ![license](https://img.shields.io/badge/license-MIT-blue)

## 为什么做这个

银行想在企业真正出海之前识别其跨境金融需求（开户、现金管理、外汇避险、贸易融资、担保），但公开信息分散在公告、招聘、招标与新闻里，且强弱信号混杂。本项目把这些信号结构化成一条可核查的链：

**公开信号 → 事件抽取 → 企业-项目图谱 → 出海阶段判定（探索/落地/扩张/成熟）→ 金融需求匹配 → 风险预警 → 客户经理行动清单**

每个判断都能点开看到证据原文、来源链接与置信度——我们称之为「可审计的判断」，而不是信息聚合看板。

## 当前规模与指标（2026-12-28 快照）

| 项目 | 数值 |
|---|---|
| 企业池 | 70 家新能源上市公司（光伏/储能、锂电、新能源车链） |
| 覆盖区域 | 东南亚 + 中东 |
| 真实公开信号 | 150 条（公告 49 / 新闻 87 / 企业官网招聘 14），逐条带来源链接 |
| 已知案例回测 | 10 个里程碑事前可识别 8/10，提前量中位 631 天 |
| 模型 | 企业×季度面板 418 行（含负样本），逻辑回归 |
| 时间切分测试 | PR-AUC **0.416**（基线 0.155）、Precision@10 **60%**、召回 68.9%、精确率 30.1% |
| 规则版对照 | 同口径 PR-AUC 0.155、P@10 为 0 |
| 制裁筛查 | OFAC SDN 名单（19,635 条）真实筛查，70 家精确命中 0 家 |

精确率约 30% 的定位是**预警名单排序**而非预言；局限见下文，我们如实标注。

## 功能

- **企业池与筛选**：按区域/阶段/产业链筛选，意向指数四分项可解释
- **全景三视图**：ECharts 国家分布、Cytoscape 企业-国家-产业链图谱、vis-timeline 信号时间线，联动过滤
- **证据链下钻**：企业详情含信号时间线、证据原文、来源链接、阶段判定理由
- **模型验证页**：指标、校准、系数解释、命中/误报/漏报案例
- **风险预警**：汇率波动、制裁名单变更、新信号命中；数据新鲜度条
- **生态连接目录**：律所/会计师/咨询/海外园区等服务资源目录设计（不虚构合作方）
- **苹果风格 UI**：毛玻璃导航、大圆角卡片、深/浅色模式，离线零 CDN

## 数据来源与合规

- **上市公司公告**（巨潮资讯等法定披露）：主信号，低频增量采集，引用原文链接
- **企业官网/ATS 招聘页**：领先信号；不抓取招聘平台（其条款普遍禁止）
- **GDELT 新闻索引**：只存标题/链接/时间/来源元数据，正文回链原文，尊重版权
- **OFAC SDN 名单**：美国财政部公开下载，名称筛查非制裁认定
- **汇率**：Frankfurter/ECB 与 open.er-api 公开参考价
- 招标信息海外覆盖有限，仅作定向核验，不宣称全量

数据文件只包含公开信号的标题、链接与短摘要片段。

## 运行方式

原型（离线，无需后端）：

```bash
# 直接用浏览器打开
open prototype/index.html
```

准实时监控（Python 标准库，无需 API Key）：

```bash
cd monitor && python3 monitor.py --timespan 3d
```

模型复现（需要 scikit-learn / NumPy / SciPy）：

```bash
python3 model/model_v3.py
```

## 仓库结构

```
prototype/   苹果风前端原型（vendor 本地打包，离线可演示）
monitor/     准实时监控脚本（GDELT / 汇率 / OFAC）+ 哈希链档案
model/       面板构建与逻辑回归模型脚本、面板数据
docs/        数据源蓝图、监控说明、技术调研、差异化说明（公开版）
```

## 局限（如实标注）

- 企业池按“已有出海动作”事后选取，存在选择偏差
- 信号为人工核验样本而非全量，标签有漏检噪声
- 招聘特征在面板期近乎全零，已剔除待前瞻重估
- 418 行试点模型指标置信区间宽；新闻占比偏高
- 工商/进出口/备案/专利数据为设计接入项，尚未落地
- 监控为准实时（分钟~小时级），非毫秒级；公告为日级批处理设计

## AI 使用披露

本项目在开发过程中使用了 AI 工具辅助调研、编码与文档撰写；数据均为真实公开信号并逐条保留来源，模型指标由脚本真实计算，局限如实标注。我们支持如实披露 AI 使用。

## 比赛说明

本项目为 2026–2027 第二十二届「花旗杯」金融创新应用大赛赛道二「出海罗盘」参赛作品，公开仓库用于收集社区评价与建议。

## 欢迎评价 🙏

非常希望听到你的看法，请通过 [Issues](../../issues) 告诉我们（也可用仓库内的反馈模板）：

1. **数据**：信号来源与证据链是否可信？哪些数据源应该补？
2. **模型**：负样本口径、精确率 30% 的定位是否合理？特征还缺什么？
3. **页面**：三视图与苹果风 UI 体验如何？演示时哪里会卡住？
4. **银行视角**：如果你是客户经理，这个名单/预警你会用吗？还缺什么动作？
5. **合规**：数据采集与引用方式有没有风险？

## License

MIT（见 [LICENSE](LICENSE)）。第三方组件（ECharts、Cytoscape.js、vis-timeline 等）保留各自许可证，见 `prototype/THIRD_PARTY_NOTICES.md` 与 `prototype/vendor/licenses/`。
