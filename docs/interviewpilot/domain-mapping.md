# DeepTutor → InterviewPilot：领域映射

## 结论

InterviewPilot 应复用 DeepTutor 的通用 Agent、知识检索、会话与可扩展工作流基础设施，但不能把学习产品中的名称直接替换为面试名称。当前代码中，学习者并不是一个单一的 `Learner` 实体；学习进度、聊天记录、三层记忆和运行中的 Agent turn 已经是分离存储的。因此，InterviewPilot 应新增以候选人为中心的业务模型，并通过 ID/引用与既有基础设施关联。

本设计中的 “Candidate” 是业务主体；“Interview Coach” 是由 persona、提示词和工作流共同构成的服务角色，而不是把 DeepTutor 的运行时对象整体复制为一个用户模型。

## 从现有实现得到的约束

| 现有实现 | 观察 | 对 InterviewPilot 的影响 |
| --- | --- | --- |
| `deeptutor/core/context.py` 的 `UnifiedContext` | 是单次请求的上下文包，包含当前消息、会话历史、KB、记忆提示、persona 和技能清单。 | 不把它持久化为 CandidateProfile 或 InterviewSession；仅在执行面试工作流时由各领域对象投影生成。 |
| `services/session/sqlite_store.py` | `sessions`、`messages`、`turns`、`turn_events` 是独立表；一个会话可有多条消息和多次运行。 | 业务 `InterviewSession` 不能兼作聊天消息表或 Agent 执行状态表。 |
| `services/session/turn_runtime.py` | `_TurnExecution` 保存 task、订阅者、事件队列和回复队列等短暂执行状态。 | 新建 `AgentRuntimeState`，按 `turn_id` 管理；它可引用面试会话，但不属于会话业务数据。 |
| `services/memory/paths.py` 与 `services/memory/store.py` | 记忆分为 L1 trace、按 surface 的 L2 摘要、跨 surface 的 L3（recent/profile/scope/preferences）。 | 候选人长期记忆应扩展该分层机制；能力分数、会话题目和简历原文不应塞入记忆文档。 |
| `learning/models.py`、`learning/service.py` | `LearningProgress` 已分开保存题目尝试、错误记录、掌握度、待复习任务；掌握度由近期正确率和证据数量共同约束。 | `CompetencyState` 可适配其评分、错误模式与复习机制，但粒度改为面试知识/能力主题。 |
| `api/routers/quiz_judge.py`、`question_notebook.py` | Quiz 的题目、作答、AI 评语与追问会话是可追溯的记录，而非只有一个分数。 | Interview Practice 应保留问题、回答、追问与评估链，并额外关注表达和实战经验。 |
| `services/skill/service.py`、`core/capability_protocol.py` | Skill 是按需读取的 `SKILL.md` 作业手册；Capability 是拥有 stages 的多步骤 pipeline。 | 面试场景的技巧指南与执行流程分别扩展为 Interview Skill 和 Interview Workflow，不能合并。 |

## 领域映射

| DeepTutor Existing Concept | InterviewPilot Concept | Strategy |
| --- | --- | --- |
| Learner（当前主要隐含于用户隔离的 workspace，而非单独领域类） | Candidate | **Adapt**：新增 CandidateProfile 作为显式业务档案；保留现有 user/workspace 作为权限与数据隔离边界。候选人档案不是通用用户设置，也不是聊天上下文。 |
| Tutor（chat agent、persona 与 partners 共同提供辅导行为） | Interview Coach | **Adapt**：以专用 coach persona、评估提示词和工作流配置表达角色。不要把 persona 文件或伙伴运行时误建成 CandidateProfile 的字段。 |
| Knowledge Base（可选 RAG provider、索引版本、连接型知识源） | Interview Knowledge Base | **Keep**：复用 KB 管理、检索和来源追踪；增加面试语义分类与授权范围，如岗位题库、公司资料、JD、简历、项目材料。知识源仍是可版本化资源，不归属某次面试会话。 |
| Memory（L1/L2/L3、可审计且按 surface 汇总） | Candidate Long-term Memory | **Extend**：保留分层、引用和人工审阅机制；扩展候选人的稳定偏好、长期目标、跨场次规律、教练策略。原始回答、完整简历和 CompetencyState 只存引用/摘要，保持各自的权威数据源。 |
| Mastery（knowledge point、attempt、error record、spaced review） | Interview Competency | **Adapt**：以 `CompetencyState` 替代仅面向课程/书籍的 `LearningProgress`。沿用证据驱动、错误分类、近期加权和复习队列，但评分证据包含答案评估及面试表现，而不限于判对/判错。 |
| Quiz（题目、作答、AI judge、question notebook、follow-up） | Interview Practice | **Adapt**：将练习扩展为技术题、项目深挖、行为面、系统设计、HR 等 session type。每次作答产生 `AnswerEvaluation`，并可生成追问与能力证据。 |
| Skill（按需读取的 `SKILL.md` playbook） | Interview Skill | **Extend**：复用按需加载、前置条件和可组合的技能包；新增如 STAR 叙事、系统设计、代码面试、简历解析、公司研究等面试方法论。Skill 规定“如何做”，不保存候选人的熟练度。 |
| Capability（带 `manifest/stages/tools_used` 的多阶段 pipeline） | Interview Workflow | **Extend**：复用 capability registry 与流式阶段执行；新增诊断、模拟面试、答案复盘、JD 对齐、简历反馈、复习计划等 workflow。工作流只编排过程，业务结果写入相应领域对象。 |

## 新核心领域模型

以下为概念/持久化模型草案。除标注为派生值的字段外，模型应有稳定 ID、`candidate_id`、`created_at`、`updated_at` 与必要的版本/审计信息。时间使用带时区的 UTC 时间戳。

### CandidateProfile

候选人的稳定目标与背景档案，是教练生成问题、选择难度和评估建议的输入。它不记录逐题表现，也不承载聊天消息。

| 字段 | 建议类型 | 说明 |
| --- | --- | --- |
| `id` / `candidate_id` | UUID | 业务主键；与认证用户/workspace 的映射显式保存。 |
| `target_role` | string | 目标岗位，如 Backend Engineer。 |
| `experience_level` | enum | 如 intern/junior/mid/senior/staff；不以自由文本替代。 |
| `years_of_experience` | decimal | 工作年限，可为 0；与 experience_level 分开，避免推断。 |
| `technology_stack` | string[] | 候选人希望或能够面试的技术栈。 |
| `target_companies` | CompanyTarget[] | 公司名、优先级、地区/团队偏好等结构化目标。 |
| `target_job_description` | JobDescriptionRef | JD 原文或受控文档引用、来源、提取时间；大型原文存文档库。 |
| `resume_summary` | text | 面向教练的摘要；完整简历使用受权限控制的文档引用。 |
| `project_experience` | ProjectExperience[] | 项目名称、角色、问题、行动、结果、技术、可用于深挖的证据。 |
| `interview_goals` | InterviewGoal[] | 截止时间、目标公司/岗位、优先事项和可衡量目标。 |
| `communication_preferences` | CommunicationPreferences | 语言、反馈直接程度、回答时长提示、无障碍/沟通偏好。 |

### CompetencyState

`CompetencyState` 表示候选人在一个可复用面试主题上的当前能力状态。例如 “Java 并发/锁”、“系统设计/缓存一致性” 或 “行为面/冲突处理”。它以 `(candidate_id, topic, category, scope)` 唯一，而不是以单一面试会话唯一。

| 字段 | 建议类型 | 说明 |
| --- | --- | --- |
| `id` / `candidate_id` | UUID | 主键与所有者。 |
| `topic` | string | 可展示的主题名称。 |
| `category` | enum | technical / system_design / coding / behavioral / project / domain / communication 等受控类别。 |
| `mastery_score` | decimal [0, 1] | 派生的综合掌握度；可继承近期加权与低证据上限策略。 |
| `confidence` | decimal [0, 1] | 对评分可靠性的置信度，不等同 mastery；由证据数量、覆盖度和新鲜度计算。 |
| `evidence_count` | integer | 已采纳的评估证据数量。 |
| `strengths` | EvidenceNote[] | 已证实的优点，带 evaluation/session 引用。 |
| `weaknesses` | EvidenceNote[] | 待改进点，带严重度、状态和引用。 |
| `error_patterns` | ErrorPattern[] | 跨题归纳的问题，如遗漏边界条件、缺少量化结果、表达不清。 |
| `last_practiced_at` | datetime? | 最近一次产生有效证据的时间。 |
| `next_review_at` | datetime? | 下次复习时间，由间隔复习策略产生。 |

`AnswerEvaluation` 结论可以追加为 evidence，并更新本模型；删除或重评估证据时必须可重算 `mastery_score` 与 `confidence`，不要只保存不可解释的总分。

### InterviewSession

业务上的一次面试练习或复盘容器。它可以关联一个底层聊天 `session_id`，但二者不是同一概念：聊天会话存放消息分支和 Agent turn；InterviewSession 存放面试业务生命周期、问题链和评估引用。

| 字段 | 建议类型 | 说明 |
| --- | --- | --- |
| `id` / `candidate_id` | UUID | 主键与候选人归属。 |
| `session_type` | enum | diagnostic / mock_technical / coding / system_design / behavioral / project_deep_dive / hr / review。 |
| `target_role` | string | 本场目标岗位；默认取 Profile 快照但可覆盖。 |
| `difficulty` | enum or 1–5 | 本场难度，不与候选人经验等级混淆。 |
| `topics` | TopicRef[] | 本场覆盖主题及计划权重。 |
| `current_stage` | enum | setup / questioning / follow_up / evaluation / debrief / completed / cancelled。 |
| `questions` | QuestionRef[] | 题目及其顺序、来源、预期考察能力；正文可存题库资源。 |
| `answers` | AnswerRef[] | 候选人原始回答、附件和对应问题的引用。 |
| `follow_ups` | FollowUpRef[] | 因回答生成的追问，以及父问题/父回答关联。 |
| `evaluations` | AnswerEvaluationRef[] | 每题或阶段评估的引用；会话汇总可为派生读模型。 |
| `started_at` | datetime | 开始时间。 |
| `completed_at` | datetime? | 正常结束时间；取消时为空并由状态解释。 |

建议额外保存 `profile_snapshot_id`、`job_description_snapshot_id`、`conversation_session_id`、`workflow_run_id` 和 `coach_config_version`，保证之后可解释“当时基于什么资料与规则做出的评估”。

### AnswerEvaluation

对一次候选人回答的结构化评估。它属于某个 `answer_id`，可由教练工作流生成、人工复核或多评估器汇总；不要仅保存一段不可计算的 AI 文本。

| 字段 | 建议类型 | 说明 |
| --- | --- | --- |
| `id` / `candidate_id` | UUID | 主键与候选人归属。 |
| `session_id` / `question_id` / `answer_id` | UUID | 评估对象链路。 |
| `correctness` | decimal [0, 1] or rubric level | 技术事实与推理是否正确；行为题可表示证据/情境匹配度。 |
| `depth` | decimal [0, 1] | 原理、权衡、边界和追问承受能力。 |
| `clarity` | decimal [0, 1] | 结构、表达、术语准确性与可理解性。 |
| `practical_experience` | decimal [0, 1] | 是否提供可信的项目实践、数据和责任边界。 |
| `completeness` | decimal [0, 1] | 是否覆盖题目所要求的关键维度。 |
| `strengths` | Finding[] | 被验证的亮点，最好引用回答片段或证据。 |
| `weaknesses` | Finding[] | 可行动的不足，含严重度。 |
| `missing_points` | RubricPoint[] | 尚未覆盖的关键点。 |
| `suggested_improvement` | ImprovementPlan | 下一次回答/练习可直接执行的建议。 |
| `follow_up_topics` | TopicRef[] | 应继续追问或安排练习的主题。 |

建议补充 `rubric_version`、`evaluator`、`evaluated_at`、`evidence_refs`、`overall_score`（派生）与 `review_status`。`overall_score` 不应替代五个维度分数和文字发现。

## 必须保持分离的模型边界

| 模型 | 权威内容 | 可引用的对象 | 明确不应包含 |
| --- | --- | --- | --- |
| `CandidateProfile` | 稳定背景、求职目标、沟通偏好、项目经验 | JD/简历文档、公司目标 | 逐题分数、完整消息历史、运行中 task、L1 trace。 |
| `CompetencyState` | 一个主题的可解释能力状态和证据索引 | AnswerEvaluation、InterviewSession、ReviewTask | 完整问题/回答正文、用户偏好全文、Agent 事件流。 |
| `InterviewSession` | 一次面试业务流程、题答追问评估关系 | Profile/JD 快照、聊天 session、工作流 run | 全局长期偏好、跨场次的总能力状态、进程内队列。 |
| `AgentRuntimeState` | 某个 workflow/turn 的状态、stage、工具调用、重试、取消和流式事件游标 | `workflow_run_id`、`turn_id`、可选 `interview_session_id` | Profile、能力分数、长期记忆、业务问题答案的权威副本。 |
| `ConversationHistory` | `messages` 的有序、可分支对话记录及附件 | `conversation_session_id`、业务对象链接元数据 | 能力聚合、长期记忆摘要、运行中订阅者/任务。 |
| `LongTermMemory` | 经审阅的跨会话偏好、稳定事实、长期规律及来源 | Profile/Session/Evaluation 的引用 | 作为 CandidateProfile、CompetencyState 或消息历史的替身；不保存未经治理的大段原始内容。 |

关系概览：`CandidateProfile` 由 Candidate 拥有；Candidate 可拥有多个 `InterviewSession` 和多个 `CompetencyState`。一次 `InterviewSession` 产生 `AnswerEvaluation`，其被采纳后更新相关 `CompetencyState`，并可向 `LongTermMemory` 提交经审阅的稳定洞见。`ConversationHistory` 和 `AgentRuntimeState` 分别通过引用服务该会话，不反向成为业务聚合根。

## 写入与一致性规则

1. 先持久化问题、回答和 `AnswerEvaluation`，再以可追溯 evidence 更新 `CompetencyState`；评估失败或被人工推翻时可重算能力状态。
2. `InterviewSession.current_stage` 是业务阶段；`AgentRuntimeState.stage/status` 是执行阶段。两者允许有关联，但不得使用同一字段或状态机。
3. Profile 的修改影响后续会话；已开始会话使用 profile/JD 快照，避免历史评估被悄然改变。
4. Long-term Memory 只接收稳定、可归因且适合跨会话复用的信息。它可以提示教练，但不能越过 Profile、CompetencyState 或 InterviewSession 的权威数据。
5. Interview Knowledge Base 与 Candidate 私有材料必须有来源、访问范围和版本；每次评估记录使用的 KB/JD/简历快照引用。

## 建议的落地顺序

1. 建立 `CandidateProfile`、`InterviewSession`、`AnswerEvaluation` 的独立存储和引用 ID，不改写现有聊天表结构。
2. 实现 `CompetencyState` 投影器：从已确认的 AnswerEvaluation 生成证据、错误模式、掌握度和复习计划。
3. 用 Interview Workflow 编排模拟面试与复盘；工作流通过适配层读写领域模型，并继续使用现有 Capability/Skill/KB/Memory 基础设施。
4. 最后为 Candidate Long-term Memory 增加面试专用 surface/汇总规则，并在写入前执行来源和稳定性治理。
