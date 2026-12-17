# 测试点与模型

## 核心方法论（设计前先读）

### 一、功能点定义（强制）— 功能点 ≠ 需求点

- 功能点不是直接复制 XMind / PRD 里的需求描述。
- 判断标准（同时满足）：**可观测**（明确输入/输出或状态变化）、**可测试**（可设计用例验证）、**原子性**（不可再分的最小可测单元）、**业务价值**（对用户有明确意义）。
- 分类：数据展示类 / 数据操作类 / 流程类 / 交互类 / 系统功能类 / 特殊功能类。
- 梳理原则：以**页面 / 二级页为单位**；功能类型 = 列表展示 / 搜索 / 新增 / 编辑 / 详情 / 删除 / 导入导出。
- 详见 `references/function_points.md`。

### Step 2–3 · 功能点和测试点

按 test_methods.md 和 testpoint_checklist.md 建立测试点。先对照来源逐一标记可测、待补充、明确排除。只分解可测行。没有契约时以确认的原始规则为准。对用户只要测试点的情况，交付 test_output/{版本+需求名}/testpoint/{版本} 测试点.md，写明来源、场景和覆盖意图，无需生成用例。

### Step 3.5 · 等价类和边界

新用例将等价类代表、边界及预期存入 delivery.md 的 design_plan.json。无序集合按不同处理结果划分类别。闭区间可用 ranges 展开，排他阈值、非均匀刻度等用 points 明列并说明依据。
已有 Markdown 矩阵的项目继续按 equivalence_matrix.md 分设计和回填两轮执行 matrix_lint.py，只对使用矩阵的方法检查回指。其余场景用计划点、契约、状态边或组合模型追溯。

### Step 3.6 — 状态模型（强制中间产物 · **仅状态型功能点**）

矩阵管「一个**字段**的取值域」，本步管「一个**对象**的生命周期」。两者是正交维度，不互相替代；**非状态型功能点整步跳过**（在测试点里记一句「非状态型」），不要为流程完整硬造状态机。

- **触发判据（命中任意一条才建）**：需求里有明确状态名词（待机/下载中/已登录/会话过期/已配对）；有时序词（之后/直到/仅当/不再/超时/恢复/断开/中断/重试）；是升级·配对·连接·登录·休眠·模式切换这类生命周期；缺陷历史出现过"状态不对"。
- **规范**：`references/state_model.md`。核心是**一条边一行 + 每条边都有 `action`**：`状态 / 事件 / 守卫 / 目标状态 / 迁移动作·可观测结果 / 覆盖 R-ID`，外加**非法迁移清单**（状态表里那些"不该发生"的格子，一格一条）。
- **产物（JSON 是唯一事实来源，Markdown 由它渲染，禁止两边各改一半）**：`test_output/{版本+需求名}/testpoint/state_model.json` + `.../状态模型.md`
- **校验命令**：
  ```bash
  # 建完模型先 lint：检查点⓪ 人审必须 --strict（缺 action / 缺 expect 即阻断）
  python scripts/state_model.py lint testpoint/state_model.json --strict \
         --requirement-rules requirements.json -o testpoint/状态模型lint.md
  # 渲染人审用 Markdown（检查点⓪ 要看的表）
  python scripts/state_model.py render testpoint/state_model.json -o testpoint/状态模型.md
  # 出完用例再数覆盖：默认 --gate off 只出数；项目确认口径后再 downgrade 到 warn/block
  python scripts/state_model.py cover testpoint/state_model.json test_cases.json \
         --gate warn -o testpoint/状态覆盖报告.md
  ```
- **覆盖算术（分子只认显式 `state_path`，不做文本推断）**：状态覆盖（只报告）/ **0-switch 迁移覆盖**（主门槛，默认下限 90%）/ 1-switch 迁移对覆盖 / 非法迁移尝试数 / round-trip 条数。落在本模块但没写 `state_path` 的用例单列「未归因」，**不计入覆盖**。
- **为什么强制**：同样是 6 条用例、同样优先级形状，不写回滚路径的一组 0-switch 只有 71%，补齐的一组 100%，而预审 14 项与评分的输出**逐字相同**——这个差距目前对任何闸门都不可见。真实库 T5102 有 40.5% 的用例落在状态型模块，其中显式迁移写法只有 2.5%。
- **建完必过人审五问**（`state_model.md` 第八节）：模型错会导致覆盖算术全错，而"看起来完整"的模型比缺失的更危险。

**本步输出**：`state_model.json` + 状态模型 Markdown + lint 报告（非状态型功能点：无产物，记一句豁免）。

### Step 3.7 — 组合交互模型（强制中间产物 · **仅多因子功能点**）

矩阵管「一个**字段**的取值域」，状态模型管「一个**对象**的生命周期」，本步管「**多个环境因子的交互**」。三者正交：同一功能点可以同时有矩阵行、迁移边和组合标注；**单因子功能点整步跳过**（记一句「单因子，不建模型」），不要为流程完整硬造因子。

- **触发判据（命中任意一条才建）**：用例会被多个环境维度同时影响（设备型号 × 网络 × 版本 × 语言 × 账号类型）；缺陷历史出现过「某机型某网络才有」；兼容/回归类模块。
- **规范**：`references/comb_model.md`。核心是**因子-水平模型 + 约束**：每个水平必须带 `source`（需求/BUG/机型清单），每条 `forbidden` 约束必须带 `reason` + `source`。
- **产物（JSON 是唯一事实来源，Markdown 由它渲染）**：`test_output/{版本+需求名}/testpoint/factors.json` + `comb_matrix.json`（生成行）+ `组合模型.md`
- **校验命令**：
  ```bash
  # 建完模型先 lint（R1 水平无锚点 / R2 通配未声明 covers / R4 因子数失控 …）
  python scripts/comb_model.py lint testpoint/factors.json --gate warn -o testpoint/组合模型lint.md
  # 生成组合行（默认 2-way pairwise；高危交互用 --strength 3）
  python scripts/comb_model.py gen testpoint/factors.json -o testpoint/comb_matrix.json
  # 出完用例再数覆盖：四态，缺口直接成派活清单
  python scripts/comb_model.py cover test_cases.json --factors testpoint/factors.json \
         --gate warn -o testpoint/组合覆盖报告.md
  ```
- **覆盖算术（唯一口径）**：`因子对覆盖 = covered / (宇宙 − illegal − wildcard_declared)`。四态：`covered` 进分子分母 / `missing` = 缺口清单 / `wildcard` **单列比例、绝不折算** / `illegal` 不进分母（用例若命中单独告警）。
- **「公共」是适用范围，不是通配**：必须声明 `covers`（`公共` = T5102 + T5107 都测；**T5102=竖屏、T5107=横屏**），按 fan-out 展开成多个真实水平。声明后真实库 T5102 覆盖率 43.8% → **68.8%**、通配率 89.8% → **0%**；未声明才剔出分母。
- **为什么强制**：同 16 条用例、业务内容逐字相同，只改环境因子取值——单组合 **3/21 = 14.3%**、OFAT 13/21 = 61.9%、pairwise **21/21 = 100%**，而预审 14 项与评分对三组输出**逐字节相同**。14.3% 与 100% 覆盖在现有闸门上同分，这是六种黑盒方法里唯一「完全不可见」的维度。
- **三条红线**：① pairwise 覆盖 ≠ 充分（3-way 以上高危交互必须 `--strength 3`）② 生成行 ≠ 用例（一行对应至少一个可判定的场景）③ **约束写错比不写更危险**——把真实组合判成非法，等于合法删掉本该做的测试，约束必须带 `source` 并在检查点⓪ 让产品签字。
- **与预审的接口（opt-in）**：`prescreen.py --comb-matrix <矩阵>` 启用第 12c 项——声称「组合测试法」或「正交分析法」的用例必须写 `facets` 且落在合法组合内（`illegal` / `unmapped` / `no_facets` 阻断，通配只告警）。**不传参数该项不执行**，存量库零影响。

**本步输出**：`factors.json` + `comb_matrix.json` + 组合模型 Markdown + lint 报告（单因子功能点：无产物，记一句豁免）。
