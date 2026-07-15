# InterviewPilot Phase 6–13 实施设计

## 范围与边界

本次采用“现有基础设施 + 面试领域薄层”的最小改造。不替换 DeepTutor Session、Agent Runtime、Knowledge Base/RAG 和三层 Memory。新代码集中在 `deeptutor/interview/`。

下列数据始终是不同概念：

| 概念 | 责任 | 存储 |
| --- | --- | --- |
| CandidateProfile | 稳定的候选人和求职目标 | InterviewStore/profile |
| CompetencyState | 某知识领域的学习状态 | InterviewStore/competencies |
| InterviewSession | 可恢复的面试工作流聚合 | InterviewStore/sessions |
| AgentRuntimeState | 当次 Agent Run 的短期执行状态 | 现有 Runtime，不并入 Session |
| ConversationHistory | 原始对话记录 | 现有 Session/Chat 存储 |
| LongTermMemory | 经策略筛选后的跨会话记忆 | 现有 Memory L1/L2/L3 |

它们仅通过 `candidate_id`、`interview_session_id`、event id 和 source ref 关联，不相互嵌入整份数据。

## Phase 6 — Interview Memory

保留 `MemoryStore`、TraceEvent、L2/L3 Markdown 和引用校验，只新增 `interview` surface 与领域写入策略。

| Memory 类型 | 目的地 | 示例 |
| --- | --- | --- |
| Candidate Facts | L3/profile / Candidate Facts | 目标岗位、工作年限、技术栈、长期职业目标 |
| Interview Episodes | L2/interview / Interview Episodes | 某次 JVM 面试及其关键表现 |
| Learning Memory | L2/interview / Learning Memory | 稳定重复出现的知识或表达弱项 |

`MemoryCandidate` 包含 importance、confidence、novelty、repetition、contradiction 和 long_term_value。`MemoryWritePolicy` 产生 SAVE/MERGE/UPDATE/IGNORE：

- 低置信度、低重要性或无长期价值的内容 IGNORE；
- 重复或增补同一 logical key 时 MERGE；
- 冲突时，只有新证据 confidence 至少 0.75，且比旧事实高 0.10 才 UPDATE 原 entry；
- 其他冲突 IGNORE，留待用户确认。

UPDATE 是对原 entry 的原子编辑，因此不会并列保留互相矛盾的 active fact。每次被接受的写入先记录 L1 trace，L2/L3 entry 引用该 trace，保留可追溯性。

## Phase 7 — Resume / JD

`ResumeIngestionService` 和 `JobDescriptionIngestionService` 执行：

1. 保存带 SHA-256 的原始文本；
2. 调用 `SchemaExtractor`；
3. 用 Pydantic `ResumeProfile` / `JobDescriptionProfile` 做 `extra=forbid` 的最终验证；
4. 分开保存结构化数据；
5. 按 summary / technology stack / project 或 JD field 生成可检索 chunk。

简历不是一段大 Summary：projects 内含 role、technologies、responsibilities、decisions、challenges、outcomes 和 metrics。JD 分离 role、responsibilities、must-have、preferred、experience 和 domain requirements。

`JobMatchService` 只输出 strong_matches、partial_matches、missing_skills、interview_risks 和 priority_topics，每个 match 附证据与解释。第一版没有可校准分母，因此不输出百分比或 Match Score。

## Phase 8 — Interview Skills

新增四个 built-in Skill：

- `technical-interview`：一次一题、等待回答、不提前泄露、针对缺口追问；
- `project-interview`：基于简历证据追问方案、替代方案、故障、优化、10 倍规模和个人责任，禁止编造；
- `socratic-learning`：先诊断已有认知，逐步提示，最后 teach-back；
- `system-design-interview`：覆盖 requirements、assumptions、scale、API、data、architecture、bottleneck、trade-off 和 failure handling。

DeepTutor Skill schema 的 name 只允许小写字母、数字和连字符，因此实际包名使用连字符，对应产品概念中的下划线名称。

## Phase 9 — Mock Interview Capability

`mock_interview` 已注册到现有 Capability registry 和 request contract。它不是巨大 Tool，也不是完全自由 Agent Loop。

```mermaid
stateDiagram-v2
    CREATED --> INTRODUCTION
    INTRODUCTION --> ASKING: generate one main question
    ASKING --> WAITING_ANSWER: persist + present question
    WAITING_ANSWER --> EVALUATING: persist answer
    EVALUATING --> FOLLOW_UP_DECISION: structured evaluation
    FOLLOW_UP_DECISION --> ASKING: bounded follow-up
    FOLLOW_UP_DECISION --> ASKING: next main topic
    FOLLOW_UP_DECISION --> SUMMARY: finish or main-question limit
    SUMMARY --> UPDATE_COMPETENCY
    UPDATE_COMPETENCY --> COMPLETED
```

代码控制 stage transition、main question count、follow-up count、timeout、Session Persistence 和越界 decision 修正。LLM 只负责生成单题、结构化评价、追问建议和总结。每一轮 Web/API 调用只消费当前回答并持久化后续状态，可跨请求恢复。

## Phase 10 — Answer Evaluation

`AnswerEvaluation` 是严格 Structured Output。correctness、depth、clarity、practical_experience、completeness 每项都必须有：

- `score`: 0–1；
- `evidence`: 来自候选人回答的证据；
- `explanation`: 按 rubric 做出该判断的原因。

最终还包含 strengths、weaknesses、missing_points、follow_up_questions 和 improved_answer_structure。Schema 中故意没有 overall/total score。

## Phase 11 — Learning State

每个 AnswerEvaluation 生成一个 LearningEvent。首版规则是可解释的：

- correctness ≥ 0.80 且 completeness ≥ 0.65 为 correct；
- correctness ≥ 0.40 为 partial；
- 其他为 incorrect；
- error_type 由最低维度映射，并保存 evidence。

Competency updater 对最近 5 个同 topic event 做线性近因加权。1 条证据时 mastery 上限 0.50，2 条时上限 0.75，避免一次回答造成虚高掌握度。incorrect/partial/correct 默认在 1/3/7 天后复习，高 mastery 的 correct 延长到 14 天。

## Phase 12 — RAG Adaptation

`RAGEvidence` 统一为 `content/source/relevance/metadata`。来源分为候选人私有源（resume、target JD、personal notes、interview history）和学习源（technical documentation、books、interview material、question banks）。检索结果是 Evidence，不是最终答案。

`RAGDecisionPolicy` 默认在简历/JD/上传资料/知识库/引用任务中检索；当前回答的表达评价、紧接上文的追问和流程控制不检索。这是起点策略，最终会用 Tool Selection 数据集调整。

## Phase 13 — Evaluation

`deeptutor/interview/evaluation/dataset.json` 覆盖：

- Tool Selection：RAG / Resume / Memory / Competency 以及不应调用 RAG；
- Interview Behavior：不泄露答案、动态追问、错误/部分正确识别、适时停止；
- Memory：SAVE/IGNORE/MERGE/UPDATE 和冲突后单一 active fact；
- RAG：命中、无证据不生成断言、引用支持性；
- Evaluation：识别明显错误与五维结构。

`metrics.py` 明确了 Tool Selection Accuracy、Unnecessary Tool Call Rate、RAG Retrieval Hit Rate、Grounded Answer Rate、Memory Extraction Precision、Interview Evaluation Consistency、Workflow Completion Rate、TTFT、End-to-End Latency 和 Token Usage 的第一版公式。其中 latency 和 token 按 workflow stage 分组，便于定位哪个 LLM decision 是瓶颈。

## Tool 与 Capability 边界

原子操作保持为 Tool/Service 边界：读取 profile、读取 competency、简历/JD 检索、知识检索、单次 answer evaluation、单次 competency update 和 memory candidate 写入。

`mock_interview` 是 Capability，因为它组合多阶段任务并跨请求持久化。状态转换、限制和超时由确定性 Workflow 控制；内容生成和语义判断由 LLM 完成。这避免了把整个模拟面试封装成一个巨大 Tool。
