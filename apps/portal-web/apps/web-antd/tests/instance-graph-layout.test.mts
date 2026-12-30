import assert from 'node:assert/strict';
import { test } from 'node:test';

import { layoutInstanceGraph } from '../src/views/service/instance-graph-layout.ts';

const nodes = [
  { id: 'GZ00000086', typeId: 'incident' },
  { id: '10002', typeId: 'employee' },
  { id: 'ORG-02', typeId: 'organization' },
];

const links = [
  { from: 'GZ00000086', linkTypeId: 'assignedTo', to: '10002' },
  { from: '10002', linkTypeId: 'worksIn', to: 'ORG-02' },
];

test('lays out a resolved path from its root and draws only supplied links', () => {
  const graph = layoutInstanceGraph(nodes, links);
  const [ticket, employee, organization] = graph.nodes;
  assert.ok(ticket.x < employee.x && employee.x < organization.x);
  assert.equal(graph.edges.length, 2);
  assert.deepEqual(graph.nodes.map(({ id }) => id), ['GZ00000086', '10002', 'ORG-02']);
});

test('ignores links with missing or ambiguous endpoints without inventing nodes', () => {
  const graph = layoutInstanceGraph(
    [...nodes, { id: '10002', typeId: 'other' }],
    [...links, { from: 'ORG-02', linkTypeId: 'another', to: 'missing' }],
  );
  assert.equal(graph.edges.length, 0);
  assert.equal(new Set(graph.nodes.map(({ key }) => key)).size, 4);
  assert.equal(graph.nodes.some(({ id }) => id === 'missing'), false);
});

test('keeps same-column connections and the empty state within a canvas', () => {
  const graph = layoutInstanceGraph(nodes, [
    ...links,
    { from: 'GZ00000086', linkTypeId: 'related', to: 'ORG-02' },
  ]);
  const [, employee, organization] = graph.nodes;
  assert.equal(employee.x, organization.x);
  assert.notEqual(employee.y, organization.y);
  assert.equal(graph.edges.length, 3);
  assert.ok(graph.edges.every(({ path }) => path.startsWith('M') && !path.includes('NaN')));
  const empty = layoutInstanceGraph([], []);
  assert.deepEqual(empty.nodes, []);
  assert.deepEqual(empty.edges, []);
  assert.ok(empty.width > 0 && empty.height > 0);
});
