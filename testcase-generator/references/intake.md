# 需求分析与契约

> 全程分两阶段（见 `references/analysis_gate.md`）：**阶段 1 分析**（Step 1 → 出《测试分析报告》）→ 🚧 **STOP & ASK 硬闸门**（用户确认）→ **阶段 2 生成**（Step 2–6）。未经确认不得生成用例或导出 Excel。

> 文件夹约定：`test_input/{版本+需求名}/prd/`（输入）、`test_output/{版本+需求名}/testpoint/`（测试点）、`test_output/{版本+需求名}/testcase/`（用例 xlsx）。

### Step 1 — 需求深度分析

1. **检查输入**：`test_input/{版本+需求名}/prd/` 下若有 `.xmind` → 运行 `scripts/read_xmind.py "<路径>/需求.xmind" -f tree` 逐文件读取需求树；若有 PRD/MD → 运行 `scripts/extract_requirements.py <PRD> -o ./out` 抽取 `requirements.json` / `requirement_rules.json` / `requirements.md`；若有多模态图片/原型 → 运行 `scripts/read_ui_image.py <img>` 并视觉读图（按 `references/multimodal.md`）。
   - 无任何需求资料 → **停止并向用户提问**："请提供需求文档（XMind 文件 / PRD）或原型说明，以便进行用例设计"。
2. **识别**：业务核心流程、关键功能模块及潜在依赖。
3. **提取**：业务规则、输入/输出；识别隐含需求与边界条件（按 `references/data_rules.md` 的数据-规则映射库做合法性初判）。
4. **记忆读取**：运行 `scripts/memory_io.py load --root <项目根>` 读历史歧义判断 / 端类型 / 步骤粒度 / 历史漏测，核对当前版本后复用。
5. **业务规则咨询**：按 `references/analysis_gate.md` 第四节，依次查「项目记忆 → 既有用例库/知识库 → 需求资料」，固定问两句（该域注意事项 / 关键业务规则）+ 针对缺口逐条动态提问。查不到就**明说"无既有知识可用"**，不得用通用经验填充。
6. 先完成下方 Step 1.5，再**产出《测试分析报告》**：按 `references/analysis_gate.md` 第二节模板输出九节（输入确认 / 关键要点带来源 / 信息缺口 / 建议范围与优先级 / 方法预选 / **本次可达上限** / 规则可测率 / 组合覆盖计划 / 待办 A-B）。第 6 节「可达上限」用 `scripts/input_readiness.py --prd <目录>` 拿输入完备度后按「完备度 → 理论可达 → 计划产出」三段式声明——把"条数够不够"的分歧前置到本次确认，而不是交付后再争。

> 🚧 **STOP & ASK 硬闸门（强制）**：报告交付后**必须停下等用户明确确认**。确认前 ❌ 不得进入 Step 2 起的生成阶段、❌ 不得产出 `test_cases.json`、❌ 不得导出 Excel。用户已在指令中明确授权"按此范围直接生成"时可跳过等待，但报告仍须产出并随交付附上。
>
> **五条硬约束（违反即返工，详见 `analysis_gate.md` 第三节）**：H1 禁止假设（缺口只进待澄清，最多标 `[假设]` 待确认）· H2 业务规则咨询必须执行 · H3 术语一致性（服务名/接口名/字段名/错误码原样保留）· H4 来源可追溯（章节/URL/知识库条目/MR 号/需求规则 ID）· H5 多源融合须显式写"由 XX 补充"。

**本步输出**：《测试分析报告》（供用户确认；确认后作为 Step 2 输入，并随阶段 2 交付留档）。

### Step 1.5 — 规则契约（强制中间产物 · 与 Step 1 同属阶段 1）

> **在《测试分析报告》定稿之前完成**：报告第 7 节「规则可测率」直接引用本步结果。见 `references/rule_contract.md`。
> **豁免**：存量库规范化（Step 7）不适用（没有 `requirements.json`）；全套短规则（拆完 <20 行）且未命中下方触发判据时可省略，报告第 7 节说明理由，不虚报可测率。

把 `requirements.json` 的每条规则拆成"**一行一条可判定断言**"，四槽位齐全才算可测。**不可测的规则不许挂用例**——这条是本节的全部意义。

- **触发判据（命中任意一条就建）**：规则里出现 `表【…】`、单条 >80 字、≥5 个分号；或上一轮变异闸门报过"不可测量"；或某条规则在覆盖率报告里长期 0 覆盖；或有人在争"这条到底怎么算通过"。
- **命令（三步，顺序不可颠倒）**：
  ```bash
  # ① 拆骨架：只拆行 + 抽槽位，不编内容；抽不到的自动落 needs_info
  python scripts/rule_contract.py split requirements.json \
         -o testpoint/rule_contract.json \
         --prefix VOI --module 设备端-语音 --set-name 训练语音播报 --version V1.0.1
  # ② 查契约自身（建的时候 warn，检查点⓪ 人审改 block）
  python scripts/rule_contract.py lint testpoint/rule_contract.json \
         --requirements requirements.json --gate warn -o testpoint/规则契约lint.md
  # ③ 渲染人审表（Markdown 由它生成，不手写）
  python scripts/rule_contract.py render testpoint/rule_contract.json -o testpoint/规则契约.md
  ```
- **四槽位**：`trigger` 触发条件（前置+动作/事件）· `observe` 可观察结果（落点）· `threshold` 判定阈值·单位（**或逐字文案**）· `kind` 断言类型（只认 `assertion_lexicon` 的 8 类，**不造第九类**）。
- **三态**：`measurable` 四槽位齐全 → 进 Step 2；`needs_info` 缺阈值或是模糊词 → 进待澄清，**超时未确认按不可测处理**；`untestable` 命中 U1–U5（范围声明 / 算法中间式 / 原则机制 / 无判别要素 / 符号占位）→ 进《本次不测清单》。
- **表格型必须一行一条**：`R-011` 单条 1527 字、**15 条记录**，`mutation_audit` 只抽出 6 个变异体——那个百分比没有解释力。拆成 15 行后每行才有分母。`lint` R6 会拦"表格只给 1 行"。**拆记录要按列号、不能按「；」硬切**：单元格内部本身就含分号（如触发条件列"Δ≥max(1.0,8%)；维持≥5s；提前3s播"），硬切会把一条 6 列记录切成 1–5 格碎片（实测 15 条被算成 22 行）。
- **人只审两类**：`needs_info`（回问产品）与 `untestable`（确认后进不测清单）；`measurable` 抽检即可。建完过**人审四问**（角色数据环境 / 动作或事件 / 观察落点 / 判定依据），一问答不上就说明槽位里还藏着隐含信息。
- **为什么强制**：7 道闸门全在用例侧，需求侧 0 道。一条不可测规则 + 10 条用例能让预审 14 项全绿、评分全 100 分——这个缺口目前对任何闸门都不可见。

**本步输出**：`rule_contract.json` + `规则契约.md` + lint 报告（+ 出完用例后的契约覆盖报告）。
