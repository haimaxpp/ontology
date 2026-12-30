/** @param {string | undefined} rawPort */
export function isolatedKernelProxy(rawPort) {
  const port = Number(rawPort);
  if (!Number.isInteger(port) || port < 1 || port > 65_535 || String(port) !== rawPort) {
    throw new Error('ONTOCORE_E2E_KERNEL_PORT must be a loopback fixture port (1–65535)');
  }
  const target = `http://127.0.0.1:${port}`;
  return { '/api': target, '/health': target, '/mcp': target };
}
