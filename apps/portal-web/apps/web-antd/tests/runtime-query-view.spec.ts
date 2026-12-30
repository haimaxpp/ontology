import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { createApp, h, KeepAlive, nextTick, reactive, ref } from 'vue';

import QueryView from '../src/views/service/query.vue';

const { exact, loadTypes, preview, useRoute } = vi.hoisted(() => ({
  exact: vi.fn(), loadTypes: vi.fn(), preview: vi.fn(), useRoute: vi.fn(),
}));
vi.mock('vue-router', () => ({ useRoute, useRouter: () => ({ push: vi.fn() }) }));
vi.mock('@vben/common-ui', async () => ({ Page: (await import('./runtime-view-controls')).Page }));
vi.mock('ant-design-vue', async () => (await import('./runtime-view-controls')).controls);
vi.mock('../src/views/service/instance-graph.vue', () => ({ default: () => null }));
vi.mock('../src/api/modules/query', () => ({
  listInstances: vi.fn(),
  loadInstanceGraph: vi.fn(),
  loadRuntimeTypes: loadTypes,
  previewRuntimeRequest: preview,
  queryExact: exact,
}));

function catalog(releaseSetId = 'active-set', incidentChannel = 'api') {
  return {
    releaseSetId,
    items: ['Incident', 'Employee', 'Organization'].map((localName) => ({
      channel: localName === 'Incident' ? incidentChannel : 'api', label: localName, localName,
      packageKey: localName === 'Incident' ? 'itsm' : 'core',
      readModes: ['exact'], typeId: `${localName}-type`,
    })),
  };
}

const isQuery = ref(true);
const route = reactive({ path: '/service/query', query: {} });
const cacheNames = ref<string[]>([]);
const OtherPage = { render: () => h('p', '版本管理') };
const app = () => createApp({ render: () => h(KeepAlive, { include: cacheNames.value }, () => h(isQuery.value ? QueryView : OtherPage)) });
function showQuery(visible: boolean) {
  route.path = visible ? '/service/query' : '/studio/releases';
  isQuery.value = visible;
}
let mounted: ReturnType<typeof app>;
let root: HTMLElement;

function click(label: string) {
  const button = [...root.querySelectorAll('button')].find((item) => item.textContent?.trim() === label);
  expect(button, label).toBeDefined();
  button?.click();
}

function businessKey() {
  return root.querySelector<HTMLInputElement>('input[placeholder="完整业务键"]')?.value;
}

async function settled() {
  await new Promise<void>((resolve) => setImmediate(resolve));
  await nextTick();
}

function receipt(id: string, record: Record<string, string>) {
  return { data: { channel: 'api', found: true, id, record }, meta: { traceId: `trace-${id}` } };
}

beforeEach(async () => {
  showQuery(true);
  cacheNames.value = [];
  useRoute.mockReturnValue(route);
  loadTypes.mockReset().mockResolvedValue(catalog());
  preview.mockReset();
  exact.mockReset().mockResolvedValueOnce(receipt('GZ00000086', { assigneeCode: '10002', summary: '原工单' }));
  root = document.createElement('div');
  document.body.append(root);
  mounted = app();
  mounted.mount(root);
  await settled();
  click('查询');
  await settled();
  expect(root.textContent).toContain('原工单');
});

afterEach(() => {
  mounted.unmount();
  root.remove();
});

test('keeps the origin while the related read is pending and ignores the reply after manual selection', async () => {
  const response = Promise.withResolvers<ReturnType<typeof receipt>>();
  exact.mockReturnValueOnce(response.promise);
  click('处理人 10002');
  await settled();
  expect(businessKey()).toBe('GZ00000086');
  expect(root.textContent).toContain('原工单');
  expect(exact.mock.calls.at(-1)?.[0]).toMatchObject({ id: '10002', releaseSetId: 'active-set', type: 'Employee' });

  click('Organization · API');
  await settled();
  response.resolve(receipt('10002', { employeeCode: '响应已过期' }));
  await settled();
  expect(businessKey()).toBe('');
  expect(root.textContent).not.toContain('响应已过期');
});

test('moves the key and receipt together only after the related record is found', async () => {
  exact.mockResolvedValueOnce(receipt('10002', { employeeCode: '目标员工' }));
  click('处理人 10002');
  await settled();
  expect(businessKey()).toBe('10002');
  expect(root.textContent).toContain('目标员工');
  expect(root.textContent).toContain('trace-10002');
  expect(root.textContent).not.toContain('原工单');
});

test('keeps the source detail and shows the miss trace if the related record is absent', async () => {
  exact.mockResolvedValueOnce({ data: { found: false }, meta: { traceId: 'related-miss' } });
  click('处理人 10002');
  await settled();
  expect(businessKey()).toBe('GZ00000086');
  expect(root.textContent).toContain('原工单');
  expect(root.textContent).toContain('关联对象当前不可读或未找到');
  expect(root.textContent).toContain('related-miss');
});

test('rechecks the active catalog when returning to the cached view, discarding results only on a new set', async () => {
  // The tab-bar may enroll an already mounted page in KeepAlive after its first visit.
  cacheNames.value = ['query', 'ServiceQuery'];
  await settled();
  showQuery(false);
  await settled();
  loadTypes.mockResolvedValue(catalog('new-set', 'sql'));
  showQuery(true);
  await settled();
  expect(root.textContent).toContain('Incident · SQL');
  expect(root.textContent).toContain('new-set');
  expect(root.textContent).not.toContain('原工单');
  exact.mockResolvedValueOnce(receipt('GZ00000086', { summary: '新集合工单' }));
  click('查询');
  await settled();
  expect(exact.mock.calls.at(-1)?.[0]).toMatchObject({ releaseSetId: 'new-set' });
});

test('accepts a new search after switching objects and keeps its loading state when the old read settles', async () => {
  const previous = Promise.withResolvers<ReturnType<typeof receipt>>();
  const current = Promise.withResolvers<ReturnType<typeof receipt>>();
  exact.mockReturnValueOnce(previous.promise).mockReturnValueOnce(current.promise);
  click('样例 GZ00000087');
  await settled();
  click('Employee · API');
  await settled();
  click('样例 10002');
  await settled();
  expect(exact.mock.calls.at(-1)?.[0]).toMatchObject({ id: '10002', type: 'Employee' });
  previous.resolve(receipt('GZ00000087', { summary: '过期故障单' }));
  await settled();
  expect(root.textContent).toContain('正在查询当前上线集合');
  expect(root.textContent).not.toContain('过期故障单');
  current.resolve(receipt('10002', { summary: '当前员工' }));
  await settled();
  expect(root.textContent).toContain('当前员工');
  expect(root.textContent).not.toContain('正在查询当前上线集合');
});

test('does not change the input when a sample shortcut is unavailable during a read', async () => {
  const response = Promise.withResolvers<ReturnType<typeof receipt>>();
  exact.mockReturnValueOnce(response.promise);
  click('查询');
  await settled();
  click('样例 GZ00000087');
  await settled();
  expect(businessKey()).toBe('GZ00000086');
  response.resolve(receipt('GZ00000086', { summary: '当前工单' }));
  await settled();
});

test('can preview the new selection immediately without waiting for an invalidated preview', async () => {
  const previous = Promise.withResolvers<{ summary: string }>();
  preview.mockReturnValueOnce(previous.promise).mockResolvedValueOnce({ summary: '当前组织请求' });
  click('预览请求');
  click('Organization · API');
  await settled();
  click('预览请求');
  await settled();
  expect(root.textContent).toContain('当前组织请求');
  previous.resolve({ summary: '旧故障单请求' });
  await settled();
  expect(root.textContent).not.toContain('旧故障单请求');
});
