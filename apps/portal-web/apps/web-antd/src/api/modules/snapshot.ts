export function snapshotQuery(mode: string, releaseSetId?: null | string): string {
  const query = new URLSearchParams({ mode });
  if (mode === 'release' && releaseSetId) query.set('releaseSetId', releaseSetId);
  return query.toString();
}
