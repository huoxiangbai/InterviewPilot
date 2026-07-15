# InterviewPilot 目标架构与最小改造方案

## 1. 架构结论

InterviewPilot 不需要重写 DeepTutor 的 Agent 平台。最小方案是在现有 Web/API、session/turn、`ChatOrchestrator`、Tool/Capability registry、RAG、Skill 和 Memory 之上增加一个面试领域层，并在现有上下文装配点接入该领域层。

核心原则是：

- Existing Session Infrastructure 继续负责对话、消息分支、turn、流式事件和恢复。
- Existing Agent Runtime 继续负责选择 Capability、执行 Tool 和发送 `StreamEvent`。
- Interview Domain 负责 CandidateProfile、CompetencyState、InterviewSession、AnswerEvaluation 和确定性状态转换。
- Context Assembly 只生成当前 turn 的有界只读投影，不成为任何领域对象的权威存储。
- LLM 负责理解、提问、反馈和结构化评估候选结果；权限、状态迁移、评分聚合、复习调度和持久化由确定性代码负责。

## 2. 目标调用链

```text
User
  ↓
Web / API
  ↓
Existing DeepTutor Session Infrastructure
  sessions / messages / turns / turn_events
  ↓
Existing Agent Runtime
  TurnRuntimeManager → ChatOrchestrator → Capability → StreamBus
  ↓
Interview Context Assembly
  ├── Candidate Profile (bounded projection)
  ├── Competency State (selected topics only)
  ├── Recent Conversation (existing ContextBuilder)
  ├── Relevant Long-term Memory (retrieved, not full dump)
  ├── Resume / JD Context (scoped search results)
  ├── RAG Evidence (existing RAG pipeline)
  └── Active Interview Skill (existing Skill manifest/read_skill)
  ↓
Model
  ↓
Atomic Tools / Multi-stage Capabilities
  ↓
Deterministic Interview Workflow Service
  validate → transition → persist → emit domain event
  ↓
Response / Workflow State Update
```

这条调用链不把 CandidateProfile、CompetencyState 或 InterviewSession 塞进 `UnifiedContext.metadata` 后当作数据库使用。装配器只放入有大小上限、带来源和版本的上下文快照；写操作必须经过领域 service/repository。

## 3. 现有代码的改造分类

### 3.1 核心代码保持不修改

| 现有模块 | 决策 | 理由 |
| --- | --- | --- |
| `deeptutor/core/tool_protocol.py` | 不修改 | `BaseTool`、`ToolDefinition`、`ToolResult` 已满足单次原子工具。 |
| `deeptutor/core/capability_protocol.py` | 不修改 | `CapabilityManifest` 的 stages/tools/config 足够表达面试 Capability。 |
| `deeptutor/core/stream.py`、`stream_bus.py` | 不修改 | 现有流事件协议可承载阶段、内容、工具结果和完成状态。 |
| `deeptutor/runtime/orchestrator.py` | 不修改 | 已按 `active_capability` 路由并统一管理 StreamBus 生命周期。 |
| `services/session/protocol.py` | 不修改 | 继续只描述通用会话、消息、turn 和事件，不加入面试领域 CRUD。 |
| `services/session/sqlite_store.py` 中现有 `sessions/messages/turns/turn_events` | 不修改现有语义 | ConversationHistory 与 AgentRuntimeState 已正确分离；面试表通过新 store 管理。 |
| `services/session/context_builder.py` | 不修改 | 继续只做近期对话选择与旧消息压缩，不让它承担 Profile/Memory/RAG 检索。 |
| `services/rag/**`、`knowledge/**` | 不修改核心检索引擎 | 复用多 provider、索引版本和知识源追踪。面试分类与检索策略放适配层。 |
| `services/skill/service.py` | 不修改存储协议 | 继续使用 `SKILL.md` manifest + 按需 `read_skill`；新增面试 skills 即可。 |
| `services/model_selection/**`、`services/llm/**` | 不修改 | 模型选择、上下文窗口与供应商适配属于基础设施。 |
| `multi_user/**` 与认证依赖 | 不修改权限模型 | 新领域 repository 必须使用同一当前用户/workspace 隔离。 |

“不修改”是指不改变职责和公共协议；必要的 import/注册清单变化归入扩展，不要求复制这些核心实现。

### 3.2 只扩展的模块

| 模块 | 最小扩展 |
| --- | --- |
| `runtime/bootstrap/builtin_capabilities.py` | 注册 `mock_interview`、`project_interview`、`resume_diagnosis`、`job_match_analysis`、`learning_session`、`review_session`。 |
| `tools/builtin/__init__.py` 或新的 `tools/interview/__init__.py` | 把面试 Tool 类型加入 registry；推荐让聚合文件只 import `INTERVIEW_TOOL_TYPES`。 |
| `runtime/request_contracts.py` | 为每个面试 Capability 增加严格 Pydantic 请求配置和 JSON schema。 |
| `agents/chat/prompt_blocks.py` | 支持命名的 interview context blocks，并保持稳定顺序和每块 token 上限。 |
| `core/context.py` | 增加可选的类型化 `interview_context`，而不是继续扩大 catch-all `metadata`。普通 DeepTutor turn 默认为 `None`。 |
| `services/memory/paths.py` | 增加 `interview` surface；沿用 L1/L2/L3、引用和审阅机制。 |
| Knowledge Base metadata | 增加 `domain=interview`、`material_type`、candidate/company/role scope 与版本引用，不改变 RAG provider。 |
| Web capability manifest / i18n | 加入面试 workflow 名称、描述、阶段状态和错误文案。 |

### 3.3 必须改造的模块

| 模块 | 改造内容 | 保持的边界 |
| --- | --- | --- |
| `services/session/turn_runtime.py` | 在构造 `UnifiedContext` 前调用 `InterviewContextAssembler`；根据 capability/session 解析 candidate、面试场次和材料快照；把结果作为类型化只读上下文传入。 | 仍由它保存 user/assistant message、创建 turn、处理暂停/恢复、发布流事件。 |
| `agents/chat/agentic_pipeline.py` 的工具装配 | 增加 `has_interview_context` 等 mount flag；仅在面试 Capability 或显式面试 chat 中挂载面试工具。 | 保留现有 `compose_enabled_tools`、白名单、权限 gate 和 Tool registry。 |
| Chat/Capability prompt assembly | 把 Profile、Competency、Memory、Resume/JD、RAG 和 active skill 分块装配，定义优先级与 token budget；避免把所有字段一次性注入。 | Recent Conversation 仍来自现有 ContextBuilder；RAG 正文仍通过检索获得。 |
| API app wiring (`api/main.py`) | 挂载 `/api/v1/interview/*` 路由，并复用 `require_auth`。 | 不把领域 CRUD 放进 `/sessions` 路由。 |
| 前端 shell、composer 与 capability viewer | 将通用学习导航改为面试导航；面试 session 显示计时、阶段、题目、回答和结构化评估；resume/JD 选择成为面试材料选择器。 | 聊天流、session 选择、turn 取消/重连继续复用。 |
| 原 Mastery/Quiz 接入 | 新页面不直接读 `LearningProgress` 或 `notebook_entries`；通过迁移/适配器转换为 competency evidence 和 interview practice。 | 原模块可暂时保留用于兼容，不作为新领域权威数据源。 |

## 4. 新增后端模块

建议新增如下包，避免把业务逻辑继续堆进 `turn_runtime.py`：

```text
deeptutor/interview/
  domain/
    models.py                 # CandidateProfile, CompetencyState,
                              # InterviewSession, AnswerEvaluation
    enums.py                  # session type, stage, category, difficulty
    events.py                 # AnswerEvaluated, CompetencyUpdated, SessionAdvanced
    policies.py               # scoring, confidence, review scheduling
  application/
    context_assembler.py      # 构造有界 InterviewContextProjection
    workflow_service.py       # 确定性状态机、幂等命令、事务边界
    evaluation_service.py     # rubric 校验、派生总分、人工复核
    competency_projector.py   # evaluation → evidence → competency
  infrastructure/
    store_protocol.py
    sqlite_store.py
    pocketbase_store.py
    material_search.py        # resume/JD scoped retrieval adapter
  tools/
    knowledge.py
    profile.py
    competency.py
    evaluation.py
    memory.py
  capabilities/
    mock_interview.py
    project_interview.py
    resume_diagnosis.py
    job_match_analysis.py
    learning_session.py
    review_session.py
  prompts/{en,zh}/

deeptutor/api/routers/interview.py
```

`InterviewContextProjection` 建议只包含：`candidate_profile_summary`、`selected_competencies`、`material_refs/results`、`memory_snippets`、`session_snapshot`、`source_citations` 和各自版本号。原始简历/JD、全部 CompetencyState 与完整长期记忆不进入每次 prompt。

## 5. 数据库扩展

### 5.1 保持现有表不变

不向 `sessions`、`messages`、`turns`、`turn_events` 添加 Candidate/Profile/Competency JSON。它们分别继续作为 ConversationHistory 和 AgentRuntimeState 的权威存储。

`InterviewSession` 通过 `conversation_session_id` 和当前/最近 `turn_id` 引用现有表。这样普通聊天仍能运行，面试会话也可使用现有断线重连和事件回放。

### 5.2 新表/Collection

SQLite 与 PocketBase 应通过 `InterviewDomainStoreProtocol` 提供同一语义；若 MVP 先交付 SQLite，PocketBase 模式必须明确关闭面试写功能，而不是静默退化。

| 表/Collection | 关键字段 | 约束与索引 |
| --- | --- | --- |
| `candidate_profiles` | `id`, `user_id`, profile fields, `version`, timestamps | `UNIQUE(user_id)`；乐观锁 version。 |
| `candidate_materials` | `id`, `candidate_id`, `type`, `document_ref`, `content_hash`, `version`, scope | `type ∈ resume/jd/project/company`; hash/version 可追溯。 |
| `competency_states` | `id`, `candidate_id`, `topic_key`, `category`, scores, practice/review time, `version` | `UNIQUE(candidate_id, topic_key, category)`；索引 `next_review_at`。 |
| `competency_evidence` | `id`, `competency_state_id`, `evaluation_id`, dimension scores, weight, status, timestamp | `UNIQUE(competency_state_id, evaluation_id)`，保证幂等；支持 revoked。 |
| `interview_sessions` | `id`, `candidate_id`, `conversation_session_id`, `session_type`, `stage`, role/difficulty, snapshot refs, start/end, `version` | 索引 candidate/time 与 status；stage 使用受控枚举。 |
| `interview_questions` | `id`, `interview_session_id`, `parent_question_id`, topic/category, prompt, rubric/source refs, sequence | `UNIQUE(interview_session_id, sequence)`；支持追问题树。 |
| `interview_answers` | `id`, `interview_session_id`, `question_id`, message/attachment refs, submitted_at | 一个问题可多次回答；原始消息以引用关联。 |
| `answer_evaluations` | `id`, `answer_id`, five dimension scores, findings, rubric/evaluator versions, review status | 索引 answer；人工复核不覆盖旧版本。 |
| `interview_follow_ups` | `id`, `session_id`, parent question/answer, follow-up question, reason, status | 明确父链，避免只靠消息顺序推断。 |
| `workflow_checkpoints` | `id`, `interview_session_id`, `workflow_type`, `stage`, `state_version`, `last_command_id`, timestamps | `UNIQUE(interview_session_id, workflow_type)`；支持恢复和幂等命令。 |

数组型展示字段可在 MVP 中用 JSON 存储，但 evidence、question/answer/evaluation 关系必须规范化，才能撤销证据、重评估和重算 CompetencyState。

### 5.3 事务规则

1. `evaluate_answer` 先写 versioned AnswerEvaluation，再在同一应用事务中追加 competency evidence。
2. `update_competency_state` 不接受模型直接传入最终 mastery/confidence；它接收 `evaluation_id` 或受控 evidence command，由 policy 重算。
3. `advance_session` 使用 `expected_version` 和允许的 stage transition，重复 command 通过 `command_id` 幂等。
4. 记忆写入在主事务完成后由 domain event 触发；记忆失败不能回滚已提交的回答和评估。

## 6. Tool、Capability 与确定性 Workflow 的边界

### 6.1 Tool：单次、原子能力

Tool 必须可以在一次调用内完成，有明确输入/输出，不拥有跨 turn 的流程控制权。

| Tool | 实现与职责 | 不做什么 |
| --- | --- | --- |
| `retrieve_interview_knowledge` | 对现有 `rag` 的面试 scope 包装，返回证据、来源和版本。 | 不完成整场面试，不更新能力状态。 |
| `search_resume` | 在当前 candidate 的 resume material 中进行字段/语义检索。 | 不把完整简历注入 prompt，不修改 Profile。 |
| `search_job_description` | 检索已选 JD 的职责、要求、关键词并返回引用。 | 不执行完整 job-match 分析。 |
| `read_candidate_profile` | 返回按用途裁剪、脱敏的 Profile projection。 | 不返回聊天历史或长期记忆。 |
| `get_competency_state`（兼容别名 `read_competency_state`） | 按 topic/category 读取能力状态与有限 evidence 摘要。新代码统一使用 `get_*` 命名。 | 不扫描所有会话，不自行评估回答。 |
| `evaluate_answer` | 对一个已持久化 answer 按 versioned rubric 产生结构化评估草案并校验 schema。 | 不推进整场 session；不直接写 mastery 总分。 |
| `update_competency_state` | 接收已确认 evaluation/evidence ID，调用确定性 projector 幂等更新状态。 | 不允许模型指定任意 mastery/confidence。 |
| `save_learning_event` | 记录一次受控的练习/反馈领域事件及引用。 | 不写自由格式的全局对象快照。 |
| `save_interview_memory` | 把稳定、可归因的洞见提交到 interview memory surface。 | 不保存逐字回答、完整 Profile 或 CompetencyState。 |

这些工具应由 server 注入 `candidate_id`、`interview_session_id`、用户 scope 和 idempotency key；LLM 不能自行提供或跨用户切换这些标识。

### 6.2 Capability：多阶段任务

| Capability | 典型 stages | 使用的 Tool / Service |
| --- | --- | --- |
| `mock_interview` | prepare → question → await_answer → evaluate → follow_up/debrief | profile、competency、RAG、answer evaluation、session workflow。 |
| `project_interview` | select_project → probe_context → probe_decisions → probe_results → evaluate | resume/project search、RAG、evaluation、workflow。 |
| `resume_diagnosis` | load → extract → assess → prioritize → report | resume search、JD search、RAG；写诊断 artifact，不伪造面试证据。 |
| `job_match_analysis` | parse_role → map_evidence → identify_gaps → report | Profile/resume/JD retrieval；输出可追溯 match findings。 |
| `learning_session` | choose_gap → explain → practice → evaluate → schedule | competency、knowledge retrieval、evaluation、review scheduler。 |
| `review_session` | load_due → practice → evaluate → reschedule → summarize | due competency query、evaluation、deterministic scheduler。 |

完整模拟面试绝不能实现为一个巨大 Tool。它跨多个阶段和用户回合，需要暂停/恢复、持久化 checkpoint、追问和最终复盘，因此必须是 Capability；其中每个原子动作才调用 Tool。

### 6.3 确定性 Workflow：业务状态与副作用

确定性 Workflow 不是第三种 LLM 插件，也不替代 Capability。它是 Capability 调用的应用服务，负责模型不能自行决定的状态变化。

以下功能必须使用确定性 Workflow：

- InterviewSession 的合法 stage transition、开始/完成/取消和 checkpoint 恢复。
- 问题、回答、追问的顺序、父子关系和“当前待回答问题”约束。
- AnswerEvaluation schema/range/rubric version 校验及人工复核状态。
- evaluation → competency evidence 的幂等追加、撤销和全量重算。
- `mastery_score`、`confidence`、`evidence_count` 与 `next_review_at` 的计算。
- 权限、candidate/session scope、并发版本、command idempotency 和审计事件。
- 会话完成后的 summary/event/memory write 调度。

LLM 可以提出下一题、评估草案、追问主题和改进建议；Workflow 判断这些输出是否符合当前 stage 和 schema，持久化成功后再推进状态。若 LLM 调用失败，session 保持在可恢复 stage，不能留下“界面已推进但业务数据未写入”的半状态。

## 7. Context Assembly 设计

新增 `InterviewContextAssembler.assemble(request)`，由 `turn_runtime` 在现有 `ContextBuilder.build()` 之后调用。装配顺序建议如下：

1. 消费已经由现有 `ContextBuilder` 生成的近期消息与压缩摘要，不重复读取或压缩 ConversationHistory。
2. 根据 authenticated user 解析 `candidate_id`，根据请求解析并校验 `interview_session_id`。
3. 读取 CandidateProfile 的任务相关字段，并记录 profile version。
4. 根据 session topics、当前问题和用户消息选择少量 CompetencyState。
5. 从 LongTermMemory 检索相关片段；不再默认拼接全部 L3 文档到面试 prompt。
6. 通过 `search_resume` / `search_job_description` 或 material service 获取当前问题所需片段。
7. 通过现有 RAG 获取可引用证据。
8. 注入 active interview skill manifest；仅在匹配时由 `read_skill` 读取全文。
9. 对每类 block 分配预算、去重、保留来源，生成 `InterviewContextProjection`。

建议的优先级为：当前问题和 workflow state > Candidate/Profile 关键约束 > 相关 resume/JD 证据 > 相关 competency > 最近对话 > RAG > long-term memory。达到 token 上限时按相关性裁剪，不删除当前问题、stage 或评分 rubric。

## 8. 前端最小改造

### 8.1 候选人界面隐藏的现有页面/入口

后端模块暂不删除，只从 InterviewPilot 候选人导航、首页快捷入口和 capability picker 隐藏：

| 隐藏入口 | 路由/功能 | 处理 |
| --- | --- | --- |
| Partners | `/partners/**` | 候选人产品隐藏；管理员需要时保留。 |
| My Agents | `/agents`、原 Space agents 入口 | 隐藏，避免暴露本地子代理管理概念。 |
| Co-Writer | `/co-writer/**` | 隐藏；简历诊断由专用页面/Capability 替代。 |
| Book | `/book` | 隐藏；Interview KB/Materials 替代教材创作入口。 |
| Learning Space 通用首页 | `/space` | 隐藏，拆成 Profile、Competencies、Practice History。 |
| 原 Mastery Path | `/space/learning` 及 capability picker 的 `mastery_path` | 隐藏；由 learning/review session 替代。 |
| Notebooks、Question Bank、Personas、通用 Skills 编辑 | `/space/notebooks`、`/space/questions`、`/space/personas`、`/space/skills` | 候选人默认隐藏；题目历史和 coach 配置使用面试语义页面。 |
| Memory Workbench | `/memory/**` | 候选人默认隐藏或只提供“记忆与隐私”简化页；管理员/高级用户仍可审计。 |
| Knowledge Center | `/knowledge` | 候选人隐藏；管理员保留索引管理，候选人只看到 Materials。 |
| Playground 与通用 deep modes | `/playground`、deep_solve/deep_question/deep_research/visualize/math_animator | 不进入面试主导航和 capability picker；代码仍保留。 |
| 高级 Settings | models、embedding、MCP、agents、capabilities 等 | 托管产品中仅管理员可见；候选人保留外观、语言、语音、隐私。 |

隐藏必须同时发生在导航、直接页面 guard、capability API allow-list 和 composer 入口，不能只隐藏链接。

### 8.2 新增/替换页面

| 页面 | 建议路由 | 职责 |
| --- | --- | --- |
| Interview Dashboard | `/interview` | 下一场练习、到期复习、近期能力变化、目标岗位。 |
| Interview Room | `/interview/[sessionId]` | 计时、stage、问题/追问、回答输入、流式 coach、结束/取消。 |
| Candidate Profile | `/candidate-profile` | 岗位、经验、技术栈、公司、目标、沟通偏好。不要复用账号 `/profile` 的认证语义。 |
| Resume & JD Materials | `/materials` | 上传、版本、当前选中材料、权限和解析状态。 |
| Competency Map | `/competencies` | topic/category、mastery/confidence、证据和下次复习。 |
| Practice History | `/practice` | InterviewSession 列表、逐题回答、评估和复盘。 |

现有 `/home/[[...sessionId]]` 可保留为自由问答入口；从 Interview Room 发起的对话继续使用同一 UnifiedChat/WS 基础设施，但 UI 由 interview session state 驱动。

## 9. 分阶段实施

### Phase A：领域与只读上下文

- 新增模型、store protocol、SQLite schema、Profile/Material/Competency API。
- 新增 InterviewContextAssembler 和只读 profile/competency/material tools。
- 保持现有首页可用，用 feature flag 挂载面试上下文。

### Phase B：一次可恢复的 mock interview

- 新增 `mock_interview` Capability、InterviewSession/Question/Answer/Evaluation 表和 workflow checkpoint。
- 复用 session/turn/StreamBus/ask_user 完成暂停恢复。
- 实现 evaluate → evidence → competency 的确定性事务与复习计划。

### Phase C：产品表面收敛

- 上线 Dashboard、Interview Room、Profile、Materials、Competencies、Practice History。
- 通过产品模式 feature flag 隐藏通用学习页面和 Capability；保留管理员基础设施页面。
- 新增 project/resume/job-match/learning/review Capabilities，并复用 Phase B workflow primitives。

## 10. 验收边界

最小改造方案完成时应满足：

- 普通 DeepTutor chat 与既有 Capability 的 session/stream 行为不回归。
- 一次 mock interview 可以跨多个 user turn 暂停、重连、恢复和完成。
- CandidateProfile、CompetencyState、InterviewSession、ConversationHistory、AgentRuntimeState、LongTermMemory 分别有独立权威存储。
- 每个 competency 分数能追溯到 versioned AnswerEvaluation/evidence，并可撤销重算。
- Tool 都是单次原子调用；完整面试、诊断和复习都由 Capability 编排。
- 所有领域写入经过确定性 Workflow，模型不能直接越权改分、跳 stage 或跨 candidate 访问数据。
