import { createApp, h, KeepAlive, nextTick, reactive } from 'vue';

import { createPinia } from 'pinia';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';

import { useStudioStore } from '../src/store/studio';
import ModelView from '../src/views/studio/model.vue';

const { api, collect, getTable, listTables, preview, store } = vi.hoisted(() => ({
  api: vi.fn(), collect: vi.fn(), getTable: vi.fn(), listTables: vi.fn(), preview: vi.fn(), store: vi.fn(),
}));
const route = reactive({ path: '/studio/model', query: { tab: 'source' } });
vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ replace: vi.fn() }),
}));
vi.mock('@vben/common-ui', async () => ({ Page: (await import('./runtime-view-controls')).Page }));
vi.mock('ant-design-vue', async () => {
  const select = (props: { onChange?: (value: string) => void; options: { label: string; value: string }[]; placeholder: string; value: string }) => h(
    'select', {
      'aria-label': props.placeholder,
      value: props.value,
      onChange: (event: Event) => props.onChange?.((event.target as HTMLSelectElement).value),
    }, [h('option', { value: '' }, props.placeholder), ...props.options.map((item) => h('option', { value: item.value }, item.label))],
  );
  select.inheritAttrs = false;
  return { ...(await import('./runtime-view-controls')).controls, Select: select };
});
vi.mock('../src/store', () => ({ useStudioStore: store }));
vi.mock('../src/api/request', () => ({ api }));
const catalog = {
  items: [{ name: '物理故障表', snapshotId: 'catalog-s1', tableId: 'ticket-table' }],
  collectionStatus: 'complete', snapshotId: 'catalog-s1',
};

vi.mock('../src/api/modules/mapping', () => ({
  collectCatalog: collect,
  loadCatalogTable: getTable,
  loadCatalogTables: listTables,
  loadMappingDrifts: async () => ({ items: [{ kind: 'column_added', tableId: 'ticket-table', columnName: 'watch_list' }] }),
  loadMappings: async () => ({ items: [] }),
  loadObjectBindings: async () => ({ items: [], properties: [] }),
  previewMappingRequest: preview,
}));
vi.mock('../src/views/studio/ModelTree.vue', () => ({ default: () => null }));
vi.mock('../src/views/studio/StructureExchange.vue', () => ({ default: () => null }));
vi.mock('../src/views/studio/PackageInspector.vue', () => ({ default: () => null }));
vi.mock('../src/views/studio/SampleDrawer.vue', () => ({ default: () => null }));

const incident = { elementId: 'incident-type', label: '故障单', localName: 'Incident', packageKey: 'itsm' };
const ci = { elementId: 'ci-type', label: '配置项', localName: 'CI', packageKey: 'itsm' };
const employee = { elementId: 'employee-type', label: '员工', localName: 'Employee', packageKey: 'core' };
const draft = { draftId: 'draft', etag: 7, mode: 'draft', packageKey: 'itsm' };
const workbench = () => h('div', '概览');
const app = () => createApp({
  render: () => h(KeepAlive, null, () => route.path === '/studio/model' ? h(ModelView) : h(workbench)),
});
let studio: ReturnType<typeof useStudioStore>;
let mounted: ReturnType<typeof app>;
let root: HTMLElement;

async function settled() {
  await new Promise<void>((resolve) => setImmediate(resolve));
  await nextTick();
}

function changeObject() {
  studio.select('object', ci.elementId);
}

beforeEach(async () => {
  route.path = '/studio/model';
  studio = useStudioStore(createPinia());
  studio.$patch({
    canvas: { ...draft, edges: [], nodes: [{ ...employee, id: employee.elementId }] },
    selection: { id: incident.elementId, kind: 'object' },
    workingCopy: { ...draft, objectTypes: [incident, ci] },
  });
  vi.spyOn(studio, 'loadSpaces').mockResolvedValue(undefined);
  vi.spyOn(studio, 'openLocation').mockResolvedValue(undefined);
  store.mockReturnValue(studio);
  api.mockReset().mockResolvedValue({ payload: { items: [] } });
  getTable.mockReset().mockResolvedValue({ columns: [] });
  collect.mockReset();
  listTables.mockReset().mockResolvedValue(catalog);
  preview.mockReset();
  root = document.createElement('div');
  document.body.append(root);
  mounted = app();
  mounted.mount(root);
  await settled();
});

afterEach(() => {
  mounted.unmount();
  root.remove();
});

function selectTicketTable() {
  const table = root.querySelector<HTMLSelectElement>('select[aria-label="为此对象选表"]')!;
  table.value = 'ticket-table';
  table.dispatchEvent(new Event('change'));
}

function sourceButton(label: string): HTMLButtonElement {
  const button = findButton(label);
  if (!button) throw new Error(`Missing source button: ${label}`);
  return button;
}

function findButton(label: string): HTMLButtonElement | undefined {
  return [...root.querySelectorAll('button')].find((item) => item.textContent?.trim() === label);
}

function deferRouteChange() {
  const response = Promise.withResolvers<{ payload: { changeSetId: string; diff: string[]; draftId: string; etag: number } }>();
  api.mockImplementation(async (path: string) => path.endsWith('/changes/preview')
    ? response.promise
    : { payload: { items: [] } });
  return () => response.resolve({ payload: { changeSetId: 'incident-sql', diff: ['故障单改为 SQL'], draftId: draft.draftId, etag: draft.etag } });
}

test('reads back collection completed away from the cached model on return', async () => {
  const writing = Promise.withResolvers<void>();
  collect.mockReturnValueOnce(writing.promise);
  sourceButton('模拟采集失败').click();
  route.path = '/dashboard';
  await settled();
  listTables.mockResolvedValue({ ...catalog, collectionStatus: 'failed' });
  writing.resolve();
  await settled();
  expect(root.textContent).toContain('概览');

  route.path = '/studio/model';
  await settled();
  expect(root.textContent).toContain('采集状态 failed');
});

test('does not show an ITSM collection as pending in the Core catalog', async () => {
  const writing = Promise.withResolvers<void>();
  collect.mockReturnValueOnce(writing.promise);
  sourceButton('模拟采集失败').click();
  listTables.mockResolvedValue({ ...catalog, collectionStatus: 'uncollected' });
  studio.$patch({
    packageKey: 'core',
    selection: { id: employee.elementId, kind: 'object' },
    workingCopy: { ...draft, draftId: 'core-draft', packageKey: 'core', objectTypes: [employee] },
  });
  await settled();
  expect(root.textContent).toContain('采集状态 未采集');
  expect(sourceButton('重新检测').disabled).toBe(false);
  writing.resolve();
  await settled();
});

test('never offers confirmation for a late route change from another object', async () => {
  const resolve = deferRouteChange();
  sourceButton('预览改为中台 SQL').click();
  changeObject();
  await settled();
  resolve();
  await settled();
  expect(studio.preview).toBeNull();
  expect(findButton('确认入稿')).toBeUndefined();
});

test('a slow request preview cannot replace a later route-change caption', async () => {
  const previous = Promise.withResolvers<{ summary: string }>();
  preview.mockReturnValueOnce(previous.promise);
  const resolve = deferRouteChange();
  sourceButton('预览请求').click();
  sourceButton('预览改为中台 SQL').click();
  resolve();
  await settled();
  expect(root.textContent).toContain('确认后对象路由将改为「中台 SQL」');
  previous.resolve({ summary: '旧的请求预览' });
  await settled();
  expect(root.textContent).toContain('确认后对象路由将改为「中台 SQL」');
  expect(root.textContent).not.toContain('旧的请求预览');
});

test('imported objects do not offer draft request previews with the containing draft revision', async () => {
  studio.select('object', employee.elementId);
  await settled();
  expect(root.textContent).toContain('跨包引用');
  expect(findButton('预览请求')).toBeUndefined();
  expect(preview).not.toHaveBeenCalled();
});

test('does not present pending catalog readback as uncollected or allow overlapping collection', async () => {
  const writing = Promise.withResolvers<void>();
  const reading = Promise.withResolvers<typeof catalog>();
  collect.mockReturnValueOnce(writing.promise);
  listTables.mockReturnValueOnce(reading.promise);
  sourceButton('模拟采集失败').click();
  await settled();
  expect(root.textContent).toContain('正在采集目录');
  sourceButton('重新检测').click();
  expect(collect).toHaveBeenCalledTimes(1);

  writing.resolve();
  await settled();
  expect(root.textContent).toContain('正在采集目录');
  expect(root.textContent).not.toContain('未采集');
  reading.resolve({ ...catalog, collectionStatus: 'failed' });
  await settled();
  expect(root.textContent).toContain('采集状态 failed');
  expect(sourceButton('重新检测').disabled).toBe(false);
});

test('does not carry table-wide drift or its register action to an unrelated object', async () => {
  selectTicketTable();
  await settled();
  expect(root.textContent).toContain('登记为新属性');
  changeObject();
  await settled();
  expect(root.textContent).not.toContain('watch_list');
  expect(root.textContent).not.toContain('登记为新属性');
});

test('never populates the current physical column selector from an obsolete table read', async () => {
  const previous = Promise.withResolvers<{ columns: { columnId: string; dataType: string; name: string }[] }>();
  getTable.mockReturnValueOnce(previous.promise);
  selectTicketTable();
  await settled();
  changeObject();
  await settled();
  previous.resolve({ columns: [{ columnId: 'stale-column', dataType: 'bigint', name: 'assignment_to' }] });
  await settled();
  expect(root.textContent).not.toContain('assignment_to');
});

test('previews the exact draft revision and never shows its late receipt on another object', async () => {
  const previous = Promise.withResolvers<{ summary: string }>();
  preview.mockReturnValueOnce(previous.promise);
  [...root.querySelectorAll('button')].find((item) => item.textContent?.trim() === '预览请求')?.click();
  await settled();
  changeObject();
  await settled();
  previous.resolve({ summary: '过期的故障单预览' });
  await settled();
  expect(root.textContent).not.toContain('过期的故障单预览');
  expect(preview).toHaveBeenCalledWith({ draftId: 'draft', etag: 7, mode: 'exact', scope: 'draft', typeId: incident.elementId });
});
