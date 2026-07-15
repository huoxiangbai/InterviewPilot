# InterviewPilot 第一版产品表面收敛

## 目标与审计结论

Stage B 将现有 DeepTutor 通用学习工作台收敛为 InterviewPilot 的八个一级入口，同时保留 `deeptutor` 兼容模式。第一阶段只隐藏，不删除历史页面、Capability、Viewer、API 或用户数据。

实际代码审计结果：

| 关注点 | 实际实现 |
| --- | --- |
| Framework | Next.js 16 App Router、React 19、TypeScript、Tailwind CSS 3 |
| Route structure | `web/app` 下用 `(workspace)`、`(utility)`、`(auth)`、`(admin)` route groups；工作区和工具页分别有 layout |
| Sidebar source | `web/components/sidebar/SidebarShell.tsx`；Stage B 后由 `web/lib/product-surface.ts` 提供配置，不再在组件内定义菜单 |
| Menu configuration | `navigationFor()` 根据 `ProductMode` 与 `ProductFeatures` 一次性过滤 |
| Feature flags | `NEXT_PUBLIC_PRODUCT_MODE`/`DEEPTUTOR_PRODUCT_MODE` 或 `data/user/settings/system.json.product_mode`；子功能由 `NEXT_PUBLIC_INTERVIEWPILOT_FEATURES` 或 `system.json.interviewpilot_features` 提供 |
| Page layout | `(workspace)` 使用 `UnifiedChatProvider`；`(utility)` 提供通用 Sidebar；两者同时执行 `ProductRouteGate` 与原 `CapabilityGate` |
| API client | `web/lib/api.ts` 的 `apiFetch`、同源 proxy 与认证重定向 |
| Streaming client | `web/lib/unified-ws.ts` 的 `UnifiedWSClient`，支持 heartbeat、断线指数退避和 `resume_from` |
| State management | React Context（AppShell、UnifiedChat、Settings、CapabilityAccess）和页面局部状态；没有 Redux/Zustand |
| Reusable components | Sidebar、Button、ComingSoon、KnowledgePage、Settings 框架、统一 WS、认证/通知/主题/i18n |

原文档与代码不一致的部分已经更正：Stage B 的第八项是 Interview History，而不是 Memory/Profile；路由不再把 `/home` rewrite 为 Coach；专用 Interview Room 使用 InterviewSession 状态，不复制普通 Chat 页面。

## 统一产品模式

唯一入口是 `web/lib/product-surface.ts`：

```text
ProductMode
├── deeptutor        -> 原导航、原路由均可访问
└── interviewpilot   -> 八个 surface + feature allow-list + route policy
```

默认值是 `interviewpilot`。可用以下任一配置切回原产品：

```bash
DEEPTUTOR_PRODUCT_MODE=deeptutor
# 或 NEXT_PUBLIC_PRODUCT_MODE=deeptutor
```

也可在 `data/user/settings/system.json` 中配置：

```json
{
  "product_mode": "interviewpilot",
  "interviewpilot_features": {
    "mockInterview": true,
    "learningProgress": true
  }
}
```

Next.js 在构建时从上述运行设置生成统一公开配置。页面、Sidebar、Settings 与 route gate 不各自读取零散环境变量。

## InterviewPilot 一级路由

| Sidebar | Route | Stage B 状态 |
| --- | --- | --- |
| Dashboard | `/dashboard` | 已实现：Candidate Context 状态、活跃会话恢复、准备重点、近期面试 |
| Interview Coach | `/coach` | 清晰 Coming Soon；不暴露通用 capability picker |
| Mock Interview | `/interview/new` | 已实现 Technical、Project；System Design 只显示 Coming Soon |
| Resume & Target Job | `/materials` | 已实现上传/解析/修正/持久化 |
| Knowledge Base | `/knowledge` | 复用现有 KnowledgePage |
| Learning Progress | `/progress` | 已实现 CompetencyState loading/empty/error/evidence list |
| Interview History | `/interview/history` | 已实现恢复未完成会话与查看结果 |
| Settings | `/settings` | 复用框架，只显示 Appearance 与 Interview Voice |

面试房间和结果是二级路由：

- `/interview/[sessionId]`
- `/interview/[sessionId]/result`

根路由在 InterviewPilot 模式进入 `/dashboard`；在 DeepTutor 模式保持 `/home` 和旧 query 兼容行为。

## 隐藏的 DeepTutor 表面

InterviewPilot 模式从 Sidebar、Settings hub 和直接 route access 同时隐藏：

- `/home` 通用 Chat 与 Deep Solve、Deep Research、Quiz、Visualize、Math Animator picker
- `/co-writer/**`
- `/book`
- `/partners/**`
- `/agents`
- `/playground`
- `/space/**`（旧 Learning、Questions、Notebooks、Personas、Skills、Chat History）
- `/memory/**` 高级工作台
- Settings 中的 Network、LLM/Embedding/Search/Image/Video、Document Parsing、Tools、MCP、Capabilities、Agents 和高级 Memory

直接访问隐藏 route 会回到 `/dashboard?notice=surface-unavailable`。这是产品表面控制，不替代认证、对象权限或后端 Capability 授权。

所有旧文件仍在仓库中；`deeptutor` 模式下旧 Sidebar 和路由继续可访问。

## 删除策略

Stage B 不物理删除任何 DeepTutor 页面或 capability。只有在历史数据迁移完成、兼容模式不再需要、至少一个稳定版本不再创建旧数据、打包与测试无引用后，才另行评估删除。
