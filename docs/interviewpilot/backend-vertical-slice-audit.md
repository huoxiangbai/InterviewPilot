# InterviewPilot Backend Vertical Slice Audit

## Audit scope and method

本审计沿真实调用链检查，而不是根据文件名推断：

```text
REST / Unified WebSocket
  -> ChatOrchestrator
  -> CapabilityRegistry["mock_interview"]
  -> MockInterviewCapability
  -> InterviewWorkflow + InterviewStore
  -> InterviewDecisionAgent structured decisions
  -> LearningEventFactory -> CompetencyStateUpdater
  -> InterviewMemoryService -> DeepTutor MemoryStore -> L1/L2/L3
  -> StreamBus result / observation events
```

检查范围包括 `deeptutor/interview/`、Capability/Request registry、Memory surface、snapshot adapter、四个 Interview Skill 和相关测试。

## Implemented

### Candidate context

- `CandidateProfile` 是独立领域模型，存储于 `InterviewStore/profiles`，没有塞入 `UnifiedContext`、聊天历史或 Memory 文档。
- REST API 支持读取和更新 CandidateProfile。
- Mock Interview 启动时真实加载 CandidateProfile 和该候选人的 CompetencyState，并传给 Question Generation。
- 已存在的 InterviewSession 以自身 `candidate_id` 为准，不会被 request 默认值 `anonymous` 覆盖。

### Persistent interview workflow

- `mock_interview` 通过现有 `BUILTIN_CAPABILITY_CLASSES` 和 `CapabilityRegistry` 注册。
- REST start/submit 仍经 `ChatOrchestrator` 和 `StreamBus`，没有第二套 Agent Runtime。
- InterviewSession、Question、Answer、Evaluation、LearningEvent 和 CompetencyState 都会落盘，并可由新 `InterviewStore` 实例重新加载。
- 状态转换由 `InterviewWorkflow` 控制。当前持久化状态为：

```text
CREATED -> INTRODUCTION -> ASKING -> WAITING_ANSWER
WAITING_ANSWER -> EVALUATING -> FOLLOW_UP_DECISION
FOLLOW_UP_DECISION -> ASKING -> WAITING_ANSWER
FOLLOW_UP_DECISION -> SUMMARY -> UPDATE_COMPETENCY -> COMPLETED
any non-completed state -> FAILED
```

- 非法转换抛出 `WorkflowStateError`。
- `max_questions`、`max_follow_ups` 和 session timeout 由代码执行，不由模型决定。
- Answer 要求稳定 `answer_submission_id`。相同 submission ID 的网络重试返回当前状态，不重复评价、生成 LearningEvent 或写 Memory。
- `COMPLETED` 重放为只读，不重复完成副作用。
- FAILED 持久化 `failure_code`、`failure_message`、`failure_stage`、`failed_at`，可以诊断模型超时、结构化输出错误、状态错误和一般 Capability 错误。

### Structured LLM decisions

以下输出均以 Pydantic JSON Schema 约束，并使用 JSON response format：

- `QuestionDecision`
- `AnswerEvaluation`
- `FollowUpDecision`
- `SessionSummary`
- `MemoryExtraction`

`AnswerEvaluation` 的 correctness、depth、clarity、practical_experience、completeness 每项包含 score、evidence、explanation；顶层还包含 strengths、weaknesses、missing_points、evidence、follow_up_topics 和 improved answer structure。不存在不可解释的总分字段。

`InterviewDecisionAgent._structured` 显式处理 malformed JSON、缺字段、错误类型和 partial output，统一抛出 `StructuredOutputError`；模型超时抛出 `ModelDecisionTimeout`。错误不会被静默吞掉，并会令 Session 进入可诊断 FAILED。

### Deterministic learning state

真实链路为：

```text
AnswerEvaluation -> LearningEvent -> CompetencyStateUpdater -> CompetencyState
```

LLM 不能直接写 mastery。Updater 考虑 evaluation result、event confidence、同主题重复证据、旧 mastery 和 evidence count。1 条证据时 mastery 上限为 0.50，2 条时上限为 0.75。每次更新保存 `last_update_reason`，记录旧值、新值、结果、置信度、证据数量和更新权重。复习间隔为可解释的 1/3/7/14 天规则。

### Real DeepTutor Memory integration

- 新增 `interview` surface，但继续使用 DeepTutor `TraceEvent`、`MemoryStore.apply_ops_payload`、L2/L3 Markdown、引用校验和 snapshot/consolidation 机制。
- Candidate Facts 写入 L3 `profile`。
- Interview Episodes 和 Learning Memory 写入 L2 `interview`。
- SAVE/MERGE/UPDATE/IGNORE/CONTRADICTION 均由确定性 `MemoryWritePolicy` 控制。
- 同 logical key 重试执行 MERGE；高可信冲突才 UPDATE 原 entry，避免并列保留矛盾 active fact。
- Memory 只在 Session 完成路径执行，不是每条回答都写长期 Memory。
- `memory_write_completed` 是进入 COMPLETED 的硬前置条件；Memory backend 失败会令 Session 进入 FAILED。
- 集成测试使用真实 `MemoryStore`，验证 L1/L2/L3 实际文件和三个 Memory 分类，而非内存假仓储。

### API and events

- 新增 `/api/v1/interview` REST router，并挂载到现有 FastAPI app。
- Candidate read/update、Session create/start/submit/state/history/result、Competency list/detail 均已形成路由。
- Interview 事件作为现有 StreamBus `observation` 事件的 `metadata.interview_event` 发送；终态仍使用统一 Capability result envelope。

### Interview Skills

`technical-interview`、`project-interview`、`socratic-learning`、`system-design-interview` 位于现有 builtin skill root，frontmatter 满足现有 SkillService name/schema，可由原 `read_skill` 基础设施发现和读取。没有第二套 Skill loader。

## Partial

### Candidate context assembly

Profile 和 Competency 已接入问题生成，但 Resume/JD relevant chunks、Long-term Memory、RAG Evidence 和 active Skill 尚未组成统一的面试 Context Selector。当前问题生成只拿到 Profile、Competency、Session fields。这不影响最小 Mock Interview 闭环，但尚未完成 Phase 5 的完整动态上下文策略。

### Resume/JD

Schema-first ingestion、源文档保存、结构化提取、检索分块和无虚假百分比的 Job Match 已实现为领域服务；尚未暴露 Resume/JD REST 上传接口，也未接入 Mock Interview 的检索决策。

### RAG

`RAGDecisionPolicy` 和 `RAGEvidence` contract 已实现，但 Mock Interview 当前没有调用 DeepTutor `rag` tool。知识型问题仍主要依赖模型与传入 Profile/Competency，而不是来源证据。因此 RAG adaptation 是部分实现，不应标记为闭环完成。

### Skill activation

四个 Skill 可被 SkillService 发现，但 Mock Interview Capability 尚未根据 `session_type` 自动选择并注入对应 Skill 正文。当前关键行为由专用结构化 prompt 和状态机保证，Skill 仍主要供通用 chat agent 按需读取。

### Failure recovery

FAILED 已可诊断且不会继续产生副作用，但尚无显式 retry/resume endpoint。尤其是部分 Memory entry 已写入、随后另一个 Memory 写入失败时，需要人工重启或未来的 recovery command。logical-key MERGE 降低了重试重复风险，但没有实现自动补偿事务。

## Stub / Placeholder

Capability manifest 的以下 `tools_used` 名称目前只是架构声明，没有对应 `BaseTool` 注册类：

- `retrieve_interview_knowledge`
- `search_resume`
- `read_candidate_profile`
- `get_competency_state`
- `update_competency_state`
- `save_interview_memory`

当前 Capability 直接调用等价的领域 service/repository。它们不能被通用 Agent Loop 当作工具调用，也不能计入 Tool Selection Accuracy。后续最小方案是为现有 service 添加薄 `BaseTool` adapter，并由 Interview Capability/ToolMountFlags 按上下文挂载；不能再复制存储或检索实现。

Evaluation dataset 和 metric definitions 是离线评估资产；当前没有自动 evaluator runner，因此不能把它们视为已经持续执行的评测系统。

## Missing

完成更广义后端产品化仍缺少：

- Resume/JD upload、parse status、structured result 和 search REST endpoints；
- 真正调用 DeepTutor RAG 并返回 `content/source/relevance/metadata` evidence 的 Interview Tool adapter；
- session-type -> active Interview Skill 的确定性选择；
- FAILED session 的受控恢复、重试和部分副作用补偿；
- 多进程并发控制或持久化层 optimistic locking；当前 atomic replace + 进程内 lock 对单进程可靠，但不是跨进程事务；
- API pagination、retention/delete、candidate authorization 的产品级策略；当前依赖现有 workspace/auth 隔离；
- 实际模型/provider 的 staging evaluation。测试使用确定性 LLM test double 驱动真实 Capability、Workflow、Store 和 Memory，避免测试波动，但不能替代 provider 级验证。

## Architecture boundary validation

| Boundary | Result | Evidence |
| --- | --- | --- |
| Agent Runtime 不含 Interview 业务判断 | Pass | Runtime 只按 `active_capability` 路由；所有面试判断在 `deeptutor/interview`。 |
| Session 基础设施未复制 | Pass with note | Conversation session/turn 仍由原 Session Runtime 管理；InterviewSession 是独立业务聚合。其 file repository 类似现有 LearningStore，但不是聊天 Session 的复制。 |
| RAG 未复制 | Pass | 只有 decision/evidence contract，没有新建 vector index 或 retriever。 |
| Memory 未形成第二套系统 | Pass | InterviewMemoryService 最终写入原 MemoryStore L1/L2/L3；InterviewStore 不保存长期 Memory 正文。 |
| Capability 使用现有 Registry | Pass | `mock_interview` 在 builtin registry 中按 class path 加载。 |
| Skill 使用现有基础设施 | Pass | 四个 Skill 位于 `BUILTIN_SKILLS_ROOT`，遵守 SkillService frontmatter。 |

### Duplicated-responsibility watch list

`InterviewStore/sessions` 与 DeepTutor conversation Session 都带 “session” 名称，但职责不同：前者保存问题链、评估引用和业务状态机，后者保存 messages、turns 和 runtime events。现在不应合并模型。若未来需要强事务或查询能力，最小 consolidation plan 是把 `InterviewStore` 实现替换为现有 SQLite service 上的独立 interview tables/repository，同时保留领域接口和 ID 引用。迁移风险包括旧 JSON 数据迁移、多用户 workspace 路径、进行中 Session 的 version/幂等键保持，以及 Memory snapshot 对 JSON sessions 的读取适配。

## Verified current vertical slice

```text
Create/load CandidateProfile
  -> persist CREATED InterviewSession
  -> start through ChatOrchestrator/Capability
  -> structured QuestionDecision
  -> persist question + WAITING_ANSWER
  -> submit answer with idempotency key
  -> persist answer + EVALUATING
  -> structured AnswerEvaluation
  -> persist evaluation
  -> deterministic LearningEvent/Competency update
  -> structured FollowUpDecision
  -> bounded follow-up or next main question
  -> structured SessionSummary + MemoryExtraction
  -> real DeepTutor Memory SAVE/MERGE/UPDATE/IGNORE policy
  -> persist COMPLETED
  -> reload session/history/result from a fresh repository instance
```
