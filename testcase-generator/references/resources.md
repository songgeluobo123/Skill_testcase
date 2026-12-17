# 资源索引与维护

新编路径先读 test_methods.md、testpoint_checklist.md、modeling.md、case_design.md 和 delivery.md。scripts/design_plan.py 可展开闭区间和生成单步草稿。历史资料中的条数目标仅供旧模式参考。


存量体检使用 scripts/normalize_legacy.py。scripts/legacy_review.py 汇总模块、规则核对、编写复核和修改明细。scripts/step_lines.py 为预审、体检和 Excel 导出提供统一的步骤编号识别。

### references/
- `analysis_gate.md` — **流程闸门与硬约束**：阶段 1《测试分析报告》→ 🚧 STOP & ASK → 阶段 2 生成的两阶段流程、报告九节模板（含**本次可达上限**的目标校准、**规则可测率**与**组合覆盖**）、五条硬约束 H1–H5（禁止假设 / 咨询必做 / 术语一致 / 来源可追溯 / 多源融合显式标注）、业务规则咨询三知识源、变更分析、生成后五项自评。
- `rule_contract.md` — **规则契约（Step 1.5 强制中间产物）**：为什么七道闸门全在用例侧（一条不可测规则 + 10 条用例 = 预审全绿 + 评分 100）、四槽位与七类不可验证症状、`split` 拆行规则（表格一条记录一行）、三态判定 U1–U5、`lint` R1–R7、`cover` 三分母（不可测只报数不折算）、与矩阵/状态模型的三维正交分工、人审四问、已知局限。
- `function_points.md` — 功能点定义（功能点≠需求点）、6 类、分解原则。
- `test_methods.md` — 6 种黑盒测试设计方法及有序叠加。
- `testpoint_checklist.md` — 测试点 **6 维度**（含表现层 UI / 非功能五特性）+ **四类场景强制配额**（1 正向 : ≥3 异常·边界 + ≥1 权限）+ 权限校验覆盖清单 + 列表/表单/导入导出/文件上传覆盖清单。
- `equivalence_matrix.md` — **等价类/边界值矩阵（Step 3.5 强制中间产物）**：为什么必须一行一项（字段级写法会退化成假覆盖）、9 列定义、lint 规则 L1–L10（**必须分 `--stage design` / `--stage full` 两段跑**）、`[假设]` 行为什么不计入有效覆盖、流程位置「design 段未过 lint 不得进 Step 5」、真实样例回放与 6 类常见写法错误。
- `state_model.md` — **状态模型（Step 3.6 强制中间产物 · 仅状态型功能点）**：触发判据（命中才建，非状态型 0 成本）、建模六步（状态/事件/合法迁移/守卫与动作/非法格/R-ID）、四级覆盖口径与分母定义（分子只认显式 `state_path`，不做文本推断）、`state_model.py` 的 lint M1–M9 与 cover 用法、**检查点⓪ 人审五问**、5 类真实写法错误、与矩阵/变异的分工（「矩阵管格子，模型管边，变异管红不红」）。
- `comb_model.md` — **组合交互模型（组合/正交维度的中间产物）**：因子 × 水平 + 约束 + 强度 → 约束下贪心 pairwise；四态口径（covered / missing / wildcard / illegal）与唯一覆盖率公式；**适用范围别名 `covers`（「公共」= T5102 + T5107 都测，fan-out 展开；未声明才按通配剔除）**；lint R1–R6；三条红线（pairwise 只保 2-way / 生成行 ≠ 用例 / 覆盖率不替代其它方法）。**已接入主流程 Step 3.7 与预审12c opt-in**；存量未建须登记，不等于组合覆盖通过。
- `ui_case_design.md` — **UI / 视觉 / 文案用例生成规则（六类）**：界面交互 / UI 元素清单 / 文字查验 / 数据展示 / 用户体验 / 模块交互的生成公式、可判定视觉词表、控件状态枚举矩阵、响应式与边界叠加、生成时自检表、配比基线（页面型功能点无 UI 族用例即覆盖缺失）。
- `nonfunctional_test_design.md` — **非功能五特性生成规则**：性能 / 兼容性 / 可靠性 / 安全性 / 易用性各自的生成公式、检查清单、典型用例与写法红线（阈值须给数值或待基线；安全须写拒绝形态；易用须落在步数/可见位置上）+ 生成时自检 5 问。
- `legacy_normalize.md` — **存量库规范化（Step 7）**：七类典型问题（结构语义错位 / 标题空泛 / 步骤不可执行 / 数据占位 / 优先级失衡 / 语义重复 / 范围性）、三步工作流（体检 → 分项修复 → 回归）、**不可颠倒的修复顺序**、四条红线。
- `case_design.md` — **用例编写规范唯一权威来源**：10 条设计原则 + 四字段编写规范（标题/前置条件/步骤/预期，已合并原 case_fields.md）+ 测试类型转化要点 + 优先级 P0–P3 四级（完整口径见 priority_p0_p3.md）+ 粒度学习要点。
- `naming_rules.md` — 测试用例命名规则：目的与原则 + 7 条强制红线（长度 ≤30 字 / 无预期判定词 / 无序号前缀 / 无【】包裹 / 无冗余前缀 / 术语统一 / 无模糊量词）+ **用例编号规范**（`TC-{模块缩写}-{序号}`、必须显式写 `id`、全局唯一、编号不进标题）。命名评审必查。
- `output_format.md` — Excel **15 列**模板规范与字段定义（管理 4 列 + 用例 8 列 + 执行与追溯 3 列；`--legacy` 回 10 列）。
- `xmind_output.md` — XMind 输出格式规范（可选产物；主产物始终是 Excel）。
- `quality_standards.md` — 四核心质量标准 + 0–100 评分 rubric（定义 + 反面案例 + 评审清单 + 量化评分）。
- `quality_prescreen.md` — 质量预审 **14 项**清单与阈值（前 10 项结构闸门 + 第 11~14 项密度/方法/需求级配额/范围性闸门；另含 9 个内嵌子项，含 opt-in 的 12c）、三个检查点。
- `coverage_audit.md` — **用例覆盖率评审（逆向评审）**：两个使用时机（生成后自审 / 存量用例库评审）、三项能力（多格式解析 / 模块级覆盖率 / 三类缺口 G1·G2·G3）、匹配口径（显式标注优先、模块名只作候选）、六节报告结构、**双向追溯（RTM）与 Excel 第二 sheet**（需求→用例 / 用例→需求 / 部分覆盖 / 孤儿用例）、报告如何用（不要平摊工作量）。
- `mutation_review.md` — **用例强度评审（需求层变异）**：为什么"覆盖 ≠ 测得出错"（预审第 7 项与覆盖率的判据上限）、六类口径（变异体 / 有效 / 杀死 / 得分 / 零强度规则 / 零贡献用例）、9 类算子库与配额取舍、**`killer_pattern` 规范（防假杀死，本能力唯一正确性要害）**、报告结构与回填优先级、阻断范围与阈值校准、已知局限。
- `defect_loop.md` — **缺陷反哺评审（真实缺陷层）**：能力边界（**「漏」可自动判、「拦」不行**，实测 `escaped` 5/5、`suspected` 0/5）、四态口径与强判别要素、指标（逃逸率区间 / DDF / DER 可算性 / 回归缺陷率）、7 类缺口与回填顺序（补断言优先于补用例）、数据前置（发现阶段字段 / 执行结果 / `coverage_rule` 锚点三缺）、10 类踩坑、七道闸门与回环。
- `workflow.md` — 质量保障机制总览：分析 / 矩阵 / 状态 / 预审 / 强度 / 评分 / 记忆**七道闸门 + 一道事后复盘**如何衔接 + 可选技术加速器（流程细节见本 SKILL.md）。
- `data_rules.json` — **可执行的数据校验规则库模板**（六种 type：phone/amount/range/length/regex/enum）。复制到项目按真实字段填写，`score_testcases.py --rules ./data_rules.json` 即生效；默认与内置三条**合并**（`--rules-mode replace` 才整体替换）。
- `data_rules.md` — 数据-规则映射库（测试数据校验规则）；优先级模型见 `case_design.md` / `priority_p0_p3.md`，评分 rubric 见 `quality_standards.md`。
- `priority_p0_p3.md` — **P0–P3 分级策略**（优先级分级的唯一权威来源）：P0 可行性/概念性测试（横屏主流程 + 竖屏移植等价 + 各端联调）→ P1 主流程必测（横屏 UI 流程图拆解 / 等价类含异常 / 横屏布局适配 / AI 数据准确性 / 设备监控灵敏度 / 数据安全）→ P2 显示完整性 → P3 美观与兼容（旋转布局 / 响应式 / Android·iOS 兼容 / 认证性能）；含五维评分 D1–D5 + 硬规则 R1–R7 + 各级范围/执行/评审/示例 + 质量属性与分端映射 + 分级 SOP。全技能统一采用 P0–P3 四级（无 P4）。
- `multimodal.md` — 多模态读图：UI 图 / 流程图 / 规则表 → 用例的识别映射。
- `excellent_case_patterns.md` — **优秀用例的实证模式**（经验证据层）：从真实优秀用例库（1278 条）反推的 10 个可复制做法 + 生成后自检清单 + 反面清单速查。支撑预审第 7/8 项与 case_design 第六节。
- `memory_mechanism.md` — 记忆机制：记录内容与读取时机、文件格式。

### scripts/
- `read_xmind.py` — Step 1 读取 `.xmind` 需求树（-f tree / -o json），替代 xmind-reader。
- `extract_requirements.py` — Step 1 从 PRD/MD 抽取需求规则清单（默认表格合并到需求陈述级，`--no-merge-tables` 可对照）。
- `read_ui_image.py` — Step 1 多模态读图骨架生成器（校验图片、输出元素抽取 JSON）。
- `input_readiness.py` — 输入就绪度体检：生成前给输入打分（PRD 字段密度 / 原型可读性 / 空占位 / 词典与缺陷库有无），`--strict` 低于阈值退出码 1。
- `map_coverage.py` — 用例 → 需求规则 ID 映射器，输出覆盖率与未覆盖规则。
- `prescreen.py` — Step 5 质量预审闸门（**14 项**：覆盖率 / P0 / P2 占比 / 方法关联 / 无编造 / 无重复 / 预期可判定 / 标题规范·编号唯一 / 场景构成配额 / 孤儿用例 / **需求密度** / **方法一致性** / **需求级场景配额** / **范围性用例**；阈值全部可配，支持 6 方法。退出码 `0/1/2/3` = 通过/不达标/参数错/脚本崩溃）。
- `coverage_audit.py` — Step 6 覆盖率评审（模块级下钻）：用例 `.json`/`.xlsx` × `requirements.json` → Markdown/JSON 报告，识别 G1 缺失 / G2 场景失衡 / G3 名义覆盖。
- `matrix_lint.py` — Step 3.5 矩阵 lint 闸门：字段级边界点计数（L2）/ 未消费等价类（L3）/ 需求非编造（L4）/ `[假设]` 占比（L5）/ 用例回指真实性（L9）/ **列数错位（L1b）** 等 11 项；`--format json` 供流水线消费。
- `state_model.py` — Step 3.6 状态模型闸门（**仅状态型功能点**）：`lint` 查模型自身（M1–M9：空模型 / 引用未声明状态 / 初始状态不是恰好一个 / **不可达状态** / 死胡同 / **迁移缺 action** / 非法边与合法边撞车 / 未绑 R-ID / 重复边），`cover` 出四级覆盖算术（状态 / **0-switch** / 1-switch / 非法尝试 / round-trip）并列出未被消费的边，`render` 渲染人审用 Markdown。**默认 `--gate off` 只出数**；分子只认显式 `state_path`，未归因不计入覆盖。
- `rule_contract.py` — Step 1.5 规则契约闸门：`split` 自由文本规则 → 一行一条可判定断言（四槽位 + 三态，**只拆行抽槽位、不编内容**）、`lint` R1–R7（四槽位齐全 / kind 在 8 类内 / untestable 必须有理由 / 来源锚点 / 一行一断言 / **表格只给 1 行即阻断** / 不可测滥用）、`cover` 三分母（可测算覆盖率、需补充单列、**不可测只报数不折算**）、`render` 人审表。`--prefix` 定契约 ID 前缀。默认 `--gate warn`，检查点⓪ 用 `block`。
- `comb_model.py` — 组合交互模型闸门（组合/正交维度）：`gen` 约束下贪心 pairwise（`--strength 2|3`、`--seed` 可复现、`must_include` 强制行）、`cover` 四态（covered / missing / wildcard / illegal）+ 唯一覆盖率口径 `covered / (universe − illegal − wildcard_declared)` + 缺口清单、`lint` R1–R6（水平锚点 / 通配须声明 `covers` / 约束可判定 / 因子 2–7 / 孤儿行 / 强制行）、`render` 人审 Markdown。**反向验收硬指标**：同一批 16 条用例，单组合 3/21、OFAT 13/21、pairwise 21/21（`tests/test_comb_model.py` 锁定）。**已接主流程**：Step 3.7 强制中间产物 + 预审第 12c 项（`--comb-matrix` **opt-in**，不传则不执行）+ `to_excel --with-combo`。
- `mutation_audit.py` — Step 5.5 强度闸门（默认 `--mut-gate p0`，P0 规则 <90% 阻断）：用例 × `requirements.json` → 变异得分 + 零强度规则 + 零贡献用例；自动抽 TEXT/PRI/BND/NUM/NEG/DEL/ENUM **七类**变异体，`--semantic` 可挂 ORD/STM/IDEM，`--explain` 逐条排查 `killer_pattern`；支持 `.xlsx` 直读；变异体过少的规则判「证据不足」不误伤；P0 不可测量按未验证阻断（`unmeasurable_accepted` 可登记豁免）。
- `to_excel.py` — Step 6 用例 JSON → `.xlsx`（默认 15 列），`--emit-template` 生成模板；`--with-environment` / `--with-remark` / `--with-defect` / `--with-state` / `--with-contract` / `--with-combo` 按模式叠加，环境与备注仅在旧版额外插入（**追加列一律排在最后**，不加则表头逐字节不变）。
- `assertion_lexicon.py` — **8 类断言词表的唯一定义源**（TEXT/TXT、UNIQ 两义这类跨脚本分叉的收口）：`ACT` 动作结果 / `NEG` 否定 / `BND` 边界 / `NUM` 数值 / `TXT` 逐字文案 / `UNIQ` 唯一性 / `PRI` 序关系 / `INV` 影响面不变量（两槽位：对象范围 + 保持内容）。**不改变既有判据**（词表逐字照抄 defect_audit v1.8.0），其余脚本 P3 起改为 import 本模块。
- `assertion_spectrum.py` — **断言谱（只读诊断）**：逐需求/逐模块 × 8 类断言给出缺口表，回答「这条需求的预期**该断言哪几个维度**」——预审 14 项只问"写了没有、杀不杀得死"，从没问这个。退出码恒 0、不新增 Excel 列；`INV` 的分母是多对象场景用例数（不是模块总条数）。实测 T5102 2411 条：多对象场景 24 条仅 1 条断言"其他对象没动"（缺 95.8%），而预审 14 项对这 24 条**全部放行**。
- `defect_audit.py` — Step 6.5 缺陷反哺评审（**默认不阻断**）：缺陷单（× 用例库）→ 数据体检 + 四态判定（`escaped` 可靠 / `suspected` 仅候选）+ 逃逸率区间 + DDF + 零覆盖模块 + 7 类缺口回填草案；`--layer 1|2|3`、`--module-map`、`--gate off|warn`（默认 off）、`--prevented-mode`（默认 off）。
- `selftest_defect.py` — `defect_audit.py` 离线自测（17 项断言，自包含 fixture，不联网不依赖 openpyxl）。
- `selftest_mutation.py` — `mutation_audit.py` 离线自测（21+ 断言：变异体生成 / `killer_pattern` 防假杀死 / 零强度判定）。
- `selftest_rtm.py` — 双向追溯（RTM）与预审第 10 项孤儿判定的离线自测。
- `doc_stats.py` — **文档计数一致性闸门**：从代码/目录派生真值（references 数 / scripts 数 / 预审项数 / 矩阵规则数），`--check` 校验、`--apply` 自动回写。改脚本或改闸门前先跑，免得「加了文件忘了改 README 的『17 个』」这类漂移长期没人发现。
- `to_xmind.py` — Step 6 用例 JSON → `.xmind`（可选输出）。
- `score_testcases.py` — Step 6 结构化评分器（4 维逐项判定，任一维度 <90 触发回退）。
- `memory_io.py` — 项目记忆读写器（init / record / load）。
- `xlsx_util.py` — **xlsx 打开工具**（`coverage_audit` / `defect_audit` / `input_readiness` 共用）。一律走普通模式，**不用 `read_only`**：云端表格工具存过的文件 dimension 元数据常写成 `A1:A1`，`read_only` 会据此**静默读到 0 行**（实测某 2411 行的正式用例库被读成空表，下游得出「输入就绪度 0 分」这类完全错误的结论）。

### tests/
回归入口：`python tests/run_all.py`（改任何脚本前先跑，全绿再动手；`--list` 列文件，参数按名字过滤）。

覆盖：预审结构闸门 / 密度与深度闸门 / 第 14 项范围性用例 / 矩阵 lint / **状态模型（lint·cover·render + A/B/C 反向验收）** / **规则契约（split·lint·cover·render + U1–U5 三态 + 三分母）** / 覆盖审计 / 输入就绪度 / 字段契约与退出码 / 方法词表与数据规则库。脚本走 `TC_SKILL` 环境变量或 `tests/` 上级目录解析技能路径，**不依赖本机绝对路径**。
