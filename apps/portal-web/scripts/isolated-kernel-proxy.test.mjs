import assert from 'node:assert/strict';
import { test } from 'node:test';

import { isolatedKernelProxy } from './isolated-kernel-proxy.mjs';

test('routes all kernel endpoints to the fixture port on IPv4 loopback', () => {
  assert.deepEqual(isolatedKernelProxy('49152'), {
    '/api': 'http://127.0.0.1:49152',
    '/health': 'http://127.0.0.1:49152',
    '/mcp': 'http://127.0.0.1:49152',
  });
  assert.equal(isolatedKernelProxy('65535')['/api'], 'http://127.0.0.1:65535');
});

test('refuses missing, invalid and non-port fixture settings', () => {
  for (const invalid of [undefined, '', '0', '-1', '65536', '49152\n', '127.0.0.1:49152', 'http://localhost:49152']) {
    assert.throws(() => isolatedKernelProxy(invalid), /ONTOCORE_E2E_KERNEL_PORT/);
  }
});
