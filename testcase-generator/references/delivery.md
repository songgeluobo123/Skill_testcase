# 用例设计与交付

### Step 4 · 用已确认的规则建立计划

针对已确认、可测试的需求另存 scoped_rules.json，使用带有 id、text、priority、来源的对象数组或含 rules 的对象。保留原始清单并逐项对账，排除和待确认项逐条记理由。不可为通过检查删规则。规则优先级由项目确认，缺失时不得推断为非 P0。

按 test_methods.md 把必须覆盖的点写入 design_plan.json。此文件在用例生成前确定，修改判据须回查来源。相同阈值范围可一次声明。下例假设数量为 1 到 10 的整数，越界拒绝且旧值保持为 5，另有设置页查看版本的需求。

```json
{
  "ranges": [
    {"id":"Q","rule":"R-001","field":"数量","min":1,"max":10,"step":1,
     "when":"提交数量{value}","accept":"已保存数量为{value}","reject":"拒绝保存，原数量保持为5"}
  ],
  "points": [
    {"id":"V","rule":"R-002","method":"场景法","given":"已打开设置页",
     "when":"点击关于","then":"显示版本号2.1"}
  ]
}
```

- ranges 只接收等距闭区间。工具取每端及其两侧的邻值并去重。写明原值的前置条件，核对输入通道是否可达。格式、空值、步长不合法和权限等另列 points。若两侧拒绝文案不同，用独立 points。
- points 含唯一 id、rule、method、when 和 then。可选 given 为一行前置，data 为输入对象，invalid_fields 列出有意非法字段。预期应能区分最可能的错误实现。设计依据缺失时回到分析阶段。
- 等价类附 partition 和 data，手工边界附 boundary 和 data，写清界限、开闭和步长。状态附 given 与 state_path 数组。判定表附 conditions，例如 {"角色":"管理员","状态":"草稿"}。组合附 facets，正交表另附 array_row，错误推测附 defect。条件与因子用能在前置、环境或步骤找到的取值文本。
- 计划点的 when 和 then 是一对具体步骤与预期。程序按行核对，忽略编号及末尾句号。相同意思但措辞不同会触发复核。统一用词前先查原文。只匹配文字不能证明计划正确。

### Step 5 · 生成、编写与预审

以下示例从技能根目录调用，实际业务文件使用项目路径。

```bash
python scripts/design_plan.py design_plan.json --draft draft.json
```

保留原稿。按 case_design.md 将草稿补成 test_cases.json。补全 name、module、priority、test_type、precondition，保持 id 稳定并保留 point_id、coverage_rule、design_method。test_type 用现有类型，如模块功能测试、边界测试、异常测试、权限测试、接口测试、界面交互测试。多步使用换行字符串。无需输入时 test_data 用空对象。对每条预期确认观察位置、结果、数值单位及变化范围。

```bash
python scripts/prescreen.py test_cases.json --requirement-rules scoped_rules.json --design-plan design_plan.json --range-mode block --single-case-mode off --scene-rule-mode off
python scripts/score_testcases.py test_cases.json
```

- **必须修复**。缺失规则或计划点、回指不符、输入和计划不符、步骤预期错位、空泛结果、重复编号、实质重复、非法类型或等级、适用模型缺少证据。先按报告中的用例与点编号定位。修复后整组重跑。
- **人工判断**。标题冗长、案例过长、优先级比例、单一场景、UI 和非功能分布。对照风险决定是否补点，避免修改等级凑比例。四维评分逐项 ≥90 只表示机械检查达标。
- **条件检查**。按 modeling.md 执行状态和组合模型 lint 与 cover。组合须给预审追加 --comb-matrix comb_matrix.json。对照所有适用迁移、约束及未覆盖组合，不能只看退出码。已有契约执行 rule_contract.py cover 并处理缺口。已有矩阵追加 --matrix 矩阵.md --matrix-mode block --matrix-min-cover 1。
- **最终复核**。对照原始需求反查遗漏，特别检查计划本身是否漏分支或写反预期。对 P0 及涉及资金、权限、不可逆操作的规则，逐条举出错误实现并指出哪条断言能检出。明确列出需业务决策的问题。

### Step 5.5 — 强度闸门（P0 阻断）

预审保证「结构合理」，但不保证「测得出错」——实测存在「预审全过 + 覆盖率 100% + 0 孤儿」的用例集，其变异得分仅 21%（见 `references/mutation_review.md` 第一节）。本步对每条需求规则枚举「合理但错误」的实现（变异体），检查是否有用例的 `expected` 能区分它：

- 命令：`scripts/mutation_audit.py test_cases.json scoped_rules.json -o 强度报告.md`
- **建了 Step 1.5 契约时加 `--contract testpoint/rule_contract.json`**：有契约时按契约行的 `kind` 选算子、逐行生成变异体，不再从自由文本猜；`untestable` 行**不进分母**（它们本来就判不了，不该污染得分），`needs_info` 行单列待确认。**不加这个参数则输出逐字节不变**（存量库照旧）。
- 默认 `--mut-gate p0`：**P0 规则得分 <90% 或零强度即阻断**（退出码 1，不得进 Step 6），P1–P3 只告警。
- 其它模式：`warn`（只出报告，存量库摸底用）/ `block`（全量阻断）/ `off`（不判定）。
- **回填顺序**：零强度规则 → P0 弱覆盖 → 其余弱覆盖 → 零贡献用例；补的是「断言要素」（数值 / 边界两侧 / 否定结果 / 动作结果），**通常不需要新增用例**。
- 判为「不可测量规则」（抽不出变异体）→ 需复核工具能力与需求可测性，回推 `analysis_gate.md` 的 H1，不要硬写用例；P0 规则被判不可测量时按"未验证"处理，需在检查点②说明。
- 口径、算子库、`killer_pattern` 规范、阈值校准方法见 `references/mutation_review.md`。

**本步输出**：《用例强度评审报告》；阻断时须回填后重跑（≤2 轮，仍不达标则登记风险并说明）。

### Step 6 — 测试用例输出

1. 把审阅通过的用例结构化到 `test_cases.json`。
2. **导出 Excel（强制）**：`scripts/to_excel.py test_cases.json -o "test_output/{版本+需求名}/testcase/{版本} 功能测试用例.xlsx"`（**默认 15 列**，详见 `references/output_format.md`；「测试环境」「备注」「实际结果」「测试数据」已内置，范围性用例的场景展开写备注列）。JSON 可选字段：`top_module`（顶级功能模块）、`device`（设备型号，缺省「公共」）、`app_version`（APP版本类型）、`actual`（实际结果，执行后回填）。既有 10 列项目用 `--legacy` 兼容；完成 Step 6.5 缺陷反哺后要落"这条用例关联过哪些真实缺陷"时加 `--with-defect`（末列「关联缺陷」，按实际启用的扩展列计数，**不加则与旧版完全一致**）；状态型功能点需要把迁移路径一并交付时加 `--with-state`（末列「状态迁移」，如 `T1→T2→T5`，**不加则 15 列表头逐字节不变**）；需要**双向需求追溯**时加 `--with-rtm scoped_rules.json --design-plan design_plan.json`，在**第二个 sheet「需求追溯」**输出需求→用例 / 用例→需求 / 孤儿用例矩阵（见 `coverage_audit.md` 四·五）。建了 Step 1.5 契约、需要把"这条用例依据哪一行契约"一并交付时加 `--with-contract rule_contract.json`（末列「契约 ID」，**不加则 15 列表头逐字节不变**）。建了 Step 3.7 组合模型、需要把"这条用例落在哪个因子组合"一并交付时加 `--with-combo comb_matrix.json`（末列「组合标注」，如 `设备端=手环；网络=断网`；给了矩阵路径会顺带校验标注是否落在合法组合内，**不加则 15 列表头逐字节不变**）。
3. **可选 XMind**：`scripts/to_xmind.py test_cases.json -o report.xmind --project <项目名>`。
4. **质量评分**：`scripts/score_testcases.py test_cases.json`（**每项维度均需 ≥90**，任一不足即回退重生成）。
5. **可选：覆盖率评审**：`scripts/coverage_audit.py test_cases.json requirements.json -o 覆盖率报告.md`（见 `references/coverage_audit.md`）。做**模块级**下钻，防"全局 95% 掩盖某模块 40%"；接手**存量用例库**时把第一个参数换成历史 `.xlsx` 即可直接评审。存量库需要**双向追溯**时加 `--rtm-xlsx <用例Excel>`，把需求→用例 / 用例→需求 / 孤儿用例写入第二个 sheet。
6. **记忆写入**：`scripts/memory_io.py record --root <项目根> --category <ambiguity|endpoint|granularity|missed> --content <...>`。

**本步输出**：`.xlsx` 测试用例（主产物）+ 可选 `.xmind` + 评分报告 + 可选覆盖率评审报告。

### Step 6.5 — 缺陷反哺评审（可选 · **不阻断**）

> 触发时机：**版本收尾复盘** / **接手存量用例库** / 用户直接给了缺陷单（TAPD 导出）。
> 新产品首次生成、无缺陷数据时**整步跳过**（不报错、不提示、不影响交付）。

前面几道闸门证明「结构对、覆盖到、杀得死变异体」，但证明不了「真实故障发生时库会不会红」。
本步拿真实缺陷当外部地面真值，只回答一个问题：**这些缺陷发生的时候，我们的断言为什么没拦住？**

1. **取缺陷单**：TAPD 导出（`{data:[{Bug:{}}]}`）/ `.xlsx` / `.csv` 均可；工作区无缺陷记录时直接跳过本步。
2. **建一次模块归一映射**（约 30 条，可复用）：`--module-map module_map.json`，形如 `{"*/登录":"设备端-登录","*/报错":""}`。
   映射为 `""` = 用例库里没有这个模块（**真实零覆盖，不要硬塞**）。
3. **跑审计**：`scripts/defect_audit.py bugs.json cases.xlsx --module-map module_map.json --layer 3 -o 缺陷反哺报告.md --emit-backfill regression_backfill.json`
4. **读三样东西，别读拦截率**：
   - **逃逸缺陷清单**（`escaped`）——可靠，是事实；
   - **零覆盖模块**（库内 0 条用例却有事故）——最硬的缺口，要新建用例；
   - **缺口分类**（NUM/TXT/ACT/UNIQ/NEG/BND/PHEN）——决定补什么断言。
5. **回填顺序**：零覆盖模块 → 补数值/逐字文案/结果态断言（**通常不新增用例**）→ 补否定与边界 → `PHEN` 退回需求侧。
6. **落回流程**：回填项作为 Step 3 的「必答测试点」输入，重跑 Step 5 / 5.5 验证；`regression_backfill.json` 可直接喂 Step 5 生成回归用例。

**硬口径（违反即结论失真）**：
- `prevented`（已拦）**不得上报**——默认 `--prevented-mode off`，`suspected` 只是候选、默认不进报告；
- `DER` 在缺陷单缺「发现阶段」字段时**写"不可算"**，不许用「本项目零线上缺陷」倒推 100%；
- 汇报给**逃逸率区间**（下界＝确认逃逸，上界＝疑似也算漏），不给单点估计。
- 本步**不产生阻断**：`--gate` 默认 `off`，退出码恒 0，不改变前面几道闸门的任何判定。

**本步输出**：《缺陷反哺报告》+ `defect_map.json` + `regression_backfill.json`（可选）。口径与踩坑见 `references/defect_loop.md`。

## 四核心质量标准（质量目标）

- **覆盖完整性** — 覆盖所有需求点（显性 + 隐性）、业务规则、异常场景。
- **准确性** — 步骤与预期结果符合业务逻辑，无矛盾。
- **可执行性** — 步骤清晰无歧义，前置条件完整，测试数据有效。
- **优先级合理** — 按 P0 可行性/概念性测试 → P1 主流程必测 → P2 显示完整性 → P3 美观与兼容 定级；主流程与必测项不被显示/美观类用例挤占，无冗余。
定义与反面案例见 `references/quality_standards.md`。
