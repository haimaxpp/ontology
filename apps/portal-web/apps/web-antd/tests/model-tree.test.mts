import assert from 'node:assert/strict';
import { test } from 'node:test';

import { searchModelTree } from '../src/views/studio/model-tree.ts';

const definitions = {
  objectTypes: [{ elementId: 'type-1', label: '故障单', localName: 'Incident' }],
  properties: [
    { elementId: 'prop-1', ownerTypeId: 'type-1', label: '工单编号', localName: 'ticketNo' },
    { elementId: 'prop-2', ownerTypeId: 'absent', label: '孤立属性', localName: 'orphan' },
  ],
  linkTypes: [{ elementId: 'link-1', label: '指派给', localName: 'assignedTo' }],
};

test('finds named definitions by label or stable local name', () => {
  assert.deepEqual(searchModelTree(definitions, ' INCIDENT ').map((hit) => hit.elementId), ['type-1']);
  assert.deepEqual(searchModelTree(definitions, '指派').map((hit) => [hit.kind, hit.elementId]), [['link', 'link-1']]);
});

test('locates a property by owner and property ID without surfacing unrelated rows', () => {
  assert.deepEqual(searchModelTree(definitions, 'Incident.ticketNo').map((hit) => [hit.elementId, hit.propertyId]), [
    ['type-1', 'prop-1'],
  ]);
  assert.deepEqual(searchModelTree(definitions, '工单编号').map((hit) => hit.propertyId), ['prop-1']);
  assert.deepEqual(searchModelTree(definitions, '孤立属性'), []);
  assert.deepEqual(searchModelTree(definitions, '  '), []);
});
