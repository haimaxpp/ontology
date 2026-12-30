export const MAX_STRUCTURE_BYTES = 512 * 1024;

export function validateStructureJson(text: string): string {
  if (new TextEncoder().encode(text).length > MAX_STRUCTURE_BYTES) {
    throw new Error('结构 JSON 最多 512 KiB');
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error('请提供有效的结构 JSON');
  }
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    throw new Error('结构 JSON 必须是对象');
  }
  // Parse only to check shape. Re-serializing would round large integer literals.
  return text;
}
