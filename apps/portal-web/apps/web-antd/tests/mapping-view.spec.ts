import type { Slots } from 'vue';

import type { MappingRow } from '../src/api/modules/mapping';

import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { createApp, h, nextTick, reactive } from 'vue';

import { ApiError } from '../src/api/request';
import MappingView from '../src/views/data/mapping.vue';

const { loadDrifts, loadMappings, previewMappingRequest, useRoute } = vi.hoisted(() => ({
  loadDrifts: vi.fn(),
  loadMappings: vi.fn(),
  previewMappingRequest: vi.fn(),
  useRoute: vi.fn(),
}));
vi.mock('vue-router', () => ({ useRoute, useRouter: () => ({ push: vi.fn() }) }));
vi.mock('@vben/common-ui', async () => ({ Page: (await import('./runtime-view-controls')).Page }));
vi.mock('ant-design-vue', async () => ({
  ...(await import('./runtime-view-controls')).controls,
  Alert: (props: { message: string; description?: string }) => h('section', `${props.message} ${props.description || ''}`),
  Table: Object.assign(
    ({ dataSource }: { dataSource?: MappingRow[] }, { slots }: { slots: Slots }) => h('div',
      dataSource?.map((record) => h('div', { 'data-test-row': record.typeId },
        slots.bodyCell?.({ column: { key: 'actions' }, record }))),
    ),
    { props: ['dataSource'] },
  ),
  Tabs: Object.assign(() => null, { TabPane: () => null }),
}));
vi.mock('../src/api/modules/mapping', () => ({
  loadMappings,
  previewMappingRequest,
  loadMappingConnections: async () => ({ items: [] }),
  loadMappingDrifts: loadDrifts,
  loadEvidence: async () => ({ items: [] }),
}));

const route = reactive<{ query: { tab?: string } }>({ query: {} });
const create = () => createApp(MappingView);
let app: ReturnType<typeof create>;
let root: HTMLElement;

function row(localName: string, packageKey = 'itsm'): MappingRow {
  return {
    boundCount: 1, domainChannel: 'api', draftChannel: 'api', draftId: `${packageKey}-draft`,
    etag: 2, imported: false, inheritance: 'domain', label: localName, liveChannel: 'api',
    localName, packageKey, pendingPublish: false, propertyCount: 1,
    qualifiedName: `${packageKey}:${localName}`, routeCategory: 'api', tables: [], typeId: localName,
  };
}

async function settled() {
  await new Promise<void>((resolve) => setImmediate(resolve));
  await nextTick();
}

function clickButton(text: string, scope: ParentNode = root) {
  const button = [...scope.querySelectorAll('button')].find((item) => item.textContent?.trim().startsWith(text));
  expect(button).toBeDefined();
  button!.click();
}

function previewOf(typeId: string) {
  const record = root.querySelector(`[data-test-row="${typeId}"]`);
  expect(record).not.toBeNull();
  clickButton('预览请求', record!);
}

beforeEach(async () => {
  route.query = {};
  useRoute.mockReturnValue(route);
  loadMappings.mockReset().mockImplementation(async ({ packageKey }: { packageKey?: string }) => ({
    items: [row('Incident'), row('ServiceCatalog'), row('Employee', 'core')]
      .filter((item) => !packageKey || item.packageKey === packageKey),
    releaseSetId: 'release',
  }));
  loadDrifts.mockReset().mockResolvedValue({ items: [] });
  previewMappingRequest.mockReset();
  root = document.createElement('div');
  document.body.append(root);
  app = create();
  app.mount(root);
  await settled();
});

afterEach(() => {
  app.unmount();
  root.remove();
});

test('does not let an older row preview replace the most recently chosen row', async () => {
  const previous = Promise.withResolvers<{ summary: string }>();
  previewMappingRequest.mockReturnValueOnce(previous.promise).mockResolvedValueOnce({ summary: '目录预览摘要' });
  previewOf('Incident');
  previewOf('ServiceCatalog');
  await settled();
  expect(root.textContent).toContain('目录预览摘要');
  expect(previewMappingRequest).toHaveBeenLastCalledWith(expect.objectContaining({ typeId: 'ServiceCatalog', etag: 2 }));
  previous.resolve({ summary: '不应出现的旧故障单摘要' });
  await settled();
  expect(root.textContent).toContain('目录预览摘要');
  expect(root.textContent).not.toContain('不应出现的旧故障单摘要');
});

test('drops the rendered preview when selecting another package and ignores late preview after leaving the tab', async () => {
  previewMappingRequest.mockResolvedValueOnce({ summary: '故障单旧预览' });
  previewOf('Incident');
  await settled();
  expect(root.textContent).toContain('故障单旧预览');
  clickButton('主数据 · core');
  await settled();
  expect(root.textContent).not.toContain('故障单旧预览');

  const oldEmployee = Promise.withResolvers<{ summary: string }>();
  previewMappingRequest.mockReturnValueOnce(oldEmployee.promise);
  previewOf('Employee');
  route.query = { tab: 'drifts' };
  await settled();
  oldEmployee.resolve({ summary: '切走之后返回的预览' });
  await settled();
  route.query = { tab: 'routes' };
  await settled();
  expect(root.textContent).not.toContain('切走之后返回的预览');
});

test('does not display or reactivate previous-filter rows when the selected filter cannot load', async () => {
  const pending = Promise.withResolvers<{ items: MappingRow[]; releaseSetId: string }>();
  loadMappings.mockReturnValueOnce(pending.promise);
  clickButton('中台 SQL');
  await settled();
  expect(root.querySelector('[data-test-row="Incident"]')).toBeNull();

  pending.reject(new ApiError('当前 SQL 清单无法读取', 503));
  await settled();
  expect(root.textContent).toContain('当前 SQL 清单无法读取');
  expect(root.querySelector('[data-test-row="Incident"]')).toBeNull();
  expect(previewMappingRequest).not.toHaveBeenCalled();

  clickButton('全部渠道');
  await settled();
  expect(root.querySelector('[data-test-row="Incident"]')).not.toBeNull();
});

test('clears a preview-specific error on tab change without clearing inventory errors', async () => {
  previewMappingRequest.mockRejectedValueOnce(new ApiError('草稿已变化，请重选', 409));
  previewOf('Incident');
  await settled();
  expect(root.textContent).toContain('草稿已变化，请重选');

  route.query = { tab: 'connections' };
  await settled();
  expect(root.textContent).not.toContain('草稿已变化，请重选');

  loadMappings.mockRejectedValueOnce(new ApiError('映射清单暂不可用', 503));
  clickButton('业务 API');
  await settled();
  route.query = { tab: 'drifts' };
  await settled();
  expect(root.textContent).toContain('映射清单暂不可用');
});

test('exposes the observed type change and a rename suggestion without treating either as a confirmed binding', async () => {
  loadDrifts.mockResolvedValueOnce({ items: [
    { kind: 'rename_candidate', tableId: 'itsm.ws_order_instance', columnName: 'assignment_to', candidateColumn: 'assignment_user_id', objectTypeId: 'Incident', objectLocalName: 'Incident', propertyName: 'assigneeCode', blockPublish: true },
    { kind: 'length_expanded', tableId: 'itsm.ws_order_instance', columnName: 'short_description', fromType: 'varchar(200)', toType: 'varchar(300)' },
  ] });
  clickButton('业务 API');
  route.query = { tab: 'drifts' };
  await settled();
  expect(root.textContent).toContain('itsm.ws_order_instance');
  expect(root.textContent).toContain('assignment_to → assignment_user_id');
  expect(root.textContent).toContain('疑似改名，未自动替换');
  expect(root.textContent).toContain('varchar(200) → varchar(300)');
});
