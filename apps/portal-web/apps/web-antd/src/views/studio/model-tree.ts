interface NamedDefinition {
  elementId: string;
  label?: string;
  localName: string;
}

interface ModelDefinitions {
  linkTypes?: readonly NamedDefinition[];
  objectTypes: readonly NamedDefinition[];
  properties?: readonly (NamedDefinition & { ownerTypeId: string })[];
}

export interface ModelSearchHit {
  elementId: string;
  key: string;
  kind: 'link' | 'object';
  label: string;
  propertyId?: string;
}

export function searchModelTree(model: ModelDefinitions, input: string): ModelSearchHit[] {
  const query = input.trim().toLowerCase();
  if (!query) return [];
  const matches = (...values: (string | undefined)[]) => values.some((value) => value?.toLowerCase().includes(query));
  const objects = new Map(model.objectTypes.map((item) => [item.elementId, item]));
  return [
    ...model.objectTypes
      .filter((item) => matches(item.label, item.localName))
      .map((item): ModelSearchHit => ({ key: item.elementId, elementId: item.elementId, kind: 'object', label: `对象 · ${item.label || item.localName}` })),
    ...(model.properties || []).flatMap((item): ModelSearchHit[] => {
      const owner = objects.get(item.ownerTypeId);
      const path = owner ? `${owner.localName}.${item.localName}` : '';
      if (!owner || !(matches(item.label, item.localName) || (query.includes('.') && path.toLowerCase().includes(query)))) return [];
      return [{
        key: item.elementId, elementId: owner.elementId, kind: 'object', propertyId: item.elementId,
        label: `属性 · ${owner.localName}.${item.localName}${item.label ? ` · ${item.label}` : ''}`,
      }];
    }),
    ...(model.linkTypes || [])
      .filter((item) => matches(item.label, item.localName))
      .map((item): ModelSearchHit => ({ key: item.elementId, elementId: item.elementId, kind: 'link', label: `关系 · ${item.label || item.localName}` })),
  ];
}
