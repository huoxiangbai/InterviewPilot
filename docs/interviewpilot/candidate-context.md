# InterviewPilot Candidate Context 设计

## 1. 目标与原则

每次面试相关 Agent Run 只装配完成当前任务所需的候选人上下文。上下文是一个有界、只读、可追溯的运行时投影，不是 CandidateProfile、CompetencyState、InterviewSession、ConversationHistory 或 LongTermMemory 的权威存储。

需要按任务动态选择：

- Candidate Profile
- Target Role
- Target JD
- Resume
- Current Competency State
- Recent Interview History
- Relevant Long-term Memory
- Retrieved Knowledge
- Current Interview Skill

明确禁止：

- 把完整简历永久放入 system prompt。
- 把候选人的所有 JD、所有项目和所有公司材料放入每个 turn。
- 把完整聊天历史或所有历史 session 合并进当前对话。
- 对面试 turn 调用 `read_l3_concat()` 后注入全部 Memory。
- 一旦选中过某段上下文就永久沿用，不在下一 turn 重新判断相关性、权限和版本。
- 将 Context projection 回写成 CandidateProfile、CompetencyState 或 LongTermMemory。

## 2. 现有 Context Infrastructure 评估

### 2.1 直接复用

| 现有能力 | 代码位置 | 复用方式 |
| --- | --- | --- |
| 类型化单 turn 上下文 | `deeptutor/core/context.py` 的 `UnifiedContext` | 继续作为进入 Capability/Tool 的请求上下文；增加一个可选的面试 projection。 |
| 分支隔离的近期对话 | `services/session/context_builder.py` | 复用 ancestor-chain 选择、旧消息摘要、anti-drift 重建和 token 估算。 |
| 累积来源清单 | `services/session/source_inventory.py` | 复用 source ID 去重、“当前来源给 preview、历史来源只给 identity”和按需 `read_source`。 |
| Prompt blocks | `agents/chat/prompt_blocks.py` | 复用命名 block 和稳定渲染；新增 interview blocks 与 task-aware 排序。 |
| RAG | `services/rag/**`、`rag` Tool | 继续按 query/KB 检索，返回证据和来源；不预加载整个 KB。 |
| Skill manifest | `services/skill/service.py` | 继续用 manifest 暴露可用 Skill；仅 active interview skill 注入全文或由 `read_skill` 按需读取。 |
| Context window detection | `services/llm/context_window.py` | 作为统一预算规划器的模型窗口来源。 |
| Tool-result window guard | `agents/chat/agentic_pipeline.py` | 保留超限时裁剪早期 Tool result 的最后防线。 |

### 2.2 现有实现不足

1. `ContextBuilder` 默认将约 35% 的模型窗口独立分配给聊天历史。Profile、Skill、Memory、材料、RAG 和 Tool schema 之后再加入，缺少全局预算协调。
2. `turn_runtime.py` 对被选中的 Memory 使用 `read_l3_concat()`，会连接全部 L3 文档；这不满足面试场景的相关性和最小披露要求。
3. `ChatPromptAssembler` 的 block 顺序是通用静态顺序，不能根据 mock interview、resume diagnosis、job match 或 review 调整。
4. Source Inventory 对附件采用 manifest + read-on-demand 的方向正确，但 CandidateProfile、CompetencyState、Resume/JD 和 Memory 尚没有统一的 `ContextItem` 结构、版本与选择理由。
5. Tool observations 只依赖最终窗口 guard；缺少每轮预算、结果去重以及“旧结果已被新结果取代”的处理。

这些缺口只要求小范围扩展，不要求重写 session、orchestrator、RAG、Skill 或 Memory 基础设施。

## 3. 最小扩展架构

```text
TurnRuntimeManager
  ├── existing ContextBuilder.build(history_budget_tokens)
  ├── InterviewContextAssembler.assemble(request, history_result)
  │     ├── ContextPolicyResolver       # task/stage → policy
  │     ├── ContextProvider[]           # profile/competency/material/memory/RAG/skill
  │     ├── ContextDeduplicator
  │     └── ContextBudgetPlanner
  └── UnifiedContext(interview_context=projection)
          ↓
     Chat/Capability Prompt Assembler
          ↓
     Agent Loop + per-round ToolObservationBudget
```

建议新增：

```text
deeptutor/interview/application/context/
  models.py              # ContextRequest, ContextItem, ContextPlan, ContextProjection
  policy.py              # task/stage priority profiles
  providers.py           # provider protocols and adapters
  selector.py            # relevance selection
  dedup.py               # exact/semantic/provenance dedup
  budget.py              # global token allocation
  assembler.py           # orchestration + selection trace
```

对现有代码只做以下兼容性扩展：

- `UnifiedContext` 增加 `interview_context: InterviewContextProjection | None = None`。
- `ContextBuilder.build()` 增加可选 `budget_tokens`；未提供时继续使用现有 35% 行为，保证普通 DeepTutor chat 不回归。
- `ChatPromptAssembler` 接收已经排好序的 interview blocks；不在 renderer 内重新读取数据库。
- `turn_runtime.py` 仅在面试 Capability 或 InterviewPilot coach turn 调用新 assembler。
- `MemoryStore` 增加按 entry/query/slot 读取的只读接口；现有 `read_l3_concat()` 为兼容模式保留。

## 4. 统一 Context 数据结构

所有 Provider 返回同一种候选项，选择器不直接拼接任意字符串：

```python
class ContextItem(BaseModel):
    id: str                       # 稳定 ID，如 profile:<id>:v3:target_role
    kind: ContextKind             # profile, competency, resume, jd, memory, ...
    content: str
    source_ref: str               # 可追溯的领域/文档引用
    source_version: str
    token_count: int
    relevance: float              # 与当前 task/query 的相关性
    recency: float
    authority: float
    required: bool = False
    sensitive: bool = False
    valid_from: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
```

`ContextProjection` 只保存本 turn 被选中的 item、渲染 block、token 使用量和 source refs。下一 turn 重新装配，不把本次 projection 当成长期缓存。

`ContextSelectionTrace` 记录 item ID、版本、入选/丢弃原因、dedup 关系和 token 数，用于测试和调试；不记录原始简历、JD 或 Memory 文本，也不注入 Prompt。

## 5. Context Selection

### 5.1 输入

`ContextRequest` 至少包含：

- authenticated `candidate_id`
- `task_type` / active Capability
- `interview_session_id` 与 workflow stage
- 当前 user message、question、answer 或 evaluation target
- current topics/category/difficulty
- selected resume/JD/material version
- active skill ID/version
- model context window、max output tokens 和 enabled Tool schemas

`candidate_id`、session ID 和材料 scope 由服务端解析，不能由 LLM 自由指定。

### 5.2 选择流水线

1. **Authorization and scope**：先按当前用户、candidate、session 和材料授权过滤。未授权内容不能进入候选池，更不能先检索再过滤。
2. **Resolve current versions**：锁定本场 InterviewSession 的 Profile/JD/Resume snapshot；自由 Coach turn 使用当前 active version。
3. **Build task query**：结合 task type、workflow stage、当前问题、topic、target role 与用户消息形成结构化查询。
4. **Gather candidates**：各 Provider 返回小规模候选项和元数据，不直接返回完整对象集合。
5. **Score and require**：标记 safety/workflow/current question 等不可丢项，其余按任务相关性、权威性、新鲜度和 token cost 排序。
6. **Deduplicate and resolve conflicts**：执行稳定 ID、内容 hash、近似内容与来源优先级规则。
7. **Budgeted selection**：先放 required/floor item，再按 task policy 填充，未用配额可以借给其他类别。
8. **Render named blocks**：保留 source/version，不把多个领域对象拼成一个无来源的 “candidate context” 大字符串。
9. **Record trace**：保存选择指标和丢弃原因，供测试与可观测性使用。

### 5.3 各来源的选择规则

| 来源 | 默认选择方式 | 默认上限/行为 |
| --- | --- | --- |
| Candidate Profile | 字段级选择，不序列化整个对象 | target role、level、relevant stack、communication preference；目标公司/项目仅任务相关时加入。 |
| Target Role | 当前 session snapshot 或 active role | 短 block，面试任务通常 required。 |
| Target JD | 按当前问题/能力维度检索 JD section | 只使用当前选中版本的 top chunks；保留 section 与 version。 |
| Resume | 按 skill/project/company/topic 检索 | 只取相关 summary/project/bullet；完整文件留在 material store/read tool。 |
| Competency State | topic/category 精确项 + 少量相邻项 | 当前 topic required；默认不超过 3 个 state，evidence 只给摘要和引用。 |
| Interview History | 当前 session 近期 turn + 相关历史 session summary | 使用 token budget 而非固定消息条数；不合并所有 session。 |
| Long-term Memory | 按 query 在 interview/preferences/profile slots 中选择 entry | top relevant entries，保留 ref；不使用全量 concat。 |
| Retrieved Knowledge | 对当前技术/行为框架问题执行 RAG | top-k 由预算决定；无知识性需求时不预取。 |
| Active Skill | workflow 显式绑定的一个 skill | active skill 为高优先级；其他 skills 只保留 manifest，不加载全文。 |
| Tool Observations | 当前 loop 中最新、仍被后续推理需要的结果 | 每轮重新评估；重复/过期结果裁剪或变成带 ref 的短摘要。 |

## 6. Context Priority

### 6.1 默认优先级

默认顺序为：

1. System / Safety Instructions
2. Active Skill
3. Current Interview Workflow State
4. Candidate Profile
5. Current Competency State
6. Resume / JD Relevant Context
7. Relevant Long-term Memory
8. Recent Conversation
9. RAG Evidence
10. Tool Observations

该顺序是 fallback policy，不是硬编码的全局渲染顺序。System/Safety 永远不可被任务策略降级；当前 workflow state 中的待答问题、合法 stage 和 rubric 也不可被裁剪。其余类别由 task/stage policy 调整。

### 6.2 动态评分

非 required item 使用可解释评分，而不是只看固定序号：

```text
selection_score =
    task_weight(kind)
  + stage_weight(kind)
  + relevance
  + authority
  + recency
  + diversity_bonus
  - token_cost_penalty
  - staleness_penalty
```

分数用于同一优先级层的选择；不能让一个高相关 RAG chunk 越过 safety，也不能让近期聊天中的猜测覆盖当前 Profile/JD snapshot。

### 6.3 按任务调整

| 任务 | 提升优先级 | 降低/按需 |
| --- | --- | --- |
| `mock_interview` | workflow/current question、active interview skill、current competency、recent session turns | Resume/JD 仅与问题或岗位相关时；RAG 仅需校准技术事实/rubric 时。 |
| `project_interview` | selected resume project、project bullets、workflow、project-interview skill | Long-term Memory 只取表达/历史弱点；通用 RAG 较低。 |
| `resume_diagnosis` | active resume、target JD、target role、diagnosis skill | Competency 只用于对照已知能力；聊天历史只保留用户本轮要求。 |
| `job_match_analysis` | target JD、resume evidence、target role、公司/岗位 KB | Memory 和 recent conversation 只保留偏好/约束。 |
| `learning_session` | current competency、error patterns、learning workflow、relevant RAG | Resume/JD 仅用于生成岗位相关例子。 |
| `review_session` | due competency、previous evidence/errors、review workflow、current answer | Profile 和材料降为短摘要；无关历史不加入。 |
| `ai_interview_coach` | 当前意图、recent conversation、Profile；再按意图选择 competency/material/memory/RAG | 不默认预取所有来源。 |

阶段也会改变优先级。例如 mock interview 的 `questioning` 阶段重视当前 topic/rubric，`evaluate` 阶段重视当前 question/answer/rubric 和相关 competency，`debrief` 阶段重视本场 evaluations、跨题 patterns 与 review plan。

## 7. Context Deduplication

### 7.1 去重层次

1. **Identity dedup**：相同 `kind + source_ref + source_version + chunk_id` 只保留一次。
2. **Exact content dedup**：规范化空白、Markdown 包装和大小写后计算 hash；相同内容保留权威来源，其他来源变成 references。
3. **Near-duplicate dedup**：有 embedding 时使用语义相似度；无 embedding 时使用 token shingles/Jaccard。高相似内容合并为一个 item，并保留所有 provenance refs。
4. **Fact-level dedup**：同一 Profile 字段、JD requirement、resume bullet 或 competency topic 使用领域 key 合并，避免摘要和原文重复出现。
5. **Cross-round Tool dedup**：相同 Tool + normalized args + source version 的结果复用引用；新检索覆盖旧检索时标记 superseded。

近似去重只用于明显重复内容，不能把“相似但结论不同”的信息静默合并。

### 7.2 权威来源规则

| 信息类型 | 权威来源顺序 |
| --- | --- |
| 候选人目标/经验/偏好 | 当前 CandidateProfile > session profile snapshot > Long-term Memory > conversation summary。 |
| JD 要求 | InterviewSession 的 JD snapshot > 当前 active JD version > resume/memory 中的转述。 |
| 简历与项目事实 | 当前 resume snapshot 的原文 > CandidateProfile project summary > conversation/memory。 |
| 能力状态 | CompetencyState + active evidence > session debrief summary > Long-term Memory。 |
| 技术事实/rubric | 受控 Interview KB/RAG evidence > Skill guidance >模型常识或历史对话。 |
| 沟通风格 | 当前 turn 明确指令 > CandidateProfile communication preference > Memory preference。 |

当来源冲突时不要简单去重：保留冲突标记和双方引用。确定性规则选择当前权威值，并将旧 memory/profile projection 标记为 stale；涉及候选人事实且无法自动判断时，要求用户确认。

## 8. Context Budget

### 8.1 一个全局预算

不再由 Conversation、Memory、RAG 和材料各自假设“还有足够窗口”。统一预算计算：

```text
W = effective model context window
O = reserved model output tokens
S = immutable system/safety + product identity
T = enabled tool schemas and tool instructions
U = current user message + current question/answer + attachment metadata
H = protocol/rendering safety margin

selectable_context_budget B = W - O - S - T - U - H
```

要求：

- `O` 至少为 capability 的 configured max output，并为 reasoning/provider 差异留安全量。
- `H` 使用固定下限加窗口比例（例如 `max(512, 5% * W)`），防止估算误差。
- 若 required content 已超过窗口，先压缩材料/历史，再拒绝运行并给出可操作错误；不能静默截断 safety、当前问题或 rubric。
- `ContextBuilder` 接收 Budget Planner 分配的 history budget，而不是始终自行占 35%。

### 8.2 默认软配额

以下比例只作用于可选择预算 `B`，是 soft cap，可根据 task policy 调整，未使用 token 自动进入共享池：

| Context 类别 | 默认软配额 | 说明 |
| --- | ---: | --- |
| Active Skill | 10% | 只加载 active skill；超长 references 按需读取。 |
| Workflow State | 10% | stage、current question、rubric、checkpoint；required floor 优先。 |
| Candidate Profile / Role | 7% | 字段级 projection。 |
| Competency State | 12% | 当前 topic + 少量相关状态/evidence 摘要。 |
| Resume / JD | 18% | relevant chunks；resume/JD 任务可提高到主要预算。 |
| Long-term Memory | 8% | 只选相关 entries。 |
| Recent Conversation | 18% | summary + recent turns；由现有 ContextBuilder 裁剪。 |
| RAG Evidence | 12% | 可引用 top chunks。 |
| Tool Observation Reserve | 5% | 初始未使用可借出，但 loop 开始后必须回收或裁剪低优先级上下文。 |

预算不是“每类必须填满”。没有相关 Memory 时分配为零；resume diagnosis 可以从 Conversation、Competency 和 Tool reserve 借给 Resume/JD；纯行为追问可以不给 RAG 预取预算。

### 8.3 Tool Observations 的滚动预算

Tool observation 在 loop 运行后产生，不能只依赖最终超窗裁剪：

- 每轮调用前计算当前 messages token 数和 observation reserve。
- 保留最近一次相同查询结果、当前推理明确引用的结果以及产生最终引用所需的 source metadata。
- 大结果保存到 source/artifact store，Prompt 中只放摘要和 `source_ref`。
- 被新结果取代、已写入领域对象或不再相关的旧结果改为现有 snip marker。
- 到达 hard limit 时停止 Tool 调用并进入有依据的回答；不能继续无限检索。

## 9. Prompt Block 渲染

建议 block 使用明确边界与来源：

```text
System / Safety
Active Interview Skill
Interview Workflow State
Candidate Profile & Target Role
Current Competency
Relevant Resume / JD Evidence
Relevant Candidate Memory
Conversation Summary + Recent Turns
Retrieved Knowledge Sources
Current User Message
```

Task policy 可以调整中间 block 顺序，但：

- System/Safety 总在最前。
- 当前 user message、question/answer 总在最后的当前请求位置，不埋入历史摘要。
- Tool observations 作为 loop message 追加，不伪装成 system instruction。
- 每个事实型 block 附 `source_ref/version`；Prompt 不暴露内部绝对路径、跨用户 ID 或不必要 PII。

## 10. Memory 与 History 的特殊规则

### 10.1 Long-term Memory

最小扩展为 `MemoryStore.search_entries(query, slots, surfaces, limit, budget_tokens)`：

- 使用现有 Markdown `Document/Entry` 和 refs 作为检索单元。
- MVP 可先用受控字段 + lexical/BM25 选择；已有 embedding 时再增加 semantic rerank。
- 返回 entry ID、text、refs、updated_at、score，不返回整个 L3 文件。
- Profile 冲突时以 CandidateProfile 为准，并把 Memory entry 交给后续清理流程，不在 Prompt 中同时重复。

### 10.2 Recent Interview History

- 当前 ConversationHistory 继续由 ContextBuilder 维护，并保持 edit-branch isolation。
- InterviewSession 之外的历史先读取 session/debrief summary；只有当前任务需要具体证据时才展开某个 question/answer/evaluation。
- 最近不等于相关。近期闲聊可以被丢弃，较早但与当前 topic 相同的 evaluation summary 可以入选。
- 对话摘要不能成为 CompetencyState 或 CandidateProfile 的权威来源。

## 11. 缓存与失效

允许缓存 Provider 检索结果，但 cache key 必须包含：

```text
candidate_id + task_type + workflow_stage + query_hash
+ profile_version + competency_versions
+ resume_version + jd_version + memory_revision + kb_index_version
+ active_skill_version
```

任一版本变化即失效。Context projection 最多缓存到当前 turn/command，不跨候选人共享，不把 sensitive content 写入普通应用日志。

## 12. 可观测性与测试

每个面试 turn 记录不含正文的 ContextSelectionTrace：

- model window、可选择预算、各类别 used/dropped tokens
- selected item IDs/versions/source types
- dropped reason：irrelevant、duplicate、stale、over_budget、unauthorized
- task policy 与 workflow stage
- ContextBuilder summary/recent token 使用
- RAG/Memory query 与结果数量的安全摘要或 hash

必须覆盖的测试：

1. 普通 DeepTutor chat 未提供 budget 时维持原 ContextBuilder 行为。
2. 面试 turn 不会调用全量 `read_l3_concat()`。
3. 只选择当前 candidate 和 InterviewSession snapshot 对应的 resume/JD。
4. 修改 Profile、JD、Resume、Competency 或 Skill version 后缓存失效。
5. 同一事实出现在 Profile、Memory 和 Conversation 时只渲染权威版本并保留 refs。
6. 不同 task type 会产生不同选择顺序和预算分配。
7. required blocks 超限时显式失败或安全压缩，不截断 safety/workflow/current question。
8. Tool results 连续增长时触发 per-round observation budget，仍能完成回答。
9. ContextSelectionTrace 不包含简历正文、Memory 原文或未脱敏 PII。

## 13. 验收标准

- 每次 interview Agent Run 都有 task/stage-specific ContextPlan。
- Candidate Profile、Competency、Resume/JD、Memory、Conversation、RAG 和 Tool observations 共享一个总预算。
- 默认优先级存在，但 resume diagnosis、job match、mock interview、learning 和 review 能按任务调整。
- 完整 Resume/JD/History/Memory 不会被永久注入每个 Prompt。
- 上下文中的事实可追溯到 source/version，并有可解释的选择和丢弃原因。
- 优先复用现有 ContextBuilder、Source Inventory、RAG、Skill manifest、PromptBlock 和窗口 guard。
- 最小扩展不改变普通 DeepTutor session/orchestrator 语义，也不混合 CandidateProfile、CompetencyState、InterviewSession、ConversationHistory 和 LongTermMemory。
