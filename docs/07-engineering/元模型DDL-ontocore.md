# 元模型 DDL（PostgreSQL · ontocore）

状态：P1 详细设计，库名 `ontocore`（ADR-003）。以下是目标结构。当前迁移包括 [001 草稿迁移](../../apps/ontology-kernel/migrations/001_draft_model.sql)（§2.1、§2.2 的 ObjectType / Property / LinkType）、[002 变更迁移](../../apps/ontology-kernel/migrations/002_draft_changes.sql)（§2.4 的变更集/变更项、§2.6 的变更审计子集）、[003 本地身份迁移](../../apps/ontology-kernel/migrations/003_local_identity.sql)（`local_user`、包写授权与会话）和 [004 接口约束迁移](../../apps/ontology-kernel/migrations/004_interfaces_constraints.sql)（`interface_def`、`constraint_def` 与 Core 内置接口种子）；用本机隔离 PostgreSQL 16 验证。AI 候选、字段/场景绑定、联合验证、发布和相关外键仍是设计。结构化表是编辑、校验与发布登记的权威；OWL 由编译导出。字段与写事务见 [元模型形式化与草稿存储](./元模型形式化与草稿存储.md)，接口见 [P1 接口契约](./P1接口契约.md)。

## 0. 建库

```sql
CREATE DATABASE ontocore
  WITH ENCODING 'UTF8'
  LC_COLLATE 'en_US.UTF-8'
  LC_CTYPE 'en_US.UTF-8'
  TEMPLATE template0;
```

建库单独执行，locale 以部署环境为准。部署连接用约定的 `DATABASE_URL`；本机集成测试不使用它，见[内核测试说明](../../apps/ontology-kernel/README.md)。仓库迁移从 `migrations/001_draft_model.sql` 起，由 `psql` 执行、按版本记账；已有草稿库须先回填稳定标识和引用，不能对存量直接重建。

## 1. 扩展与约定

```sql
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END;
$$ LANGUAGE plpgsql;
```

业务实体默认 UUID，关联表使用复合键，流水可用 BIGSERIAL。接口 camelCase 与 SQL snake_case 一一映射。`element.id` 是 `elementId`，`element_revision.id` 是 `revisionId`。类型子表以 `revision_id` 接入公共修订；指向其他元素的字段使用 `elementId` 而非某个草稿行号。时间统一 `TIMESTAMPTZ`。

## 2. 结构化表

### 2.1 包、工作副本、稳定身份与版本头

```sql
CREATE TABLE package (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  space TEXT NOT NULL CHECK (space IN ('core','domain')),
  package_key TEXT NOT NULL UNIQUE CHECK (
    package_key ~ '^[a-z][a-z0-9_]{0,31}$' AND package_key NOT IN ('owl','rdfs','sh')
  ),
  namespace TEXT NOT NULL UNIQUE,
  label TEXT NOT NULL,
  maintainer_key TEXT NOT NULL,
  scope TEXT CHECK (scope IS NULL OR char_length(btrim(scope)) BETWEEN 1 AND 120),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at TIMESTAMPTZ,
  CHECK (namespace = 'https://omp.local/ontology/' || package_key || '#')
);

CREATE TABLE draft (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  package_id UUID NOT NULL REFERENCES package(id),
  based_on_release_id UUID,
  status TEXT NOT NULL CHECK (status IN
    ('editing','validating','publishable','publishing','released')),
  etag BIGINT NOT NULL DEFAULT 1 CHECK (etag > 0),
  layout_json JSONB NOT NULL DEFAULT '{}',
  settings_json JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (package_id, id)
);
CREATE INDEX draft_status_idx ON draft(package_id, status);
CREATE TRIGGER draft_updated BEFORE UPDATE ON draft
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER package_updated BEFORE UPDATE ON package
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE draft_import (
  draft_id UUID NOT NULL REFERENCES draft(id),
  imported_package_id UUID NOT NULL REFERENCES package(id),
  imported_draft_id UUID NOT NULL,
  PRIMARY KEY (draft_id, imported_package_id),
  FOREIGN KEY (imported_package_id, imported_draft_id) REFERENCES draft(package_id, id),
  CHECK (draft_id <> imported_draft_id)
);

CREATE TABLE element (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  package_id UUID NOT NULL REFERENCES package(id),
  kind TEXT NOT NULL CHECK (kind IN ('object_type','property','link_type','interface',
    'constraint','data_binding','function','action','business_rule','scenario',
    'projection_spec','knowledge_ref')),
  local_name TEXT NOT NULL CHECK (local_name ~ '^[A-Za-z][A-Za-z0-9_-]*$'),
  owner_type_id UUID,
  UNIQUE (package_id, id),
  FOREIGN KEY (package_id, owner_type_id) REFERENCES element(package_id, id),
  CHECK ((kind = 'property') = (owner_type_id IS NOT NULL))
);
CREATE UNIQUE INDEX element_name_idx ON element(package_id, local_name)
  WHERE owner_type_id IS NULL;
CREATE UNIQUE INDEX property_name_idx ON element(owner_type_id, local_name)
  WHERE owner_type_id IS NOT NULL;

CREATE TABLE element_revision (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  package_id UUID NOT NULL,
  draft_id UUID NOT NULL,
  element_id UUID NOT NULL,
  parent_revision_id UUID,
  label TEXT NOT NULL,
  definition TEXT,
  synonyms TEXT[] NOT NULL DEFAULT '{}',
  semantic_owner TEXT,
  tech_owner TEXT,
  source_ref JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at TIMESTAMPTZ,
  UNIQUE (element_id, id),
  UNIQUE (draft_id, element_id, id),
  FOREIGN KEY (package_id, draft_id) REFERENCES draft(package_id, id),
  FOREIGN KEY (package_id, element_id) REFERENCES element(package_id, id),
  FOREIGN KEY (element_id, parent_revision_id) REFERENCES element_revision(element_id, id)
);

CREATE TABLE draft_element (
  draft_id UUID NOT NULL,
  element_id UUID NOT NULL,
  revision_id UUID NOT NULL,
  PRIMARY KEY (draft_id, element_id),
  FOREIGN KEY (draft_id, element_id, revision_id)
    REFERENCES element_revision(draft_id, element_id, id)
);
```

`package_key`、`namespace`、元素归属与限定名一经分配不可重用或重命名。P1 `localName` 不可改，改 `label`、同义词保留 `elementId` 并生成新 `revisionId`；换技术名必须废弃、另建并迁移引用。非属性限定名为 `packageKey + localName`，属性为 `ownerTypeId + localName`，如 `Employee.name`、`Organization.name` 编译成不同 IRI。无独立名字的约束、绑定等由服务端分配包内唯一内部键。`imports[]` 由 `draft_import` 生成，不能读一份可变的全包 imports。指向哪个草稿由工作副本明确指定；校验时要求与本次成员一致。`draft_element` 是唯一修订头，查当前内容只取该头且 `deleted_at IS NULL`，不可按创建时间猜。每次编辑、撤销、fork 新增修订并复制相应子表，旧修订只读；软删写墓碑修订。`settings_json` 保存版本化的非秘密域配置（如 `similar.threshold`）。

`maintainer_key` 对应已登记的维护方，只用于归属与展示。`package.space` 区分 Core / Domain；场景由成员内 `element.kind='scenario'` 管理，不创建独立包。

### 2.2 类型、语义属性、对象解析、关系及其绑定

```sql
CREATE TABLE object_type (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  primary_key_prop_id UUID NOT NULL REFERENCES element(id),
  super_type_id UUID REFERENCES element(id),
  color_token TEXT,
  interfaces UUID[] NOT NULL DEFAULT '{}',
  access_mode TEXT NOT NULL CHECK (access_mode IN ('virtual','projection','hybrid')),
  deferred_reason TEXT
);

CREATE TABLE property (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  data_type TEXT NOT NULL CHECK (data_type IN
    ('string','integer','decimal','boolean','date','dateTime','enum')),
  required BOOLEAN NOT NULL DEFAULT false,
  enum_values JSONB,
  semantic_role TEXT,
  unit TEXT,
  sensitivity TEXT,
  deferred BOOLEAN NOT NULL DEFAULT false,
  deferred_reason TEXT,
  CHECK (NOT deferred OR nullif(btrim(deferred_reason),'') IS NOT NULL)
);

CREATE TABLE object_resolver (
  revision_id UUID PRIMARY KEY REFERENCES object_type(revision_id),
  exact_function_id UUID REFERENCES element(id),
  list_function_id UUID REFERENCES element(id),
  key_map JSONB NOT NULL DEFAULT '{}',
  filter_map JSONB NOT NULL DEFAULT '{}',
  page_map JSONB NOT NULL DEFAULT '{}',
  result_map JSONB NOT NULL DEFAULT '{}',
  CHECK (exact_function_id IS NOT NULL OR list_function_id IS NOT NULL)
);

CREATE TABLE link_type (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  source_type_id UUID NOT NULL REFERENCES element(id),
  target_type_id UUID NOT NULL REFERENCES element(id),
  cardinality TEXT NOT NULL CHECK (cardinality IN ('1:1','1:N','N:1','N:M')),
  directed BOOLEAN NOT NULL DEFAULT true,
  inverse_link_id UUID REFERENCES element(id),
  temporal_flag BOOLEAN NOT NULL DEFAULT false,
  deferred_reason TEXT
);

CREATE TABLE relation_binding (
  revision_id UUID PRIMARY KEY REFERENCES link_type(revision_id),
  direction TEXT NOT NULL CHECK (direction IN ('forward','reverse')),
  resolver_kind TEXT NOT NULL CHECK (resolver_kind IN ('key','function','projection')),
  source_key_id UUID NOT NULL REFERENCES element(id),
  target_key_id UUID NOT NULL REFERENCES element(id),
  function_id UUID REFERENCES element(id),
  param_map JSONB,
  result_key TEXT,
  projection_spec_id UUID REFERENCES element(id),
  projection_source_key TEXT,
  projection_target_key TEXT,
  max_age_seconds INT CHECK (max_age_seconds > 0),
  CHECK ((resolver_kind = 'function') = (function_id IS NOT NULL)),
  CHECK ((resolver_kind = 'projection') = (projection_spec_id IS NOT NULL)),
  CHECK (resolver_kind <> 'function' OR (param_map IS NOT NULL AND result_key IS NOT NULL)),
  CHECK (resolver_kind <> 'projection' OR (projection_source_key IS NOT NULL
    AND projection_target_key IS NOT NULL AND max_age_seconds IS NOT NULL))
);
CREATE INDEX link_target_idx ON link_type(target_type_id);
CREATE INDEX link_source_idx ON link_type(source_type_id);

CREATE TABLE interface_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  required_props JSONB NOT NULL DEFAULT '[]',
  required_links JSONB NOT NULL DEFAULT '[]',
  builtin BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE constraint_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  target_kind TEXT NOT NULL CHECK (target_kind IN ('object_type','property','link_type')),
  target_id UUID NOT NULL REFERENCES element(id),
  kind TEXT NOT NULL CHECK (kind IN ('shacl_shape','axiom','note')),
  payload JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE data_binding (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  target_kind TEXT NOT NULL CHECK (target_kind IN ('property','object_type')),
  target_id UUID NOT NULL REFERENCES element(id),
  mode TEXT NOT NULL CHECK (mode IN ('virtual','projection','hybrid')),
  system TEXT NOT NULL,
  path TEXT NOT NULL,
  freshness JSONB NOT NULL,
  deferred BOOLEAN NOT NULL DEFAULT false,
  deferred_reason TEXT,
  transform TEXT,
  projection_spec_id UUID REFERENCES element(id),
  CHECK (NOT deferred OR nullif(btrim(deferred_reason),'') IS NOT NULL)
);
```

`ObjectType.primaryKey` 由 `primary_key_prop_id → element.local_name` 投影；属性归属由 `element.owner_type_id` 读取。新增对象时先分配类型和主键属性的稳定 ID，再同事务写入修订。`object_resolver` 和 `relation_binding` 随对象或关系一起版本化；缺行仅表示未声明可执行能力，不代表默认支持。`resolver.kind` 对应 `resolver_kind`。`freshness` 记录实时读取或允许的最大滞后；混合模式逐属性解析。`key` 须指向目标业务键和可用精确读，`function` 仅限已登记只读 Function，`projection` 须有兼容规格、键和时效。确认及发布核对键所属类型、方向、基数、参数、结果、互斥字段和引用闭包，禁止姓名联接。详见 [映射与实例化](./映射与实例化设计.md)。

### 2.3 能力、命名业务规则、场景和知识

```sql
CREATE TABLE function_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  side_effect BOOLEAN NOT NULL DEFAULT false CHECK (NOT side_effect),
  timeout_ms INT NOT NULL DEFAULT 5000 CHECK (timeout_ms > 0),
  param_schema JSONB NOT NULL,
  result_schema JSONB NOT NULL,
  adapter TEXT NOT NULL,
  roles TEXT[] NOT NULL DEFAULT '{}',
  scope_policy JSONB NOT NULL DEFAULT '{}',
  bind_type_ids UUID[] NOT NULL DEFAULT '{}',
  rule_ids UUID[] NOT NULL DEFAULT '{}'
);

CREATE TABLE action_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  risk TEXT NOT NULL CHECK (risk IN ('L1','L2','L3')),
  roles TEXT[] NOT NULL DEFAULT '{}',
  scope_policy JSONB NOT NULL DEFAULT '{}',
  param_schema JSONB NOT NULL,
  result_schema JSONB NOT NULL,
  preconditions JSONB NOT NULL DEFAULT '[]',
  rule_ids UUID[] NOT NULL DEFAULT '{}',
  adapter TEXT NOT NULL,
  idempotent BOOLEAN NOT NULL DEFAULT true,
  confirm_required BOOLEAN NOT NULL DEFAULT true CHECK (confirm_required),
  bind_type_ids UUID[] NOT NULL DEFAULT '{}'
);

CREATE TABLE business_rule (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  evaluator TEXT NOT NULL,
  input_map JSONB NOT NULL,
  reason_code TEXT NOT NULL,
  evidence_fields TEXT[] NOT NULL DEFAULT '{}'
);

CREATE TABLE scenario (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  roles TEXT[] NOT NULL DEFAULT '{}',
  include_type_ids UUID[] NOT NULL DEFAULT '{}',
  include_property_ids UUID[] NOT NULL DEFAULT '{}',
  include_link_ids UUID[] NOT NULL DEFAULT '{}',
  include_function_ids UUID[] NOT NULL DEFAULT '{}',
  include_action_ids UUID[] NOT NULL DEFAULT '{}',
  include_rule_ids UUID[] NOT NULL DEFAULT '{}',
  include_knowledge_ref_ids UUID[] NOT NULL DEFAULT '{}',
  relation_paths JSONB NOT NULL DEFAULT '[]',
  evidence_requirements JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE projection_spec (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  object_type_id UUID NOT NULL REFERENCES element(id),
  source_system TEXT NOT NULL,
  source_adapter TEXT NOT NULL,
  filter_json JSONB NOT NULL,
  field_map JSONB NOT NULL,
  key_fields TEXT[] NOT NULL,
  text_fields TEXT[] NOT NULL DEFAULT '{}',
  payload_fields TEXT[] NOT NULL DEFAULT '{}',
  sync_cron TEXT NOT NULL DEFAULT '*/10 * * * *',
  on_delete TEXT NOT NULL DEFAULT 'withdrawn' CHECK (on_delete = 'withdrawn')
);

CREATE TABLE knowledge_ref (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  object_type_id UUID NOT NULL REFERENCES element(id),
  source_system TEXT NOT NULL,
  external_id TEXT NOT NULL,
  title TEXT NOT NULL,
  summary TEXT,
  projection_spec_id UUID REFERENCES element(id),
  roles TEXT[] NOT NULL DEFAULT '{}'
);
```

`name`（Function、Action、BusinessRule）、`scenarioKey`、`specKey` 都来自对应 `element.local_name`，包限定由 `package_id` 提供。目标种类、数组与 JSON 内引用不是单列外键能证明的：确认及发布必须遍历当前修订及 imports 闭包，查唯一有效的类型匹配目标。非墓碑修订恰有一个与 `kind` 匹配的主子表；同一草稿中绑定目标唯一。校验命名 evaluator、适配器白名单和 JSON Schema，禁止脚本。`roles` 列可保留为空，本期不作为发布门禁。

`business_rule.input_map` 逐项声明所需事实、类型、来源与时效，限定已登记的命名求值器；执行记录保留判定、原因、规则修订、事实来源与时间、证据及集合。关键事实不全不得放行写入。它不替代 SHACL。`scenario.relation_paths` 保存按序的关系 ID 与方向，逐跳校验端点连续且在显式白名单内；`evidence_requirements` 约束来源与证据字段。场景只做交集裁剪，不复制类型、不编排流程。P1 场景声明随成员修订，非独立在线包。

### 2.4 AI 候选、统一变更与逆向恢复

```sql
CREATE TABLE ai_candidate_batch (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  draft_id UUID NOT NULL REFERENCES draft(id),
  base_etag BIGINT NOT NULL,
  import_snapshot JSONB NOT NULL,
  actor_id TEXT NOT NULL,
  source_ref JSONB NOT NULL,
  goal TEXT CHECK (goal IS NULL OR char_length(btrim(goal)) BETWEEN 1 AND 160),
  status TEXT NOT NULL CHECK (status IN ('ready','failed')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ai_candidate (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id UUID NOT NULL REFERENCES ai_candidate_batch(id),
  kind TEXT NOT NULL CHECK (kind IN ('object_type','property','link_type','alias')),
  target_element_id UUID REFERENCES element(id),
  qualified_name TEXT,
  payload JSONB NOT NULL,
  confidence DOUBLE PRECISION CHECK (confidence BETWEEN 0 AND 1),
  source_span JSONB NOT NULL,
  depends_on_candidate_ids UUID[] NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','accepted','rejected','undone')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (target_element_id IS NOT NULL OR qualified_name IS NOT NULL)
);

CREATE TABLE change_set (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  draft_id UUID NOT NULL REFERENCES draft(id),
  source TEXT NOT NULL CHECK (source IN ('manual','import','ai','undo')),
  source_ref JSONB,
  base_etag BIGINT NOT NULL,
  applied_etag BIGINT,
  status TEXT NOT NULL CHECK (status IN ('preview','confirmed','cancelled')),
  operations JSONB NOT NULL,
  diff JSONB NOT NULL,
  conflicts JSONB NOT NULL DEFAULT '[]',
  impact JSONB NOT NULL DEFAULT '{}',
  before_draft JSONB,
  after_draft JSONB,
  undo_of UUID,
  actor_id TEXT NOT NULL,
  trace_id TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  confirmed_at TIMESTAMPTZ,
  UNIQUE (draft_id, id),
  UNIQUE (draft_id, applied_etag),
  FOREIGN KEY (draft_id, undo_of) REFERENCES change_set(draft_id, id),
  CHECK ((source = 'undo') = (undo_of IS NOT NULL)),
  CHECK ((status = 'confirmed') = (applied_etag IS NOT NULL)),
  CHECK (applied_etag = base_etag + 1)
);
CREATE UNIQUE INDEX change_undo_idx ON change_set(undo_of)
  WHERE status = 'confirmed' AND undo_of IS NOT NULL;

CREATE TABLE change_item (
  change_set_id UUID NOT NULL REFERENCES change_set(id),
  seq INT NOT NULL,
  element_id UUID NOT NULL REFERENCES element(id),
  candidate_id UUID REFERENCES ai_candidate(id),
  before_revision_id UUID,
  after_revision_id UUID NOT NULL,
  before_json JSONB,
  after_json JSONB NOT NULL,
  PRIMARY KEY (change_set_id, seq),
  FOREIGN KEY (element_id, before_revision_id) REFERENCES element_revision(element_id, id),
  FOREIGN KEY (element_id, after_revision_id) REFERENCES element_revision(element_id, id)
);
```

批次通过草稿确定目标包，冻结 `base_etag`、imports 快照、创建主体与最小来源引用；材料全文不进审计。候选的依赖 ID 必须同批且可解析，`existing/blocked/ready` 是核对结果（非持久审核态），前端不能以旧结果跳过复验。选中 ID 写入 `change_set.source_ref/operations`，同事务确认后才标记接受；撤销时将原批选中项标为 `undone` 并保留记录。

预览只落 `change_set`，`operations` 含基准修订、选择项、候选/导入来源，未创建的元素可先在预览中分配 UUID。确认后 `change_item` 固化实际前后像（含子表、绑定、引用，新增的前像为空，删除的后像为墓碑）；批次公共的 imports、配置、布局差异存 `before_draft/after_draft`。撤销另记 `undo_of`，按逆序恢复并生成新修订，而不是删除原批次或只改 `ai_candidate.status`。

### 2.5 联合检查、不可变发布集合及指针

```sql
CREATE TABLE validation_run (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  release_tag TEXT NOT NULL,
  policy_version TEXT NOT NULL,
  block_publish BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ,
  invalidated_at TIMESTAMPTZ,
  UNIQUE (id, release_tag)
);

CREATE TABLE validation_member (
  validation_id UUID NOT NULL REFERENCES validation_run(id),
  package_id UUID NOT NULL,
  draft_id UUID NOT NULL,
  etag BIGINT NOT NULL,
  snapshot_json JSONB NOT NULL,
  PRIMARY KEY (validation_id, package_id),
  UNIQUE (validation_id, package_id, draft_id, etag),
  FOREIGN KEY (package_id, draft_id) REFERENCES draft(package_id, id)
);
CREATE INDEX validation_draft_idx ON validation_member(draft_id, etag);

CREATE TABLE validation_item (
  validation_id UUID NOT NULL REFERENCES validation_run(id),
  check_key TEXT NOT NULL,
  required BOOLEAN NOT NULL,
  applicable BOOLEAN NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pass','warn','fail','skipped','na')),
  message TEXT NOT NULL DEFAULT '',
  findings JSONB NOT NULL DEFAULT '[]',
  PRIMARY KEY (validation_id, check_key),
  CHECK (status <> 'na' OR (NOT applicable AND btrim(message) <> ''))
);

CREATE TABLE publish_job (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  validation_id UUID NOT NULL REFERENCES validation_run(id),
  release_set_id UUID NOT NULL UNIQUE,
  plan_json JSONB NOT NULL,
  progress_json JSONB NOT NULL DEFAULT '{}',
  status TEXT NOT NULL CHECK (status IN ('publishing','failed','published')),
  last_error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (validation_id, release_set_id)
);
CREATE UNIQUE INDEX publish_job_active_idx ON publish_job(validation_id)
  WHERE status = 'publishing';

CREATE TABLE release (
  id UUID PRIMARY KEY,
  package_id UUID NOT NULL,
  version TEXT NOT NULL,
  draft_id UUID NOT NULL UNIQUE,
  etag BIGINT NOT NULL,
  validation_id UUID NOT NULL,
  artifact_uri TEXT NOT NULL UNIQUE,
  report_json JSONB NOT NULL,
  registry_json JSONB NOT NULL,
  manifest_json JSONB NOT NULL,
  manifest_sha256 TEXT NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (package_id, version),
  UNIQUE (package_id, id),
  UNIQUE (validation_id, package_id, id),
  FOREIGN KEY (validation_id, version) REFERENCES validation_run(id, release_tag),
  FOREIGN KEY (validation_id, package_id, draft_id, etag)
    REFERENCES validation_member(validation_id, package_id, draft_id, etag)
);
ALTER TABLE draft ADD CONSTRAINT draft_base_fk
  FOREIGN KEY (package_id, based_on_release_id) REFERENCES release(package_id, id);

CREATE TABLE release_set (
  id UUID PRIMARY KEY,
  release_tag TEXT NOT NULL,
  validation_id UUID NOT NULL UNIQUE,
  manifest_uri TEXT NOT NULL UNIQUE,
  manifest_sha256 TEXT NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
  manifest_json JSONB NOT NULL,
  comment TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (validation_id, id),
  FOREIGN KEY (validation_id, id) REFERENCES publish_job(validation_id, release_set_id),
  FOREIGN KEY (validation_id, release_tag) REFERENCES validation_run(id, release_tag)
);

CREATE TABLE release_set_member (
  release_set_id UUID NOT NULL,
  validation_id UUID NOT NULL,
  package_id UUID NOT NULL,
  release_id UUID NOT NULL,
  PRIMARY KEY (release_set_id, package_id),
  FOREIGN KEY (validation_id, release_set_id) REFERENCES release_set(validation_id, id),
  FOREIGN KEY (validation_id, package_id, release_id)
    REFERENCES release(validation_id, package_id, id)
);

CREATE TABLE runtime_pointer (
  label TEXT PRIMARY KEY CHECK (label = 'current'),
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  pointer_version BIGINT NOT NULL DEFAULT 1 CHECK (pointer_version > 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TRIGGER pointer_updated BEFORE UPDATE ON runtime_pointer
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
```

- `validation_member.etag` 是历史快照值，不外键到会变化的 `draft.etag`。`snapshot_json` 固定完整 `elementId → revisionId`、imports、配置与布局快照，发布逐项复核；任一输入或策略版本变化均重新联合检查。按策略生成完整检查集：适用必检仅 `pass` 放行，任何失败、必检缺项、`skipped` 或用 `warn` 代替通过均阻断。仅预定不适用项可有理由地 `na`，非法 `na` 写入前转换为带原因的 `fail`。`findings` 保留 `packageKey`、`elementId`、字段路径、原因及证据。
- `publish_job.plan_json` 固定成员、预分配 UUID、时间、版本和编译输入；`progress_json` 保存对象键及摘要。DB 登记事务比较成员集合与校验输入严格相等，P1 在线集合恰为 `core`、`itsm` 各一次，不含独立 Scenario 或 OA 包。复合外键约束同次校验、同标签、同包，不替代集合完备性检查。
- 已发布记录、成员与制品只读；冻结 `draft` 及其头、依赖、布局。只允许受控写事务修改工作副本；服务账号不持有已发布表及历史修订的 UPDATE/DELETE 权限。`runtime_pointer.current` 首次激活前无行，首次要求显式 `expectedReleaseSetId=null`。每次激活、失败重试或回退均重新校验整组登记、报告、依赖、制品和可加载性，再比较 `expectedReleaseSetId` 与预载时 `pointer_version`，同一事务切换、递增代次并审计。预检失败或并发冲突不改原指针，失败原因独立记审计，不覆写发布报告。

### 2.6 验证证据与治理审计

```sql
CREATE TABLE verification_run (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  revision_id UUID NOT NULL REFERENCES element_revision(id),
  release_set_id UUID REFERENCES release_set(id),
  dependency_snapshot JSONB NOT NULL,
  environment TEXT NOT NULL CHECK (environment IN ('sample','live')),
  passed BOOLEAN NOT NULL,
  evidence JSONB NOT NULL,
  trace_id TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (environment <> 'live' OR release_set_id IS NOT NULL)
);

CREATE TABLE governance_audit (
  id BIGSERIAL PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  actor_id TEXT NOT NULL,
  trace_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  draft_id UUID REFERENCES draft(id),
  change_set_id UUID REFERENCES change_set(id),
  validation_id UUID REFERENCES validation_run(id),
  publish_job_id UUID REFERENCES publish_job(id),
  previous_release_set_id UUID REFERENCES release_set(id),
  release_set_id UUID REFERENCES release_set(id),
  outcome TEXT NOT NULL,
  detail JSONB NOT NULL DEFAULT '{}'
);
```

`verification_run` 只追加。`defined` 为仅定义，`bound` 为绑定及两端契约检查通过；只有当前修订、依赖快照及环境匹配，执行结果符合预期且证据可复查时才展示 `verified`。`sample` 可针对草稿，保留草稿 ID、etag、修订及依赖；`live` 必须来自调用时的活动集合，核对修订属于该集合。两者分栏，stub 不算 live，不跨版本沿用。按具体能力和主体范围解释阻断，不用映射百分比判断。`governance_audit` 记录编辑、候选处理、撤销、校验、发布、切换、回退及失败；未登记的目标 ID 和失败原因放脱敏 `detail`，不用无效外键。

### 2.7 业务审计、确认与幂等

```sql
CREATE TABLE action_audit (
  id BIGSERIAL PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  trace_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  employee_code TEXT,
  roles TEXT[] NOT NULL,
  package_key TEXT NOT NULL,
  action_name TEXT NOT NULL,
  scenario_key TEXT,
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  params_digest TEXT,
  target_key TEXT,
  phase TEXT NOT NULL,
  outcome TEXT NOT NULL,
  adapter_ok BOOLEAN,
  client_key UUID,
  detail JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX action_audit_time_idx ON action_audit(created_at);

CREATE TABLE confirm_token (
  token_digest TEXT PRIMARY KEY,
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  pointer_version BIGINT NOT NULL,
  package_key TEXT NOT NULL,
  action_name TEXT NOT NULL,
  scenario_key TEXT,
  user_id TEXT NOT NULL,
  employee_code TEXT,
  target_key TEXT NOT NULL,
  client_key UUID NOT NULL,
  payload_digest TEXT NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ
);

CREATE TABLE action_idempotency (
  user_id TEXT NOT NULL,
  package_key TEXT NOT NULL,
  action_name TEXT NOT NULL,
  client_key UUID NOT NULL,
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  payload_digest TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('in_flight','succeeded','failed','unknown')),
  result JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, package_key, action_name, client_key)
);

CREATE TABLE urge_lease (
  operator_id TEXT NOT NULL,
  ticket_no TEXT NOT NULL,
  client_key UUID NOT NULL,
  until_at TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (operator_id, ticket_no)
);
```

- `confirmToken` 仅返回一次，库内只存摘要，默认 TTL 10 分钟。绑定 `userId`、有效人员编码、包限定动作、场景、目标、`clientKey`、规范参数摘要、`releaseSetId` 及指针代次。本人建单无单号时目标为本人 `employeeCode`。切换后返回 `release_changed`，切回旧集合也不恢复令牌。L1 不豁免。
- 先验证主体，再按幂等主键查记录，摘要覆盖上下文中的人员编码、场景、目标与规范化业务参数。同键异参拒绝，不覆盖、不泄露原结果；相符只返回原状态或允许的原结果。`release_set_id` 不参与唯一键，升级不让旧请求重复写。下游若只按全局 `clientKey` 去重，须额外保证键不跨主体复用。
- 新执行才重新校验 schema 和实时前置。短事务锁当前指针并核对代次、条件消费未使用且未过期令牌、占幂等键和必要的催办租约（同人同单 30 分钟）、记审计；任一步失败整体回滚。提交成功才调用写适配器一次。超时/断连或崩溃待核对按 `unknown` 处理，不自动重发。审计与幂等结果脱敏，不记录令牌或原始联系信息。

### 2.8 投影任务、索引及本地身份

```sql
CREATE TABLE projection_sync_job (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  spec_key TEXT NOT NULL,
  spec_revision_id UUID NOT NULL REFERENCES projection_spec(revision_id),
  environment TEXT NOT NULL CHECK (environment IN ('sample','live')),
  embedding_model TEXT NOT NULL,
  embedding_dimension INT NOT NULL CHECK (embedding_dimension > 0),
  status TEXT NOT NULL CHECK (status IN ('idle','running','success','failed')),
  checkpoint JSONB,
  last_error TEXT,
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ,
  UNIQUE (spec_revision_id, id)
);
CREATE UNIQUE INDEX projection_single_flight ON projection_sync_job(spec_key)
  WHERE status = 'running';

CREATE TABLE vector_doc (
  doc_id TEXT NOT NULL,
  spec_revision_id UUID NOT NULL,
  batch_id UUID NOT NULL,
  object_type TEXT NOT NULL,
  business_key TEXT NOT NULL,
  text TEXT NOT NULL,
  payload JSONB NOT NULL,
  withdrawn BOOLEAN NOT NULL DEFAULT false,
  embedding BYTEA,
  observed_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (batch_id, doc_id),
  FOREIGN KEY (spec_revision_id, batch_id) REFERENCES projection_sync_job(spec_revision_id, id)
);
CREATE INDEX vector_doc_type_idx ON vector_doc(object_type, withdrawn);

CREATE TABLE local_user (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  display_name TEXT NOT NULL,
  roles TEXT[] NOT NULL DEFAULT '{}',
  employee_code TEXT,
  external_subject TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
);
CREATE TABLE local_user_package (
  user_id UUID NOT NULL REFERENCES local_user(id),
  package_key TEXT NOT NULL,
  PRIMARY KEY (user_id, package_key)
);
CREATE TABLE local_session (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES local_user(id),
  token_hash TEXT NOT NULL UNIQUE,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

`batch_id` 即本次任务 ID。`embedding` 可外置，`payload` 只放允许字段或索引引用，`observed_at` 是取数时间，不因重建刷新。任务绑定集合、规格修订、环境、模型及维度；单规格单飞，在独立批次准备数据，成功状态与检查点原子提交后才可查询。失败保留上一兼容批次，但不得跨环境、读过期或已撤回记录。详见 [投影与索引](./投影与索引设计.md)。

`employee_code` 是可信身份属性，字符串与 ITSM 用户 ID 同码，仅允许可逆无损转换，不建身份对照表。`roles` 列本期不使用。有人员编码的登录账号可为本人建单。

### 2.8 目录快照（P1-20 · 迁移 011）

目录只存表列定义，不存业务行。完整快照不可变；采集失败或不完整时保留 `catalog_cursor.complete_snapshot_id` 指向的上次完整快照。列 ID 由 `tableId:columnName` 在该快照内生成，不把物理重命名当成稳定标识。`data_binding` 追加 `table_id/snapshot_id/column_id/column_name`，旧逻辑 `path` 绑定仍可读。

### 2.9 查询路由（P1-21 · 迁移 012）

`element.kind` 增加 `query_route`。`query_route_def` 挂在修订上：`scope=domain` 且 `object_type_id` 为空表示域默认，`scope=object` 必须指向对象类型。`channel` 仅为 `api` 或 `sql`。草稿确认后才写入；运行时只读已发布制品中的 `queryRoutes`，未登记时默认 `api`。

### 2.10 恢复预览（P1-22 · 迁移 013）

`restore_preview` 保存联合恢复预览：来源集合、发起人、两份工作稿 etag、恢复前 heads 与净差异。确认只改 Core/ITSM 草稿，不切换运行指针；撤销按预览前 heads 回写。

## 3. 种子数据（P1）

- `core`、`itsm` 各一份 `editing` 草稿，ITSM 的 `draft_import` 指向配对 Core 草稿；内置只读 Interface：Identifiable、HasLifecycle、HasOwner。
- 主数据只建 Organization（`orgCode`）、Employee（`employeeCode`），登记只读 get/list 解析器并按实际支持读法绑定、声明 `worksIn` 等关系。未承诺的实例能力可注明延后。
- ITSM 注册 Incident 及投影类型、两项规格 `itsm.closed_incident`、`itsm.knowledge`；四个只读 Function 和两个 Action 名见 [ITSM 适配器附录](./附录-ITSM适配器契约.md)。`create_incident` 为本人建单，服务端注入 `operatorId=employeeCode`，强制确认。本期不按角色裁剪。
- ITSM 成员内声明自助及运维场景、命名规则和所需证据；E1 用受控样例验证 `assignedTo → worksIn`，缺处理人编码不按姓名推断。未真实联调不生成 `live` 通过记录。

## 4. 乐观锁与写路径

所有草稿写入带 `If-Match: {etag}`，按固定包序加锁，核对状态和 etag。有效写连同变更集、修订头、联合报告失效和审计同事务提交；每个被改草稿 `etag + 1`，返回 `ETag`，冲突 `409 draft_conflict`。不得通过直接写子表绕过状态检查。联合校验、制品登记与激活的事务边界见 [治理发布与变更影响](./治理发布与变更影响.md)。
