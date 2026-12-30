import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { createApp, h, nextTick, reactive } from 'vue';

import AuditView from '../src/views/gov/audit.vue';

const { request, useRoute } = vi.hoisted(() => ({ request: vi.fn(), useRoute: vi.fn() }));
vi.mock('vue-router', () => ({ useRoute }));
vi.mock('@vben/common-ui', async () => ({ Page: (await import('./runtime-view-controls')).Page }));
vi.mock('ant-design-vue', async () => {
  const { controls } = await import('./runtime-view-controls');
  return {
    ...controls,
    Select: (props: {
      'onUpdate:value'?: (value: string) => void;
      options: { label: string; value: string }[];
      value: string;
    }) => h('select', {
      value: props.value,
      onChange: (event: Event) => props['onUpdate:value']?.((event.target as HTMLSelectElement).value),
    }, props.options.map((option) => h('option', { value: option.value }, option.label))),
    Tabs: Object.assign(() => null, { TabPane: () => null }),
  };
});
vi.mock('../src/api/request', async (importOriginal) => ({ ...(await importOriginal<object>()), api: request }));

const route = reactive<{ path: string; query: Record<string, string> }>({ path: '/gov/audit', query: {} });
const create = () => createApp(AuditView);
let app: ReturnType<typeof create>;
let root: HTMLElement;

function outcomes() {
  return Array.from(root.querySelectorAll('option'), (option) => option.value);
}

function pick(value: string) {
  const select = root.querySelector('select')!;
  select.value = value;
  select.dispatchEvent(new Event('change'));
}

function lastRequest() {
  return new URL(request.mock.lastCall?.[0], 'http://localhost');
}

async function settled() {
  await new Promise<void>((resolve) => setImmediate(resolve));
  await nextTick();
}

beforeEach(() => {
  route.path = '/gov/audit';
  route.query = {};
  useRoute.mockReturnValue(route);
  request.mockReset().mockResolvedValue({ payload: { items: [] } });
  app = create();
  root = document.createElement('div');
  document.body.append(root);
});

afterEach(() => {
  app.unmount();
  root.remove();
});

test('filters actions and read evidence using their respective stored outcomes', async () => {
  app.mount(root);
  await settled();
  expect(outcomes()).toEqual(['preview_ok', 'in_flight', 'executed', 'rejected', 'unknown']);
  pick('executed');
  await settled();
  expect(lastRequest().searchParams.get('outcome')).toBe('executed');

  route.query = { tab: 'evidence' };
  await settled();
  expect(outcomes()).toEqual(['ok', 'listed', 'found', 'empty', 'partial', 'resolved', 'unresolved', 'failed']);
  expect(lastRequest().pathname).toBe('/api/v1/audit/evidence');
  expect(lastRequest().searchParams.has('outcome')).toBe(false);
});

test('opens an exact action trace without inheriting the cached result filter', async () => {
  app.mount(root);
  await settled();
  pick('rejected');
  await settled();
  expect(lastRequest().searchParams.get('outcome')).toBe('rejected');

  route.query = { tab: 'actions', traceId: 'confirmed-urge' };
  await settled();
  expect(lastRequest().pathname).toBe('/api/v1/audit/actions');
  expect(lastRequest().searchParams.get('traceId')).toBe('confirmed-urge');
  expect(lastRequest().searchParams.has('outcome')).toBe(false);
});
