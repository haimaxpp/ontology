export interface InstanceGraphPoint {
  id: string;
  typeId: string;
}

export interface InstanceGraphLink {
  from: string;
  linkTypeId: string;
  to: string;
}

const COLUMN_WIDTH = 240;
const ROW_HEIGHT = 80;
export const NODE_WIDTH = 168;

export function graphNodeKey({ id, typeId }: InstanceGraphPoint): string {
  return JSON.stringify([typeId, id]);
}

export function layoutInstanceGraph<T extends InstanceGraphPoint>(
  nodes: readonly T[],
  edges: readonly InstanceGraphLink[],
) {
  const groupsById = Map.groupBy(nodes, (node) => node.id);
  const links = edges.flatMap((edge) => {
    const origins = groupsById.get(edge.from);
    const destinations = groupsById.get(edge.to);
    if (origins?.length !== 1 || destinations?.length !== 1) return [];
    return [{ ...edge, source: graphNodeKey(origins[0]!), target: graphNodeKey(destinations[0]!) }];
  });
  const { levels, columns } = placeColumns(nodes, links);
  const height = Math.max(1, ...[...columns.values()].map((column) => column.length)) * ROW_HEIGHT + 20;
  const positioned = nodes.map((node) => {
    const key = graphNodeKey(node);
    const level = levels.get(key) ?? 0;
    const column = columns.get(level) ?? [];
    return {
      ...node, key,
      x: (level + 0.5) * COLUMN_WIDTH,
      y: height / 2 + (column.indexOf(key) - (column.length - 1) / 2) * ROW_HEIGHT,
    };
  });
  const positions = new Map(positioned.map((node) => [node.key, node]));
  return {
    width: Math.max(1, columns.size) * COLUMN_WIDTH,
    height,
    nodes: positioned,
    edges: links.flatMap((edge) => {
      const source = positions.get(edge.source);
      const target = positions.get(edge.target);
      return source && target ? [{ ...edge, path: connectionPath(source, target) }] : [];
    }),
  };
}

function placeColumns(nodes: readonly InstanceGraphPoint[], links: readonly { source: string; target: string }[]) {
  const levels = new Map<string, number>();
  const columns = new Map<number, string[]>();
  const root = nodes[0];
  if (!root) return { levels, columns };
  const key = graphNodeKey(root);
  levels.set(key, 0);
  columns.set(0, [key]);
  const outgoing = Map.groupBy(links, (link) => link.source);
  for (let level = 0; columns.has(level); level += 1) {
    const next = [];
    for (const source of columns.get(level) ?? []) {
      for (const { target } of outgoing.get(source) ?? []) {
        if (levels.has(target)) continue;
        levels.set(target, level + 1);
        next.push(target);
      }
    }
    if (next.length) columns.set(level + 1, next);
  }
  const remaining = nodes.map(graphNodeKey).filter((nodeKey) => !levels.has(nodeKey));
  if (remaining.length) {
    const last = columns.size;
    columns.set(last, remaining);
    for (const nodeKey of remaining) levels.set(nodeKey, last);
  }
  return { levels, columns };
}

function connectionPath(source: { x: number; y: number }, target: { x: number; y: number }): string {
  const forward = source.x < target.x ? 1 : -1;
  const start = source.x + (NODE_WIDTH / 2) * forward;
  const end = target.x - (NODE_WIDTH / 2 + 4) * forward;
  const bend = source.x === target.x ? source.x - NODE_WIDTH / 2 - 24 : (start + end) / 2;
  if (source.x === target.x) {
    return `M${start},${source.y} C${bend},${source.y} ${bend},${target.y} ${start - 4},${target.y}`;
  }
  return `M${start},${source.y} C${bend},${source.y} ${bend},${target.y} ${end},${target.y}`;
}
