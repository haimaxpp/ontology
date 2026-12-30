# MinIO 发布物与制品规范

状态：P1 详细设计（ADR-003）。MinIO 保存不可变字节；PostgreSQL 登记哪些制品已发布、哪一组正在运行。关联 [治理发布与变更影响](./治理发布与变更影响.md)、[元模型 DDL](./元模型DDL-ontocore.md)。

## 1. 连接与边界

| 项 | 值 |
|---|---|
| endpoint | `MINIO_ENDPOINT` |
| access/secret | `.env` 或密钥服务注入，不进制品 |
| bucket | `ontocore-releases`（开发环境可设 `MINIO_AUTO_CREATE_BUCKET=true`） |

`Release` 是单包快照，`releaseId` 是 UUID，`version` 是包内版本号。`ReleaseSet` 是一组锁定成员，`releaseSetId` 是 UUID，`releaseTag` 是展示标签。按 [ADR-004](../05-adrs/ADR-004-可执行本体与联合版本.md)，P1 在线成员恰为 `core`、`itsm`，两个 `version` 均等于 `releaseTag`；不按标签拼包。Scenario 随成员封装，不另设第三个在线成员，也不打入 OA 离线样例。**唯一激活权威是 `runtime_pointer.current`（`label='current'` 的行）**，不写或读取第二份 `pointer.json`，不扫描目录推断最新版本。

## 2. 对象键

```text
releases/{packageKey}/{version}/{releaseId}/
  model.owl          # TBox；不含实时实例
  shapes.ttl         # SHACL
  registry.json      # 可执行声明，非代码
  report.json        # 本次联合校验报告（两包同一份快照）
  layout.json        # 可选；无则不列入 manifest
  manifest.json      # 包清单，最后写入该包
release-sets/{releaseSetId}/manifest.json   # 集合清单，所有包完成后写入
```

`release.artifact_uri` 例：`s3://ontocore-releases/releases/itsm/0.3.2/00000000-0000-4000-8000-000000000002/`。`release_set.manifest_uri` 指向集合清单对象。键只由服务端用已登记 `packageKey`、校验过的语义版本和 UUID 生成。新尝试分配独立包 UUID，未登记的旧尝试不阻挡同一有效校验重试。激活只回读该成员已登记且匹配的 URI；已发布的历史路径 `releases/{packageKey}/{version}/` 仍可读，不迁移、不覆盖，不靠目录搜索回退。禁止客户端指定路径或按清单任意跨桶取件。

## 3. 两级清单与校验链

### 3.1 包 `manifest.json`

```json
{
  "schemaVersion": 1,
  "releaseId": "00000000-0000-4000-8000-000000000002",
  "packageKey": "itsm",
  "version": "0.3.2",
  "draftId": "00000000-0000-4000-8000-000000000012",
  "etag": 7,
  "basedOnReleaseId": null,
  "revisions": [
    { "elementId": "00000000-0000-4000-8000-000000000101", "revisionId": "00000000-0000-4000-8000-000000000201" }
  ],
  "validationId": "00000000-0000-4000-8000-000000000020",
  "createdAt": "2026-12-19T08:00:00Z",
  "files": {
    "model.owl": { "sha256": "...", "bytes": 2180 },
    "shapes.ttl": { "sha256": "...", "bytes": 672 },
    "registry.json": { "sha256": "...", "bytes": 8240 },
    "report.json": { "sha256": "...", "bytes": 2704 },
    "layout.json": { "sha256": "...", "bytes": 320 }
  },
  "dependsOn": { "core": { "releaseId": "00000000-0000-4000-8000-000000000001", "version": "0.3.2" } }
}
```

- `revisions` 示例仅列一项；实际清单固定本包完整 `elementId → revisionId` 对照，与候选快照和冻结修订头逐一核对。每个稳定元素恰一条，墓碑不生成可执行项。P1 不改 `localName`，仅改显示名也要新修订；属性按 `ownerTypeId + localName` 限定。
- `basedOnReleaseId` 取固定校验输入中该草稿实际派生的单包基线，首版为 `null`，用于历史差异审阅而非运行依赖。不能从运行指针、发布时间或标签推断；`dependsOn` 仍只描述运行依赖。
- `dependsOn` 锁定直接 imports 的包版本和 ID；Core 为 `{}`。校验完整依赖闭包，不允许运行时改指最新 Core。
- `registry.json` 从同一组快照编译，含 `packageKey`、`releaseId`、`schemaVersion`，以 `elementId` 引用，保留 `revisionId`。收录对象与字段的来源、读法和新鲜度，只读 get/list 解析器，关系方向、基数与 `key/function/projection` 绑定，Function/Action、命名 BusinessRule 的事实映射与原因码，Scenario 的字段、路径、能力与证据限制，以及 ProjectionSpec、KnowledgeRef、策略和阈值。仅定义的关系不能进入可遍历集合。适配器和求值器仅登记逻辑名，不含代码、密钥、令牌、用户明细或候选数据。
- `report.json` 含 `validationId`、标签、`members[{packageKey,draftId,etag}]`、检查策略版本、分项 `items` 和 `blockPublish`。分项保留必检性、适用性、原因、元素定位和脱敏证据引用；标明 `sample` 或 `live`，不把 stub 计作现场验证。后续运行验证和激活成败另记，不修改发布报告。

### 3.2 集合 `manifest.json`

```json
{
  "schemaVersion": 1,
  "releaseSetId": "00000000-0000-4000-8000-000000000030",
  "releaseTag": "0.3.2",
  "validationId": "00000000-0000-4000-8000-000000000020",
  "createdAt": "2026-12-19T08:00:00Z",
  "members": [
    {
      "packageKey": "core", "releaseId": "00000000-0000-4000-8000-000000000001", "version": "0.3.2",
      "manifestUri": "s3://ontocore-releases/releases/core/0.3.2/00000000-0000-4000-8000-000000000001/manifest.json", "manifestSha256": "..."
    },
    {
      "packageKey": "itsm", "releaseId": "00000000-0000-4000-8000-000000000002", "version": "0.3.2",
      "manifestUri": "s3://ontocore-releases/releases/itsm/0.3.2/00000000-0000-4000-8000-000000000002/manifest.json", "manifestSha256": "..."
    }
  ]
}
```

摘要对实际上传字节算 SHA-256（`...` 代表 64 位小写十六进制，不是 MinIO ETag；草稿 `etag` 也与此无关）。清单不计算自身摘要：DB `release_set.manifest_sha256` → 集合清单 → 各 `manifestSha256`（与 `release.manifest_sha256` 一致）→ 文件摘要与字节数。DB 中 JSON 副本供查询，不重新序列化它来验签或代替对象。缺件、重名、未知格式、依赖或成员与 DB 不一致、摘要不符均拒绝加载。

## 4. 发布写入与失败恢复

1. 服务端按固定顺序锁两份草稿，核对 `validationId`、标签、成员、每个 `etag`、修订及依赖快照和检查策略；任一变化须重新联合校验。适用必检（含主数据的组织和员工）全部 `pass`，失败、必检缺项、跳过或以警告代替均阻断，只有预定不适用项可有理由地 `na`。预分配两份 `releaseId` 与一个 `releaseSetId`，在 `publish_job` 固定 ID、版本、时间与输入，两稿同事务标为 `publishing`。提交后再做 I/O，不持有长数据库事务。
2. 从锁定内容编译。上传每份文件、包清单、集合清单，使用只在键不存在时创建的条件写，回读校验。相同任务重入只能复用字节一致的对象；冲突绝不覆盖。保存可重试的制品摘要和任务进度。
3. 再次核对任务所有权、草稿状态、成员版本和校验快照。一个 DB 事务登记全部 `release`、`release_set`、`release_set_member`，冻结两稿为 `released`，完成任务并追加审计。**不改指针**；新工作副本从该组已冻结快照 fork。返回成功表示已发布，不表示已激活。
4. 编译、上传或登记失败：先按任务 ID 查提交结果，已提交则返回原集合；不确定时先对账，不能解锁后盲重发。确定未提交则记失败，报告仍有效回 `publishable`，已失效回 `editing`。对象存储与 DB 无分布式回滚，未登记对象始终不可加载。恢复任务须重新取得两稿并比对同一快照；不同内容改用新版本。孤儿由专用维护流程核对无已发布引用、无在途任务后再处理，不删除已登记版本。

## 5. 运行时加载与回退

- 激活单独提交 `releaseSetId + expectedReleaseSetId`（首次显式 `null`）。每次激活、失败重试和回退都重新验证整组登记、报告、依赖、文件摘要与可加载性，构建隔离的只读缓存，预检适配器及投影兼容性。检查通过才比较当前集合及预载时的指针代次，原子切换并审计。预检失败或并发冲突保留原指针并记录原因，重试不能沿用旧检查结论；需改变内容则须新一轮联合校验和发布。
- 启动和请求入口按 `current` 选定整组。缓存按 `releaseSetId` 隔离；一次请求不得混用两个集合。没有匹配的已验证副本时加载该组或明确不可用，不能回落到其它标签。可镜像到 `apps/ontology-kernel/releases/` 作冷备，但本地镜像不能激活版本。
- 回退复用完整加载及切换路径，选择旧 `releaseSetId`。不覆盖任何清单，不重写历史包，不据投影数据推断运行版本。

## 6. 权限与验收

发布服务仅能创建及校验目标前缀对象；运行服务只读；限制覆盖和删除，可配合桶版本控制与保留策略。门户不直连 MinIO，经 kernel API 鉴权下载报告。验收故障注入：第二包上传失败不生成半套可见发布；登记成功但激活失败可重试；篡改任一文件后整组拒载；回退后旧制品摘要不变。
