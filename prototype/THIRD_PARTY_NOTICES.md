# Third-Party Notices — 「出海罗盘」prototype vendor

本目录 `vendor/` 下的前端库均为本地打包（vendored）的第三方开源组件，
于 2026-12-28 从官方 npm registry tarball 下载，未作任何修改（原样复制
tarball 内的发行文件）。下载时已按 npm registry 公布的 `dist.integrity`
（SHA-512）逐一校验 tarball，全部一致。原型运行时不依赖 CDN，
也不包含任何地图底图/瓦片。

## 总览

| 组件 | 版本 | 许可证 | 本地文件 | 大小 (bytes) | 浏览器全局变量 |
|---|---|---|---|---|---|
| Apache ECharts | 6.1.0 | Apache-2.0 | `vendor/echarts.min.js` | 1,121,883 | `echarts` |
| Cytoscape.js | 3.35.1 | MIT | `vendor/cytoscape.min.js` | 443,591 | `cytoscape` |
| vis-timeline (+ vis-graph2d) | 8.8.5 | Apache-2.0 OR MIT（双许可，任选其一） | `vendor/vis-timeline-graph2d.min.js` | 528,219 | `vis`（含 `vis.Timeline`、`vis.DataSet` 等） |
| vis-timeline 样式 | 8.8.5 | 同上 | `vendor/vis-timeline-graph2d.min.css` | 19,806 | — |

许可证全文随附于 `vendor/licenses/`（见各组件条目），本文件同时给出
官方链接。分发本原型时请保留 `vendor/licenses/` 与本文件。

---

## 1. Apache ECharts 6.1.0

- **用途**：图表渲染（柱/线/散点/热力/桑基等统计图）。
- **许可证**：Apache License 2.0
  - 全文（本地）：`vendor/licenses/echarts-LICENSE.txt`
  - 全文（官方）：https://www.apache.org/licenses/LICENSE-2.0
  - NOTICE（本地，Apache-2.0 §4(d) 要求保留）：`vendor/licenses/echarts-NOTICE.txt`，内容为：

    ```
    Apache ECharts
    Copyright 2017-2026 The Apache Software Foundation

    This product includes software developed at
    The Apache Software Foundation (https://www.apache.org/).
    ```

- **来源**：官方 npm 包 `echarts@6.1.0`
  - tarball：https://registry.npmjs.org/echarts/-/echarts-6.1.0.tgz
  - tarball SHA-512 integrity（已校验一致）：
    `sha512-q0yaFPggC9FUdsWH4blavRWFmxdrIodbkoKNAjJudAI6CA9gNPxHtV2RcZNEepZVlk4yvBYkOkbk6HIVpIyHZA==`
  - 取用文件：tarball 内 `package/dist/echarts.min.js`（UMD 全量包）
  - 本地文件 SHA-256：
    `b66b25aeb4df84e33199dc21694014d336d222cbd9deb0e5a7c14bd6aa0d0fd0`
  - 项目主页：https://echarts.apache.org ；源码：https://github.com/apache/echarts
- **说明**：`dist/echarts.min.js` 为自包含 UMD 包，已内含其依赖
  zrender 6.1.0 与 tslib 2.3.0（见上游 `package.json` 的 dependencies），
  无需再单独引入。未引入 `dist/extension/bmap.js`（百度地图扩展），
  原型不使用任何地图底图。
- **基本用法**：

  ```html
  <script src="vendor/echarts.min.js"></script>
  <script>
    const chart = echarts.init(document.getElementById('chart'));
    chart.setOption({ xAxis: {type: 'category', data: ['A','B']},
                      yAxis: {}, series: [{type: 'bar', data: [1, 2]}] });
  </script>
  ```

## 2. Cytoscape.js 3.35.1

- **用途**：关系网络图（企业/供应链/股权等图谱）的渲染与布局。
- **许可证**：MIT
  - 全文（本地）：`vendor/licenses/cytoscape-LICENSE.txt`
    （Copyright (c) 2016-2026, The Cytoscape Consortium）
  - 全文（官方）：https://opensource.org/license/mit
- **来源**：官方 npm 包 `cytoscape@3.35.1`
  - tarball：https://registry.npmjs.org/cytoscape/-/cytoscape-3.35.1.tgz
  - tarball SHA-512 integrity（已校验一致）：
    `sha512-Eq7vF+RzjDVmUrfm/FpgVHHhnHKEjHLhbLlvbLfsUnDYgQHZ3WoQzMUWPz5F5OCDSBmoobMmL5xGqvrPOmzcAg==`
  - 取用文件：tarball 内 `package/dist/cytoscape.min.js`（UMD 包，无运行时依赖）
  - 本地文件 SHA-256：
    `01f8eb13651e2ab576d59b3757006707a916e460828707de37a34b40b7a0ff06`
  - 项目主页：http://js.cytoscape.org ；源码：https://github.com/cytoscape/cytoscape.js
- **基本用法**：

  ```html
  <script src="vendor/cytoscape.min.js"></script>
  <script>
    const cy = cytoscape({
      container: document.getElementById('cy'),
      elements: [ {data: {id: 'a'}}, {data: {id: 'b'}},
                  {data: {id: 'ab', source: 'a', target: 'b'}} ],
      layout: {name: 'cose'}
    });
  </script>
  ```

## 3. vis-timeline 8.8.5（含 vis-graph2d，standalone UMD）

- **用途**：时间轴/事件线（政策与项目里程碑）渲染；同包含 Graph2d。
- **许可证**：Apache-2.0 OR MIT 双许可，使用者任选其一
  （`SPDX-License-Identifier: Apache-2.0 OR MIT`）
  - 说明（本地）：`vendor/licenses/vis-timeline-LICENSE.md`
    （Copyright (c) 2014-2017 Almende B.V. and contributors;
     Copyright (c) 2017-2019 vis.js contributors）
  - Apache-2.0 全文（本地）：`vendor/licenses/vis-timeline-LICENSE.Apache-2.0.txt`
    ；官方：https://www.apache.org/licenses/LICENSE-2.0
  - MIT 全文（本地）：`vendor/licenses/vis-timeline-LICENSE.MIT.txt`
    ；官方：https://opensource.org/license/mit
- **来源**：官方 npm 包 `vis-timeline@8.8.5`
  - tarball：https://registry.npmjs.org/vis-timeline/-/vis-timeline-8.8.5.tgz
  - tarball SHA-512 integrity（已校验一致）：
    `sha512-2QQ+uOf52hRyZJxBRyNHrUtQNyWNWcW5HNHb/CBkahlq01UDRYY+wbhG1MMaeirohtZhMadcaueBDH2NYuhhtA==`
  - 取用文件：tarball 内 `package/standalone/umd/vis-timeline-graph2d.min.js`
    与 `package/styles/vis-timeline-graph2d.min.css`
  - 本地文件 SHA-256：
    - JS：`f5105ac0d95230cc4e62f47e178a534b6b99e45f89e9faa9c56e3b4deeb15319`
    - CSS：`2915c88f725cea4b4533813473d9374cf151aeb87783623720656fa285e51255`
  - 项目主页：https://visjs.github.io/vis-timeline/ ；源码：https://github.com/visjs/vis-timeline
- **standalone 说明（重要）**：取用的是 **standalone** UMD 构建，
  已内含其 peer 依赖，**无需再单独引入 vis-data**。全局 `vis` 直接暴露
  `vis.Timeline`、`vis.Graph2d`、`vis.DataSet`、`vis.DataView`、
  `vis.moment`、`vis.util`、`vis.Hammer`、`vis.keycharm` 等。
  上游 `package.json` 中 standalone 构建锁定的内含依赖版本包括
  vis-data 8.0.6、vis-util 6.0.4、moment 2.31.0、@egjs/hammerjs 2.0.17、
  keycharm 0.4.0、component-emitter 1.3.1、propagating-hammerjs 3.0.0、
  uuid 14.0.3、xss 1.0.17（均为宽松许可证：MIT / Apache-2.0 双许可等）。
  切勿改用 `peer/umd/` 构建——那一版不含上述依赖，浏览器中会缺
  vis-data/moment 等而报错。
- **基本用法**（CSS 必须引入，否则时间轴无样式）：

  ```html
  <link rel="stylesheet" href="vendor/vis-timeline-graph2d.min.css">
  <script src="vendor/vis-timeline-graph2d.min.js"></script>
  <script>
    const items = new vis.DataSet([
      {id: 1, content: '里程碑', start: '2027-02-28'}
    ]);
    const timeline = new vis.Timeline(
      document.getElementById('timeline'), items, {});
  </script>
  ```

---

## 验证记录（2026-12-28）

- 三个 JS 均通过 `node --check` 语法解析。
- 在模拟浏览器全局（无 `module`/`exports`/`define`）的 Node `vm`
  上下文中三件套可同页共载、无全局冲突：
  `echarts.version === '6.1.0'`、`cytoscape.version === '3.35.1'`；
  Cytoscape headless 建图（2 节点 1 边）成功；
  `typeof vis.Timeline === 'function'` 且 `new vis.DataSet([...])`
  读写成功（证明 standalone 自带 vis-data）。
- CSS 花括号配平（184/184），含 `.vis-timeline`、`.vis-item` 等关键选择器。

## 注意事项

- `vis-timeline-graph2d.min.js` 与 `.min.css` 末尾保留上游的
  `sourceMappingURL` 注释，指向未随附的 `.map` 文件（JS map 约 2.1 MB，
  故未打包）。正常运行不受影响，仅打开浏览器开发者工具时可能出现
  一条 source map 404；如介意可在整合时删除该行注释（属本地修改，
  需在分发说明中标注）。
- ECharts 与 Cytoscape 的 min 包无 `sourceMappingURL` 注释，无此问题。
- 升级任一组件时：重新从官方 npm tarball 取文件、校验 integrity、
  更新本文件的版本/大小/SHA-256，并同步 `vendor/licenses/`。

| scikit-learn | 1.10.0 | BSD-3-Clause | PyPI（离线训练逻辑回归模型，产出 model.json/model.js；运行时页面不依赖） |
| NumPy / SciPy | 随 scikit-learn | BSD-3-Clause | PyPI（模型训练依赖，离线使用） |

> 说明：scikit-learn/NumPy/SciPy 仅用于离线训练与验证，演示包运行时不包含其代码；
> 仍在此列明以完整披露技术栈与许可证。模型脚本见 model/model_v3.py。

---

## v4 界面改版说明（2026-12-28）

v4 仅借鉴 Apple Human Interface Guidelines 的通用设计语言（语义色、
毛玻璃材质、分段控件、系统字体栈、大标题排版），CSS 为团队自写，
未新增任何第三方库。未使用 Apple 商标/Logo，未打包 SF 字体或
SF Symbols；页面图标为内联 SVG 自绘。字体通过 `-apple-system`
等系统字体栈调用用户设备自带字体，不分发任何字体文件。
