import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { createApp, h, nextTick, type Slots } from 'vue';

import ReleaseView from '../src/views/studio/releases.vue';

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock('@vben/common-ui', async () => ({ Page: (await import('./runtime-view-controls')).Page }));
vi.mock('ant-design-vue', async () => ({
  ...(await import('./runtime-view-controls')).controls,
  Modal: (props: { open: boolean; title: string }, { slots }: { slots: Slots }) =>
    props.open ? h('section', { role: 'dialog', 'aria-label': props.title }, [slots.default?.(), slots.footer?.()]) : null,
  Table: Object.assign(
    (props: { dataSource: object[] }, { slots }: { slots: Slots }) =>
      h('div', props.dataSource.flatMap((record) => slots.bodyCell?.({ column: { key: 'action' }, record }) || [])),
    { props: ['dataSource'], inheritAttrs: false },
  ),
}));
vi.mock('../src/api/request', async (importOriginal) => ({ ...(await importOriginal<object>()), api: request }));

let app: ReturnType<typeof createApp>;
let root: HTMLElement;

async function settled() {
  await new Promise<void>((resolve) => setImmediate(resolve));
  await nextTick();
}

async function click(label: string) {
  const button = Array.from(root.querySelectorAll('button')).find((item) => item.textContent?.trim() === label);
  expect(button, label).toBeDefined();
  expect(button?.disabled, label).toBe(false);
  button?.click();
  await settled();
}

function writes() {
  return request.mock.calls.filter(([path, options]) => path.endsWith('/publish') || options?.method === 'PUT');
}

beforeEach(async () => {
  request.mockReset().mockImplementation(async (path: string) => {
    if (path.endsWith('/working-copy')) return { payload: { draftId: path.split('/')[4], etag: 4 } };
    if (path.endsWith('/release-sets')) return { payload: { items: [
      { releaseSetId: 'active', releaseTag: '0.0.1' },
      { releaseSetId: 'history', releaseTag: '0.0.0', previouslyActive: true },
    ] } };
    if (path.endsWith('/current-release')) return { payload: { releaseSetId: 'active', pointerVersion: 2 } };
    if (path.endsWith('/diff')) return { payload: { activeReleaseSetId: 'active', members: [
      { packageKey: 'itsm', items: [{ elementId: 'one' }] },
    ] } };
    if (path.endsWith('/validate')) return { payload: { validationId: 'reviewed', blockPublish: false, items: [] } };
    if (path.endsWith('/publish')) return { payload: { releaseSetId: 'new-set' } };
    return { payload: { items: [] } };
  });
  app = createApp(ReleaseView);
  root = document.createElement('div');
  document.body.append(root);
  app.mount(root);
  await settled();
});

afterEach(() => {
  app.unmount();
  root.remove();
});

test('publishing without activation shows the reviewed tag and only writes after confirmation', async () => {
  await click('校验 Core + ITSM');
  await click('只发布，暂不上线');
  expect(writes()).toEqual([]);
  expect(root.querySelector('[role=dialog]')?.textContent).toContain('0.1.0');
  await click('取消');
  expect(writes()).toEqual([]);
  await click('只发布，暂不上线');
  await click('确认发布');
  expect(writes().map(([path]) => path)).toEqual(['/api/v1/release-sets/publish']);
});

test('keeps the frozen release pending when activation fails instead of republishing', async () => {
  const respond = request.getMockImplementation();
  request.mockImplementation(async (path: string, options?: { method?: string }) => {
    if (path.endsWith('/current-release') && options?.method === 'PUT') throw new Error('制品暂不可读');
    return respond?.(path, options);
  });
  await click('校验 Core + ITSM');
  await click('发布并上线');
  expect(writes()).toEqual([]);
  await click('确认发布');
  expect(writes().map(([path]) => path)).toEqual(['/api/v1/release-sets/publish', '/api/v1/runtime/current-release']);
  expect(root.textContent).toContain('已发布，待上线');
  expect(root.textContent).toContain('当前上线：0.0.1');
});

test('rolling back confirms the target and the observed current set before moving the pointer', async () => {
  await click('切回此版本');
  expect(writes()).toEqual([]);
  const details = root.querySelector('[role=dialog]')?.textContent;
  expect(details).toContain('0.0.1');
  expect(details).toContain('0.0.0');
  await click('确认切换');
  expect(writes()).toHaveLength(1);
  expect(JSON.parse(writes()[0]![1].body)).toEqual({ releaseSetId: 'history', expectedReleaseSetId: 'active' });
});
