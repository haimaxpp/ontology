# Embedding 与投影 Worker 细设

P1 设计目标，非同步或真实联调结果。与[投影与索引设计](./投影与索引设计.md)、[ITSM 适配器附录](./附录-ITSM适配器契约.md) 对照。

## 1. 模型配置

| 项 | 值 |
|---|---|
| Base URL | `EMBEDDING_BASE_URL`（与 LLM 同网关 `/v1`） |
| API Key | `EMBEDDING_API_KEY`，仅服务端安全注入 |
| Model | `qwen/qwen3.7-text-embedding` |
| 调用 | OpenAI 兼容 `POST /embeddings` |

建模助手另用 `LLM_MODEL=deepseek/deepseek-flash`。向量维度须联调核实，写入配置和批次元数据。逐批核对返回条数、顺序和维度，异常不公布；更换模型或维度先隔离全量重建。P1 用 `vector_doc` 表与旁路索引，性能不足可外置，查询契约不变。

## 2. 投影 Spec（P1 目标）

### 2.1 `itsm.closed_incident`

| 项 | 规则 |
|---|---|
| 过滤 | 故障单源状态 4（已解决）或 5（关闭）且 `closeNotes` 去空白后非空；不得只判规范 `closed`，否则会混入 6（取消） |
| 来源 | `number → ticketNo`、`shortDescription → title`、脱敏 `description → symptom`、`closeNotes → resolution`、`closeDate → closedAt`；保留源状态用于核验 |
| 文本拼接 | `title + "\n" + symptom + "\n" + resolution`，先移除联系方式、凭据和个人敏感信息 |
| payload | ticketNo、title、resolution 摘录、knowledgeId（若有）、closedAt |
| 变更 | 重开、取消、撤回或清空方案时撤下旧索引；增量不能只扫描仍满足过滤条件的记录 |

`closeNotes` 详情路径待真实联调，不可用超时提示 `message` 代替。进行中状态只实时读；精确单号绝不向量化。

### 2.2 `itsm.knowledge`

| 项 | 规则 |
|---|---|
| 来源 | 知识 ES 分页，`searchContent` 为空，按更新时间倒序 |
| 文本 | title + summary，仅已允许的有效摘要 |
| payload | knowledgeId、title、summary |
| 撤回 | 源撤回或删除 → `withdrawn=true`，检索与证据读取均排除 |

## 3. Worker 状态机

`idle → running → success / failed`。两规格默认每 10 分钟；登录用户可 `POST /api/v1/admin/sync/{specKey}` 手动触发，`GET /api/v1/admin/sync/{specKey}/status` 查状态。

1. 从已发布集合解析限定 `specKey`，固定 `releaseSetId`、规格 `revisionId`、环境、模型与批次 ID。正常调度仅面向当前集合；激活预检需要重建时按目标集合隔离准备，不提前对业务可见。用 DB 唯一约束保证单规格单飞，手工与定时互斥，不靠单进程锁。
2. 读取上一兼容成功批次的检查点；增量在隔离批次保留未变记录，按业务键幂等更新。删除事件或完整对账确认后才撤回，分页失败不可把缺页当删除。`sample`（含 stub）与 `live` 批次、检查点隔离。
3. 校验白名单、个体与文档一致性及索引可读性，再同事务记成功、完成时间与 checkpoint。失败记录脱敏原因和 `traceId`，不推进检查点；旧批次仅在范围、环境、规格、模型、时效仍满足且未撤回时可读。旧任务完成不得覆盖新集合的索引。

## 4. 检索管线

1. 请求固定 `releaseSetId`，核验 Scenario。完整单号走 `get_incident` 的精确读，失败也不改道。
2. 对非单号文本脱敏，按兼容模型 embed(query)；在允许的有效批次内做余弦召回，TopK 默认 5。若网关只返回向量则本地计算分数。
3. 排除撤回、超龄记录。相似故障逐条回读状态与 `closeNotes`，重开或方案为空则丢弃；知识按有效性核验，不要求有故障解决方案。按发布配置 `similar.threshold`（默认 0.75）标记 `aboveThreshold`，分低可展示但不当成已解决。
4. 附允许的单号或知识 ID、来源、时间、批次、环境、证据与 `traceId`。`search_ops` 返回知识和可回读关闭方案。本期不按角色裁剪。

## 5. 失败与降级

| 情况 | 行为 |
|---|---|
| Embedding 超时或返回异常 | 标明依赖不可用和具体原因，不能当作无匹配；不阻断独立的精确读和本人建单 |
| 同步失败或超龄 | 有兼容且足够新的成功批次才可继续用并说明时间，否则标检索或相应关系不可用；不以样例替代现场 |
| 回读异常、缺关联键或证据 | 丢弃无法核实的候选，整条详情接口未就绪时明确 `adapter_not_ready`；禁止补造答案、用姓名猜人或将无法解析当成空关系 |
| 真正无候选 | 返回空列表，不判定建单失败；是否建单由用户另行决定 |

## 6. 验收

- 以有方案、空方案、取消、重开、撤回和分页失败样例验证筛选及检查点；验证换模、切版及回退无跨批次混读。日志不含明文输入、口令或令牌。
- `sample` 和 `live` 分别记录命中与源证据。AQ-2、AQ-5 现场验收需真实可追溯单号或知识 ID，不能用 stub 通过。相似不写 `sameAs`；用户表示未解决也不自动写单，L1 仍须独立预览、明确确认、提交。
