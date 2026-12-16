# agent.md · testcase-generator 项目交接档案

> 供 AI 接手本项目时快速读懂：项目是什么、为什么、怎么做、关键坑在哪。
> 事实来源优先级：`SKILL.md`（唯一控制面、最新）> `references/` > `README.md`（旧版，已滞后，见第 9 节）。
> 生成日期：2026-12-16。

---

## 1. 项目概述

`testcase-generator` 是一个 WorkBuddy 技能（Skill），把 PRD / XMind 需求文件 / UI 设计图**结构化转化为可直接执行的测试用例**，主产物为 15 列 Excel。定位是"测试设计"而非"需求翻译"——不是把 PRD 复述一遍加一句"验证是否正确"，而是构造有效验证。触发词：设计用例 / 写测试用例 / 测试点分析 / 根据 PRD 写用例 / 根据 XMind 出用例。元数据 `agent_created: true`。

## 2. 项目目的

解决人工写用例的四个深层失效，每层都有对应闸门：

1. **需求理解不全 / 格式乱** → 多源输入规范化 + 固定模板 + 命名红线。
2. **测试方法用得散** → 6 种黑盒方法编码为可执行规则，按场景有序叠加。
3. **"有人测"≠"测得出错"** → 强度闸门（需求层变异）+ 规则契约（不可测规则禁止挂用例）。
4. **只在自证、缺外部证据** → 覆盖率评审（模块级下钻）+ 缺陷反哺（用真实 TAPD 缺陷当地面真值）。

核心信条：**覆盖必须可证伪，有效性必须有外部证据，需求可测性先于用例设计。**

## 3. 范围与交付物

- **主产物**：15 列 Excel（管理 4 + 用例 8 + 执行与追溯 3）；`--legacy` 回退旧 10 列。
- **辅产物**：测试点 Markdown、`test_cases.json`、`rule_contract.json`（规则契约）、等价类边界值矩阵、状态模型、组合模型、质量评分报告、覆盖率报告、强度报告、缺陷反哺报告，可选 `.xmind`。
- **输入目录**：`test_input/{版本+需求名}/prd/`；**输出目录**：`test_output/{版本+需求名}/testpoint/` 与 `.../testcase/`。
- **不做**：不是需求管理工具，不替代人工评审；真实缺陷"拦没拦住"只给候选不给结论（见第 8 节）。

## 4. 技术细节

- **语言/依赖**：Python ≥3.8（推荐 3.13）；`openpyxl`（Excel 导出）、`Pillow`（读图）按需安装。
- **主流程**（Step 1–6 顺序执行，不可跳步）：
  Step 1 需求深度分析 → 🚧STOP & ASK 硬闸门 → Step 2 功能点分解 → Step 3 测试点分析 → Step 4 模板确认 → Step 5 用例设计（含预审）→ Step 5.5 强度闸门 → Step 6 输出。
- **强制中间产物（支线）**：Step 1.5 规则契约 · Step 3.5 等价类/边界值矩阵 · Step 3.6 状态模型（仅状态型）· Step 3.7 组合交互模型（仅多因子）。
- **可选支线**：Step 6.5 缺陷反哺（版本收尾/接手存量库）· Step 7 存量库规范化（替代 Step 1–5）。
- **两阶段铁律**：阶段 1 分析出《测试分析报告》→ 用户确认 → 阶段 2 才能生成用例/导出 Excel。用户已明示"按此范围直接生成"可跳过等待，但报告仍须产出。
- **6 种黑盒方法**：等价类 → 边界值 → 场景法 → 状态迁移 → 判定表 → 正交（有序叠加，记录在 `design_method`）。
- **七道闸门 + 一道复盘**：分析闸门(H1–H5) → 规则契约 → 等价类矩阵 → 状态模型 → 预审 14 项 → 强度(P0 <90% 阻断) → 评分(4 维各 ≥90) + 事后缺陷反哺。
- **优先级**：P0–P3 四级（无 P4）。P0 可行性/概念性(一票否决) · P1 主流程必测 · P2 显示完整性 · P3 美观与兼容。默认占比 P0∈[10%,25%]、P2∈[25%,40%]，检查点①可按项目调整（安全攸关上调 P0）。
- **退出码契约（全脚本统一）**：`0` 通过 / `1` 不达标(才改用例) / `2` 参数路径错 / `3` 脚本崩溃(改用例没用) / `4` 缺依赖。**输出里既无"预审全部通过"也无"预审不通过" → 按 `3` 处理，去 stderr 找 Traceback。**
- **测试类型值域**：功能族 / 非功能族 / UI 族三族并列，不得自造（稳定性测试等项目合法类型经TT_ALIAS归一，未知类型仍由9c阻断）。
- **端口语义**：`T5102` = 竖屏、`T5107` = 横屏；组合模型里"公共"是适用范围（`covers` 声明后 fan-out 展开），不是通配。

## 5. 关键文件与路径（使用端绝对路径）

项目根：`C:/Users/Administrator/.workbuddy/skills/testcase-generator/`

- `SKILL.md` — **唯一控制面**：完整工作流 + 资源索引 + 30 条排障速查。改流程先改这里。
- `references/`（27 项）— 方法论与规范。权威单点：`case_design.md`（用例编写）、`priority_p0_p3.md`（优先级）、`quality_standards.md`（评分 rubric）、`assertion_lexicon` 见 scripts、`rule_contract.md`、`equivalence_matrix.md`、`state_model.md`、`comb_model.md`、`mutation_review.md`、`defect_loop.md`、`analysis_gate.md`。原则：**每条规则只在一处定义，交叉处用"见 xxx"引用，不复制。**
- `scripts/`（25 个）— 可执行闸门。高频：`prescreen.py`(预审14项) · `score_testcases.py` · `to_excel.py` · `rule_contract.py` · `matrix_lint.py` · `state_model.py` · `comb_model.py` · `mutation_audit.py` · `coverage_audit.py` · `defect_audit.py` · `doc_stats.py`(计数一致性闸门) · `xlsx_util.py`。
- `tests/`（25 个）— 回归入口 `python tests/run_all.py`。**改任何脚本前先跑，全绿再动手**；路径无关（`TC_SKILL` 或上级目录解析）。
- `data_rules.json` — 可执行数据校验规则库模板（六种 type），复制到项目按真实字段填。

**其它两端**：本地克隆 `E:/WorkBuddy/2026-08-08-15-10-04/Skills/testcase-generator/`（git 干净）；Claw 副本 `E:/WorkBuddy/Claw/Skills/testcase-generator/`（不受 sync_all 管理）。

**环境注意**：openpyxl / python-docx 脚本统一用 `C:/Users/Administrator/.workbuddy/binaries/python/envs/default/Scripts/python.exe`；本机内置 python 缺这两个库。

## 6. 数据与接口

- 需求三件套：`requirements.json` / `requirement_rules.json` / `requirements.md`（`extract_requirements.py` 从 PRD/MD 抽出）。
- 用例主数据：`test_cases.json`。字段：`name`(标题，规范字段) / `module` / `priority` / `test_type` / `precondition` / `steps` / `expected` / `test_data` / `coverage_rule` / `design_method` / 可选 `state_path`·`contract_id`·`facets`。`title` 仅为兼容别名。
- 断言词表：`scripts/assertion_lexicon.py` 是 8 类（ACT/NEG/BND/NUM/TXT/UNIQ/PRI/INV）唯一定义源，不造第九类。
- 缺陷输入：TAPD 导出 `{data:[{Bug:{}}]}` / `.xlsx` / `.csv`。
- 读 Excel 统一走 `scripts/xlsx_util.py`，**不用 `read_only`**（云端存的表 dimension 常写 `A1:A1`，read_only 会静默读到 0 行）。
- 项目记忆：`memory_io.py`（init / record / load），记录历史歧义 / 端类型 / 步骤粒度 / 历史漏测，跨会话复用。

## 7. 约束与规范

- **命名红线**：标题 ≤30 字、无序号前缀、无【】、无句末标点、无冗余前缀、术语统一、无模糊量词；编号 `TC-{模块}-{序号}` 全局唯一且不进标题。
- **四字段**：标题 / 前置 / 步骤 / 预期；步骤动词白名单开头（点击/输入/勾选/查验…），按钮与界面名写具体；预期一律"应…"+具体值/清单/逐字文案，**禁**"合理/美观/流畅/友好/正常显示"。
- **量化下限**：每条需求 ≥6 条用例；每个数值/枚举字段 ≥3 个边界点；每功能点 1 正向 : ≥3 异常·边界 : ≥1 权限；非功能五特性各 ≥1 条。
- **禁止合并**：≥2 并列子场景且预期不同 → 拆；状态组合/双端对比/多入口 → 拆；范围词(逐一/依次/分别/遍历)+≥3 对象+预期仅 1 断言 → 拆或备注列展开。
- **测试环境 / 前置条件双列分离**；`test_data` 必须非空（否则评分封顶 80）。
- **改生成脚本后必须重跑生成**，禁止只手改 `test_cases.json` 或 Excel（下次重生成会回滚）。
- **前后对比 / 批量改动**：先 dry-run，核对后再 `--apply`，脚本自带快照 `_before_*`。
- **三端同步约定**（长期强制）：对技能做任何改动后收尾须跑 `sync_all.py --status-only` / `--apply` / `--apply --push`，确认「三端已对齐 ✓」。脚本位于 `E:/WorkBuddy/2026-08-08-15-10-04/Skills/tools/sync_all.py`，`SKILLS = [testcase-generator, test-case-sorter]`。

## 8. 关键决策与踩坑（SKILL.md 30 条速查的提炼，详见原文）

- **规则契约为什么强制**：一条不可测规则 + 10 条结构合格用例 = 预审全绿 + 评分 100；实测 35 条规则有 7 条(20%)抽不出任何变异体（范围声明 / 架构分工 / 算法中间式 / 符号占位）。不可测的进《本次不测清单》，覆盖率单列"不可算"。
- **矩阵是密度闸门唯一燃料**：没有等价类矩阵，把 4 条需求硬凑到 6 条只能复制同一件事 → 形式拆分会被冗余率红线挡回。先建矩阵再调阈值，反过来必失败。`[假设]` 行不计入边界点数。
- **状态/组合模型的不可见性**：同样 6 条用例，"无回滚路径"0-switch 只有 71% vs 补齐 100%，预审与评分逐字相同；16 条用例单组合 3/21 vs pairwise 21/21，预审同样同分。分子只认显式 `state_path` / `facets`，不写即"未归因/通配"，不计入覆盖。
- **强度闸门**：`killer_pattern` 写宽会假杀死（DEL 类最易被功能名带过）；变异得分虚高先查 pattern 是否只锚功能名。兼容/性能/安全/易用默认豁免零贡献判定。
- **缺陷反哺只认"漏"不认"拦"**：自动判"拦"人工一致率 0/5，故 `prevented` 默认 off、不报单点拦截率、只报逃逸率区间；DDF 分子按用例去重、逃逸率分母按缺陷去重；范围性用例排除在 DDF 排名外。
- **title/name 分裂已在代码层修复**：`prescreen`/`coverage_audit`/`to_excel` 统一 name 优先、title 兜底，写一个即可（旧"两个都写"方案已废弃）。
- **覆盖审计假覆盖**：显式 `coverage_rule` 会被直接采信不二次校验，标注过宽会虚高；仅模块名相同只算"疑似覆盖"。
- **本地预览器占用 xlsx** → `PermissionError`；先写临时名再覆盖，不中断整条生成链。

## 9. 结果与状态（截至 2026-12-16）

- 使用端 `SKILL.md` 为最新版（15 列 / Step 3.7 组合模型 / 预审 12c opt-in / `--with-contract`·`--with-combo`），功能已明显领先于 README。
- **文档漂移**：`README.md` / `README.en.md` 仍是旧版描述（10 列 / 5 维度 / 6 步），与 SKILL.md 不一致——以 SKILL.md 为准，README 待更新。
- **git 状态**：使用端有未提交改动（`SKILL.md`、`references/` 多篇、`scripts/` 多篇 M，及 `analysis_gate.md`/`comb_model.md`/`coverage_audit.md`/`defect_loop.md`/`equivalence_matrix.md`/`excellent_case_patterns.md`/`legacy_normalize.md`/`data_rules.json` 等新增未跟踪）；本地克隆端 git 干净。
- **远端不一致（需老大确认）**：使用端 `.git` 的 origin = `songgeluobo123/Skills.git`；本地克隆端 origin = `songgeluobo123/Skill_testcase.git`；`sync_all.py` 文档把 GitHub 事实源写为 `Skill_testcase`。三者口径不完全一致，push 前先确认哪个是权威远端。
- 回归入口 `python tests/run_all.py` 负责守护脚本契约；`doc_stats.py --check` 守护"改了脚本/闸门忘了改文档计数"的漂移。

## 10. 后续待办 / 可复用点

- [ ] 把 README.md / README.en.md 刷新到与 SKILL.md 同口径（15 列 / 6 维度 / 支线齐全）。
- [ ] 确认权威 GitHub 远端（`Skills` vs `Skill_testcase`）后，再决定使用端未提交改动的 commit / push 与三端同步。
- [ ] 每次改 `references/` 或 `scripts/` 后：先 `tests/run_all.py` 全绿 → `doc_stats.py --check` → 收尾 `sync_all.py` 三端对齐。
- **接手第一步**：读 `SKILL.md` 全文（控制面），再看本次任务涉及的单个 `references/<主题>.md`，不要通读全部 27 篇。
- **复用范式**：`doc_stats.py --apply` 自动回写文档计数；`xlsx_util.py` 统一读表；`assertion_lexicon.py` 统一断言判据——新增能力时优先复用，不另造平行实现。


## 存量库证据与正式放行（2026-12-16）
存量无 design_method 不等于没有测试设计，也不允许补写未经验证的方法。逐条记录用例 ID、缺失证据、适用范围、原因及复核状态；只有真实前置、动作、观察链可以标场景法。方法缺失登记不自动豁免 block，不降低默认检查。
组合模型已有 Step 3.7 与 --comb-matrix opt-in；未建模型须登记适用性和缺口，不得宣称组合覆盖通过。无多因子交互的条目可注明不适用；有交互而未建仍是证据缺口。边界方法仍须边界输入和判据，不能仅凭标题“边界”放行。
测试类型别名仅归一到既有合法族，不回写主库，未知类型仍拒绝。coverage_audit 精确匹配需求文件声明的 ID，包含 ZL-；模块锚点只能证明模块存在，不能当作规则覆盖。
mutation_audit 的 p0 模式优先使用需求 priority，缺失时取可用契约行最高优先级；仍缺则 exit 1，明确全非 P0 时报告不适用。block 模式检查全局失败条件。单行与多行契约均逐行生成，包含 trigger/observe/threshold，算子过滤一致。不可生成变异体是工具证据不足，不自动等同产品需求不可测；需要逐条复核。
正式放行不能仅凭一个全局百分比：P0 每条至少90%且无未豁免不可测量，所有必选闸门通过，真实剩余缺口经负责人审查，历史结果修订后重测。变异分数仅是文字断言代理，不是执行通过率。
