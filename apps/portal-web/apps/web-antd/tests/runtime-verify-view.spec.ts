import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { createApp, nextTick, reactive } from 'vue';

import { ApiError } from '../src/api/request';
import VerifyView from '../src/views/service/verify.vue';

const { exact, request, push, routeQuery } = vi.hoisted(() => ({
  exact: vi.fn(),
  request: vi.fn(),
  push: vi.fn(),
  routeQuery: { capability: 'urge_incident', packageKey: 'itsm', scenarioKey: 'itsm-follow-up' },
}));
const route = reactive({ path: '/service/verify', query: routeQuery });
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push }) }));
vi.mock('@vben/common-ui', async () => ({ Page: (await import('./runtime-view-controls')).Page }));
vi.mock('ant-design-vue', async () => (await import('./runtime-view-controls')).controls);
vi.mock('../src/store', () => ({
  useAuthStore: () => ({ session: { displayName: '隔离样例', employeeCode: '10002', roles: ['reviewer'] } }),
}));
vi.mock('../src/api/request', async (importOriginal) => ({ ...(await importOriginal<object>()), api: request }));
vi.mock('../src/api/modules/query', () => ({ loadInstanceGraph: vi.fn(), loadRuntimeTypes: vi.fn(), queryExact: exact }));

const scope = { packageKey: 'itsm', releaseSetId: 'active-set', scenarioKey: 'itsm-follow-up' };
const previewPath = '/api/v1/runtime/actions/urge_incident/preview';
const submitPath = '/api/v1/runtime/actions/urge_incident/submit';
const previewPayload = {
  data: { outcome: 'preview_ok', confirmToken: 'synthetic-confirmation', impact: '样例动作' },
  meta: { ...scope, traceId: 'current-preview', auditTraceId: 'current-preview' },
};
const catalog = {
  ...scope,
  actions: [{ name: 'urge_incident', packageKey: 'itsm' }],
  functions: [],
  scenarios: [{ scenarioKey: scope.scenarioKey, title: '原单催办' }],
};
const create = () => createApp(VerifyView);
let app: ReturnType<typeof create>;
let root: HTMLElement;
let preview: () => Promise<unknown>;

function button(label: string): HTMLButtonElement {
  const found = [...root.querySelectorAll('button')].find((item) => item.textContent?.trim() === label);
  if (!found) throw new Error(`Missing button: ${label}`);
  return found;
}

async function settled() {
  await new Promise<void>((resolve) => setImmediate(resolve));
  await nextTick();
}

beforeEach(() => {
  push.mockReset();
  exact.mockReset();
  route.path = '/service/verify';
  routeQuery.scenarioKey = 'itsm-follow-up';
  preview = async () => ({ payload: previewPayload });
  request.mockReset().mockImplementation(async (path: string) => {
    if (path === '/api/v1/spaces') return { payload: { items: [{ packageKey: 'itsm', label: '运维' }] } };
    if (path === '/api/v1/mcp/catalog?scenarioKey=unavailable') throw new ApiError('当前场景不可用', 403, 'not_authorized');
    if (path.startsWith('/api/v1/mcp/catalog')) return { payload: catalog };
    if (path === previewPath) return preview();
    if (path === submitPath) return {
      payload: { data: { outcome: 'executed' }, meta: { traceId: 'request', auditTraceId: 'persisted-submit' } },
    };
    throw new Error(`Unexpected path: ${path}`);
  });
  root = document.createElement('div');
  document.body.append(root);
  app = create();
});

afterEach(() => {
  app.unmount();
  root.remove();
});

test('drops a late preview after edits, then submits the new nested confirmation exactly once', async () => {
  const deferred = Promise.withResolvers<{ payload: typeof previewPayload }>();
  preview = () => deferred.promise;
  app.mount(root);
  await settled();
  expect(button('确认提交').disabled).toBe(true);
  button('预览动作').click();
  const ticket = root.querySelector<HTMLInputElement>('input[placeholder="原单号"]')!;
  ticket.value = 'GZ00000087';
  ticket.dispatchEvent(new Event('input'));
  deferred.resolve({ payload: previewPayload });
  await settled();
  expect(button('确认提交').disabled).toBe(true);
  expect(root.textContent).not.toContain('样例动作');

  button('预览动作').click();
  await settled();
  expect(button('确认提交').disabled).toBe(false);
  expect(root.textContent).not.toContain('synthetic-confirmation');
  const previewRequest = JSON.parse(request.mock.calls.filter(([path]) => path === previewPath).at(-1)?.[1].body);
  expect(previewRequest).toMatchObject({ ...scope, params: { ticketNo: 'GZ00000087' } });
  const confirm = button('确认提交');
  confirm.click();
  confirm.click();
  await settled();
  const submissions = request.mock.calls.filter(([path]) => path === submitPath);
  expect(submissions).toHaveLength(1);
  expect(JSON.parse(submissions[0]?.[1].body)).toEqual({ ...previewRequest, confirmToken: 'synthetic-confirmation' });
  expect(button('确认提交').disabled).toBe(true);
  button('查找此记录').click();
  expect(push).toHaveBeenCalledWith({ path: '/gov/audit', query: { tab: 'actions', traceId: 'persisted-submit' } });
});

test('falls back to the server-visible catalog when the requested scenario is not available', async () => {
  routeQuery.scenarioKey = 'unavailable';
  app.mount(root);
  await settled();
  expect(request).toHaveBeenCalledWith('/api/v1/mcp/catalog');
  expect(button('预览动作').disabled).toBe(false);
  expect(button('确认提交').disabled).toBe(true);
});

test.each([
  ['incident_closed', '工单已关闭，不能催办。'],
  ['incident_status_unknown', '工单状态未知，不能催办。'],
])('explains a rejected urge preview without enabling confirmation (%s)', async (reason, explanation) => {
  preview = async () => ({
    payload: { data: { outcome: 'rejected', reason }, meta: { ...scope, auditTraceId: 'stopped-preview' } },
  });
  app.mount(root);
  await settled();
  const ticket = root.querySelector<HTMLInputElement>('input[placeholder="原单号"]')!;
  ticket.value = 'GZ00000021';
  ticket.dispatchEvent(new Event('input'));
  button('预览动作').click();
  await settled();
  ticket.value = 'GZ00000086';
  ticket.dispatchEvent(new Event('input'));
  await settled();
  expect(root.textContent).toContain(`GZ00000021：${explanation}`);
  expect(button('确认提交').disabled).toBe(true);
  button('查找此记录').click();
  expect(push).toHaveBeenCalledWith({ path: '/gov/audit', query: { tab: 'actions', traceId: 'stopped-preview' } });
});

test('revalidates the active release before allowing confirmation after returning to the page', async () => {
  app.mount(root);
  await settled();
  button('预览动作').click();
  await settled();
  expect(button('确认提交').disabled).toBe(false);
  route.path = '/gov/audit';
  await settled();
  request.mockImplementation(async (path: string) => {
    if (path === '/api/v1/spaces') return { payload: { items: [{ packageKey: 'itsm', label: '运维' }] } };
    if (path.startsWith('/api/v1/mcp/catalog')) return { payload: { ...catalog, releaseSetId: 'new-set' } };
    throw new Error(`Unexpected path: ${path}`);
  });
  route.path = '/service/verify';
  await settled();
  expect(root.textContent).toContain('new-set');
  expect(button('确认提交').disabled).toBe(true);
});

test('links a stopped read to evidence without turning it into a result or an action', async () => {
  exact.mockRejectedValueOnce(new ApiError('上线绑定已失效，未改走其他渠道', 409, 'catalog_stale', { traceId: 'blocked-read' }));
  app.mount(root);
  await settled();
  button('快捷：精确命中').click();
  await settled();

  expect(root.textContent).toContain('上线绑定已失效，未改走其他渠道');
  expect(root.textContent).toContain('blocked-read');
  expect(button('确认提交').disabled).toBe(true);
  expect(button('按追踪号取证据').disabled).toBe(true);
  expect(button('查找此记录').disabled).toBe(false);
  button('查找此记录').click();
  expect(push).toHaveBeenCalledWith({ path: '/gov/audit', query: { tab: 'evidence', traceId: 'blocked-read' } });

  exact.mockResolvedValueOnce({ data: { found: true, record: { summary: '当前读取' } }, meta: { traceId: 'next-read' } });
  button('快捷：精确命中').click();
  await settled();
  expect(root.textContent).not.toContain('blocked-read');
  expect(root.textContent).toContain('当前读取');
  button('查找此记录').click();
  expect(push).toHaveBeenLastCalledWith({ path: '/gov/audit', query: { tab: 'evidence', traceId: 'next-read' } });
});
