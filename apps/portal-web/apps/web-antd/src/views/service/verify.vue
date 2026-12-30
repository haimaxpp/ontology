<script lang="ts" setup>
import { computed, onActivated, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Input, Select, Space } from 'ant-design-vue';

import { api, ApiError } from '#/api/request';
import { loadInstanceGraph, loadRuntimeTypes, queryExact, type RuntimeGraph } from '#/api/modules/query';
import { useAuthStore } from '#/store';

import type { ActionConfirmation, ActionRequest, InvokeResult } from './verification-action';

import { readActionPreview, readActionReceipt, verificationAuditTarget } from './verification-action';
import '../portal-page.css';

type Scenario = { packageKey?: string; scenarioKey: string; title: string };
type Capability = { name: string; packageKey: string };
type Catalog = {
  actions: Capability[];
  environment?: string;
  functions: Capability[];
  releaseSetId: string;
  releaseTag: null | string;
  scenarioKey: string;
  scenarios?: Scenario[];
};
type SpaceItem = { label: string; packageKey: string; releaseId?: null | string };

const RELEASE_CHANGED_MESSAGE = '活动集合已切换，请刷新后重新预览';
const router = useRouter();
const route = useRoute();
const error = ref('');
const spaces = ref<SpaceItem[]>([]);
const packageKey = ref(String(route.query.packageKey || 'itsm'));
const scenarioKey = ref(String(route.query.scenarioKey || 'itsm-ops-inquire'));
const capability = ref(String(route.query.capability || 'get_incident'));
const ticketNo = ref('GZ00000086');
const catalog = ref<Catalog | null>(null);
const result = ref<(InvokeResult & { actionTicketNo?: string }) | null>(null);
const evidence = ref<Record<string, unknown> | null>(null);
const readFailureTrace = ref('');
const graph = ref<RuntimeGraph | null>(null);
const confirmation = shallowRef<ActionConfirmation | null>(null);
const actionPhase = ref<'preview' | 'submit' | null>(null);
const running = ref(false);
const catalogLoading = ref(false);
let operationVersion = 0;
let catalogVersion = 0;
const auth = useAuthStore();
const employeeCode = ref('10002');
const orgCode = ref('ORG-02');
const createForm = reactive({ contact: '13800000000', description: '无法连接 VPN', title: 'VPN 故障' });
const similarText = ref('VPN 频繁掉线');
const actionParams = computed((): Record<string, string> => {
  if (capability.value === 'create_incident') return { ...createForm };
  return { ticketNo: ticketNo.value };
});
const canSubmitCreate = computed(() => Boolean(auth.session?.employeeCode));
const resultFields = computed(() => flattenRecord(result.value?.data));
const actionRefusal = computed(() => {
  if (result.value?.auditTab !== 'actions') return '';
  const prefix = result.value.actionTicketNo ? `${result.value.actionTicketNo}：` : '';
  switch (result.value.data.reason) {
    case 'incident_closed': return `${prefix}工单已关闭，不能催办。`;
    case 'incident_status_unknown': return `${prefix}工单状态未知，不能催办。`;
    case 'stale_precondition': return `${prefix}工单已不存在或状态已变化，本次确认已失效。请核对工单后重新预览。`;
    default: return '';
  }
});
const evidenceFields = computed(() => flattenRecord(evidence.value));
const auditTarget = computed(() => {
  const target = readFailureTrace.value
    ? { tab: 'evidence' as const, traceId: readFailureTrace.value }
    : verificationAuditTarget(result.value);
  if (target?.tab === 'actions' && !auth.session?.roles.some((role) => role === 'ont_engineer' || role === 'reviewer')) {
    return null;
  }
  return target;
});

function flattenRecord(value: Record<string, unknown> | null | undefined) {
  if (!value) return [] as Array<[string, string]>;
  const source = value.record && typeof value.record === 'object' && value.record
    ? { ...value, ...(value.record as Record<string, unknown>) }
    : value;
  return Object.entries(source)
    .filter(([key, item]) => key !== 'record' && (item === null || ['string', 'number', 'boolean'].includes(typeof item)))
    .map(([key, item]) => [key, String(item)] as [string, string]);
}

const liveSpaces = computed(() =>
  spaces.value.filter((item) => item.releaseId || ['core', 'itsm'].includes(item.packageKey)),
);
const scenarioOptions = computed(() =>
  (catalog.value?.scenarios || []).map((item) => ({ label: item.title || item.scenarioKey, value: item.scenarioKey })),
);
const domainActions = computed(() =>
  (catalog.value?.actions || []).filter((item) => item.packageKey === packageKey.value),
);
const capabilityOptions = computed(() => [
  ...(catalog.value?.functions || [])
    .filter((item) => item.packageKey === packageKey.value)
    .map((item) => ({ label: item.name, value: item.name })),
  ...domainActions.value.map((item) => ({ label: `${item.name} · 动作`, value: item.name })),
]);
const actionAvailable = computed(() => Boolean(
  auth.session && catalog.value?.releaseSetId && catalog.value.scenarioKey === scenarioKey.value
  && domainActions.value.some((item) => item.name === capability.value),
));
const canPreview = computed(() => actionAvailable.value && !actionPhase.value
  && (capability.value !== 'create_incident' || canSubmitCreate.value));
const catalogReady = computed(() => Boolean(catalog.value?.releaseSetId));

function clearPending() {
  operationVersion++;
  confirmation.value = null;
  result.value = null;
  evidence.value = null;
  readFailureTrace.value = '';
  graph.value = null;
}

function showReadFailure(caught: unknown, fallback: string) {
  const trace = caught instanceof ApiError ? caught.details.traceId : null;
  readFailureTrace.value = typeof trace === 'string' ? trace : '';
  error.value = caught instanceof ApiError ? caught.message : fallback;
}

async function loadSpaces() {
  const { payload } = await api<{ items: SpaceItem[] }>('/api/v1/spaces');
  spaces.value = payload.items || [];
  if (!liveSpaces.value.some((item) => item.packageKey === packageKey.value) && liveSpaces.value[0]) {
    packageKey.value = liveSpaces.value[0].packageKey;
  }
}

async function loadCatalog() {
  const version = ++catalogVersion;
  error.value = '';
  catalog.value = null;
  catalogLoading.value = true;
  try {
    const { payload } = await api<Catalog>(
      `/api/v1/mcp/catalog?scenarioKey=${encodeURIComponent(scenarioKey.value)}`,
    ).catch((caught: unknown) => {
      if (!(caught instanceof ApiError) || !['not_authorized', 'not_found'].includes(caught.code || '')) throw caught;
      return api<Catalog>('/api/v1/mcp/catalog');
    });
    if (version !== catalogVersion) return;
    if (payload.scenarioKey !== scenarioKey.value) {
      scenarioKey.value = payload.scenarioKey;
      return;
    }
    catalog.value = payload;
    const names = capabilityOptions.value.map((item) => item.value);
    const requested = String(route.query.capability || '');
    const preferred = packageKey.value === 'core'
      ? names.find((name) => name === 'get_employee' || name === 'get_organization')
      : names.find((name) => name === 'get_incident');
    if (requested && names.includes(requested)) capability.value = requested;
    else if (!names.includes(capability.value)) capability.value = preferred || names[0] || '';
  } catch (caught) {
    if (version === catalogVersion) error.value = caught instanceof ApiError ? caught.message : '读取当前集合失败';
  } finally {
    if (version === catalogVersion) catalogLoading.value = false;
  }
}

async function runExact(id = ticketNo.value, type = packageKey.value === 'core' ? 'Employee' : 'Incident') {
  if (running.value || !catalogReady.value) return;
  error.value = '';
  clearPending();
  if (type === 'Incident') ticketNo.value = id;
  const version = operationVersion;
  running.value = true;
  try {
    const payload = await queryExact({
      packageKey: type === 'Incident' ? 'itsm' : 'core',
      scenarioKey: scenarioKey.value,
      type,
      id,
    });
    if (version === operationVersion) result.value = payload;
  } catch (caught) {
    if (version === operationVersion) showReadFailure(caught, '只读查询失败');
  } finally {
    running.value = false;
  }
}

async function runEmployee() {
  await runExact(employeeCode.value, 'Employee');
}

async function runOrganization() {
  await runExact(orgCode.value, 'Organization');
}

async function runMasterGraph(type: 'Employee' | 'Organization', id: string) {
  if (running.value || !catalogReady.value) return;
  error.value = '';
  clearPending();
  const version = operationVersion;
  running.value = true;
  try {
    const types = await loadRuntimeTypes(scenarioKey.value, 'core');
    if (version !== operationVersion) return;
    const match = types.items.find((item) => item.localName === type);
    if (!match) throw new Error('当前集合没有该主数据对象');
    const payload = await loadInstanceGraph({
      packageKey: 'core',
      scenarioKey: scenarioKey.value,
      hops: 1,
      start: { typeId: match.typeId, id },
    });
    if (version !== operationVersion) return;
    graph.value = payload;
    result.value = {
      data: payload as unknown as Record<string, unknown>,
      meta: { traceId: String(payload.traceId || '') },
    };
  } catch (caught) {
    if (version === operationVersion) showReadFailure(caught, '图谱读取失败');
  } finally {
    running.value = false;
  }
}

async function runSimilar() {
  if (running.value) return;
  error.value = '';
  clearPending();
  const version = operationVersion;
  running.value = true;
  try {
    const { payload } = await api<InvokeResult>('/api/v1/runtime/functions/find_similar_resolutions/invoke', {
      method: 'POST',
      body: JSON.stringify({
        packageKey: 'itsm',
        scenarioKey: scenarioKey.value,
        params: { text: similarText.value },
      }),
    });
    if (version === operationVersion) result.value = payload;
  } catch (caught) {
    if (version === operationVersion) showReadFailure(caught, '相似历史读取失败');
  } finally {
    running.value = false;
  }
}

async function runMissing() {
  await runExact('GZ00000000');
}

async function runGraph(id: string) {
  if (running.value || !catalogReady.value) return;
  error.value = '';
  clearPending();
  ticketNo.value = id;
  const version = operationVersion;
  running.value = true;
  try {
    const types = await loadRuntimeTypes(scenarioKey.value, packageKey.value);
    if (version !== operationVersion) return;
    const incident = types.items.find((item) => item.localName === 'Incident');
    if (!incident) throw new Error('当前集合没有故障单对象');
    const payload = await loadInstanceGraph({
      packageKey: packageKey.value,
      scenarioKey: scenarioKey.value,
      hops: 2,
      start: { typeId: incident.typeId, id },
    });
    if (version !== operationVersion) return;
    graph.value = payload;
    result.value = {
      data: payload as unknown as Record<string, unknown>,
      meta: { traceId: String(payload.traceId || '') },
    };
  } catch (caught) {
    if (version === operationVersion) showReadFailure(caught, '图谱读取失败');
  } finally {
    running.value = false;
  }
}

function displayActionReceipt(receipt: InvokeResult, request: ActionRequest) {
  const actionTicketNo = request.body.params.ticketNo;
  result.value = actionTicketNo ? { ...receipt, actionTicketNo } : receipt;
}

async function previewAction() {
  const releaseSetId = catalog.value?.releaseSetId;
  if (!canPreview.value || !releaseSetId) return;
  error.value = '';
  clearPending();
  const version = operationVersion;
  actionPhase.value = 'preview';
  try {
    const request = {
      name: capability.value,
      body: {
        packageKey: packageKey.value,
        scenarioKey: scenarioKey.value,
        releaseSetId,
        clientKey: crypto.randomUUID(),
        params: actionParams.value,
      },
    };
    const payload = await sendAction(request, 'preview');
    if (version !== operationVersion) return;
    const parsed = readActionPreview(payload, request);
    confirmation.value = parsed.confirmation;
    displayActionReceipt(parsed.receipt, request);
    if (!parsed.confirmation && parsed.receipt.data.outcome === 'preview_ok') {
      error.value = '没有可用的确认凭据，请重新预览';
    }
  } catch (caught) {
    if (version === operationVersion) error.value = actionError(caught, '动作预览失败');
  } finally {
    actionPhase.value = null;
  }
}

async function sendAction(request: ActionRequest, phase: 'preview' | 'submit'): Promise<unknown> {
  const { payload } = await api<unknown>(`/api/v1/runtime/actions/${encodeURIComponent(request.name)}/${phase}`, {
    method: 'POST',
    body: JSON.stringify(request.body),
  });
  return payload;
}

function actionError(caught: unknown, fallback: string) {
  if (caught instanceof ApiError && caught.code === 'release_changed') return RELEASE_CHANGED_MESSAGE;
  return caught instanceof ApiError ? caught.message : fallback;
}

async function submitAction() {
  const request = confirmation.value;
  if (!request || !canPreview.value) return;
  error.value = '';
  clearPending();
  const version = operationVersion;
  actionPhase.value = 'submit';
  try {
    const payload = await sendAction(request, 'submit');
    if (version !== operationVersion) return;
    const receipt = readActionReceipt(payload);
    displayActionReceipt(receipt, request);
    if (receipt.data.reason === 'release_changed') error.value = RELEASE_CHANGED_MESSAGE;
    if (receipt.data.outcome === 'unknown') error.value = '提交结果未知，请先核查审计或业务结果，不要重复提交';
  } catch (caught) {
    if (version === operationVersion) error.value = actionError(caught, '未能读取提交结果，请先核查，不要重复提交');
  } finally {
    actionPhase.value = null;
  }
}

function openResultAudit() {
  if (auditTarget.value) void router.push({ path: '/gov/audit', query: auditTarget.value });
}

const hasEvidenceDetails = computed(() => !readFailureTrace.value && auditTarget.value?.tab === 'evidence');

async function loadEvidence() {
  const target = auditTarget.value;
  if (!hasEvidenceDetails.value || target?.tab !== 'evidence') return;
  const { traceId } = target;
  const version = operationVersion;
  error.value = '';
  try {
    const { payload } = await api<InvokeResult>(
      `/api/v1/runtime/evidence/${encodeURIComponent(traceId)}?scenarioKey=${encodeURIComponent(scenarioKey.value)}&packageKey=${encodeURIComponent(packageKey.value)}`,
    );
    if (version === operationVersion) evidence.value = payload.data;
  } catch (caught) {
    if (version === operationVersion) error.value = caught instanceof ApiError ? caught.message : '读取证据失败';
  }
}

watch(packageKey, () => {
  const requested = String(route.query.capability || '');
  capability.value = requested || (packageKey.value === 'core' ? 'get_employee' : 'get_incident');
});

watch(
  [packageKey, scenarioKey, capability, () => catalog.value?.releaseSetId, () => auth.session],
  clearPending,
  { flush: 'sync' },
);
watch(actionParams, () => {
  if (confirmation.value || actionPhase.value === 'preview') clearPending();
}, { flush: 'sync' });
watch([packageKey, scenarioKey, () => auth.session], () => {
  if (auth.session) void loadCatalog();
  else {
    catalogVersion++;
    catalog.value = null;
  }
}, { flush: 'sync' });
watch(
  () => [route.query.packageKey, route.query.scenarioKey, route.query.capability],
  ([nextPackage, nextScenario, nextCapability]) => {
    if (typeof nextPackage === 'string' && nextPackage) packageKey.value = nextPackage;
    if (typeof nextScenario === 'string' && nextScenario) scenarioKey.value = nextScenario;
    if (typeof nextCapability === 'string' && nextCapability) capability.value = nextCapability;
  },
);

onBeforeUnmount(() => {
  catalogVersion++;
  clearPending();
});

onMounted(async () => {
  try {
    await loadSpaces();
    await loadCatalog();
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '读取已上线业务域失败';
  }
});

let verificationReady = false;
onMounted(() => { verificationReady = true; });
onActivated(() => {
  if (verificationReady) void loadCatalog();
});
watch(() => route.path, (path) => {
  if (path === '/service/verify' && auth.session) void loadCatalog();
});
</script>

<template>
  <Page title="业务验证">
    <Alert v-if="error" :message="error" class="mb-4" show-icon type="error">
      <template v-if="readFailureTrace" #description>追踪号 {{ readFailureTrace }}</template>
    </Alert>
    <Card class="mb-4" title="当前运行范围">
      <p v-if="catalogLoading" class="portal-empty" role="status">正在读取当前上线集合…</p>
      <p v-if="!catalogLoading">集合 {{ catalog?.releaseSetId || '尚未激活' }} · 标签 {{ catalog?.releaseTag || '无' }}</p>
      <p>环境 {{ catalog?.environment || 'sample' }} · 场景 {{ catalog?.scenarioKey || scenarioKey }}</p>
      <p>当前登录人 {{ auth.session?.displayName || '未登录' }} · 人员编码 {{ auth.session?.employeeCode || '无' }}</p>
      <p>只验证已上线业务域。隔离草稿不出现在本页。样例检查不等于现场联调。</p>
    </Card>
    <Card class="mb-4" title="选择业务域与能力">
      <Space class="mb-4" wrap>
        <Select
          v-model:value="packageKey"
          :options="liveSpaces.map((item) => ({ label: `${item.label} · ${item.packageKey}`, value: item.packageKey }))"
          style="width: 220px"
        />
        <Select v-model:value="scenarioKey" :options="scenarioOptions" style="width: 220px" />
        <Select v-model:value="capability" :options="capabilityOptions" style="width: 220px" />
      </Space>
      <Space v-if="packageKey === 'core'" class="mb-4" wrap>
        <Input v-model:value="employeeCode" placeholder="员工编码" style="width: 140px" @press-enter="runEmployee" />
        <Button type="primary" :loading="running" :disabled="running || !catalogReady" @click="runEmployee">查询员工</Button>
        <Input v-model:value="orgCode" placeholder="组织编码" style="width: 140px" @press-enter="runOrganization" />
        <Button :loading="running" :disabled="running || !catalogReady" @click="runOrganization">查询组织</Button>
        <Button :loading="running" :disabled="running || !catalogReady" @click="runMasterGraph('Employee', employeeCode)">员工 1 跳</Button>
        <Button :loading="running" :disabled="running || !catalogReady" @click="runMasterGraph('Organization', orgCode)">组织 1 跳</Button>
      </Space>
      <Space v-else class="mb-4" wrap>
        <Input v-model:value="ticketNo" placeholder="完整单号" style="width: 180px" @press-enter="runExact()" />
        <Button type="primary" :loading="running" :disabled="running || !catalogReady" @click="runExact()">精确查询</Button>
        <Button :disabled="running || !catalogReady" @click="runExact('GZ00000086')">快捷：精确命中</Button>
        <Button :disabled="running || !catalogReady" @click="runMissing">快捷：不存在不降级</Button>
        <Button :disabled="running || !catalogReady" @click="runGraph('GZ00000086')">快捷：两跳</Button>
        <Button :disabled="running || !catalogReady" @click="runGraph('GZ00000087')">快捷：缺码停</Button>
      </Space>
      <Space v-if="capability === 'find_similar_resolutions'" class="mb-4" wrap>
        <Input v-model:value="similarText" placeholder="历史方案检索词" style="width: 220px" />
        <Button @click="runSimilar">查询相似历史</Button>
      </Space>
      <Space v-if="capability === 'create_incident'" class="mb-4" wrap>
        <Input v-model:value="createForm.title" placeholder="标题" style="width: 180px" />
        <Input v-model:value="createForm.description" placeholder="描述" style="width: 220px" />
        <Input v-model:value="createForm.contact" placeholder="联系方式" style="width: 160px" />
        <span>报障人 {{ auth.session?.displayName || '未登录' }} · {{ auth.session?.employeeCode || '无人员编码' }}</span>
      </Space>
      <Space v-if="capability === 'urge_incident'" class="mb-4" wrap>
        <Input v-model:value="ticketNo" placeholder="原单号" style="width: 180px" />
      </Space>
      <p v-if="capability === 'create_incident' && !canSubmitCreate" class="mb-3 text-slate-500">
        当前账号没有人员编码，不能提交本人报障。
      </p>
      <Space v-if="actionAvailable" class="mb-4">
        <Button :disabled="!canPreview" :loading="actionPhase === 'preview'" @click="previewAction">预览动作</Button>
        <Button type="primary" :disabled="!confirmation || !canPreview" :loading="actionPhase === 'submit'" @click="submitAction">
          确认提交
        </Button>
      </Space>
      <Space class="mb-4">
        <Button :disabled="!hasEvidenceDetails" @click="loadEvidence">按追踪号取证据</Button>
        <Button :disabled="!auditTarget" @click="openResultAudit">查找此记录</Button>
      </Space>
      <p v-if="running" class="portal-empty" role="status">正在读取当前集合…</p>
      <p v-else-if="!result && !graph && !evidence && !confirmation && !error" class="portal-empty">
        选择能力后执行精确查询或预览动作。动作必须先预览再确认提交。
      </p>
      <p v-if="confirmation">待确认动作已生成。编辑参数或切换业务域、场景、能力或集合会作废本次确认。</p>
      <Alert v-if="actionRefusal" :message="actionRefusal" class="mb-4" show-icon type="warning" />
      <p v-if="result?.auditTab === 'actions' && result.meta.traceId" class="mt-2 break-words text-slate-500">
        请求追踪号 {{ result.meta.traceId }}
        <span v-if="result.meta.auditTraceId && result.meta.auditTraceId !== result.meta.traceId">
          · 原动作追踪号 {{ result.meta.auditTraceId }}
        </span>
      </p>
      <dl v-if="resultFields.length" class="mt-3 grid grid-cols-[minmax(6rem,auto)_1fr] gap-x-4 gap-y-2">
        <template v-for="[label, value] in resultFields" :key="`result-${label}`">
          <dt class="font-medium">{{ label }}</dt>
          <dd class="break-words">{{ value }}</dd>
        </template>
      </dl>
      <div v-if="graph" class="mt-3">
        <p v-for="node in graph.nodes" :key="node.id">{{ node.id }} · {{ node.channel }}</p>
        <p v-for="edge in graph.edges" :key="`${edge.from}-${edge.linkTypeId}-${edge.to}`">
          {{ edge.from }} → {{ edge.linkTypeId }} → {{ edge.to }}
        </p>
        <p v-for="(stop, index) in graph.stops" :key="index">{{ stop.code }} · {{ stop.fromId }} · {{ stop.message }}</p>
      </div>
      <dl v-if="evidenceFields.length" class="mt-3 grid grid-cols-[minmax(6rem,auto)_1fr] gap-x-4 gap-y-2">
        <template v-for="[label, value] in evidenceFields" :key="`evidence-${label}`">
          <dt class="font-medium">{{ label }}</dt>
          <dd class="break-words">{{ value }}</dd>
        </template>
      </dl>
    </Card>
  </Page>
</template>
