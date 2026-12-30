import { defineStore } from 'pinia';

import { snapshotQuery } from '#/api/modules/snapshot';
import { api } from '#/api/request';

export interface CanvasEdge {
  cardinality: string;
  id: string;
  label: string;
  localName: string;
  revisionId?: string;
  sourceTypeId: string;
  targetTypeId: string;
}

export interface LinkType {
  cardinality: string;
  elementId: string;
  label: string;
  localName: string;
  packageKey: string;
  revisionId: string;
  sourceTypeId: string;
  targetTypeId: string;
}

export interface CanvasNode {
  elementId?: string;
  id: string;
  label: string;
  localName: string;
  packageKey: string;
  position?: { x: number; y: number };
  primaryKey?: string;
  properties?: Array<{ dataType: string; name: string; required: boolean }>;
  propertiesPreview?: Array<{ dataType: string; name: string; required: boolean }>;
}

export interface ObjectType {
  accessMode?: string;
  definition?: string;
  synonyms?: string[];
  elementId: string;
  interfaces?: string[];
  label: string;
  localName: string;
  packageKey: string;
  primaryKey?: string;
  properties?: Array<{ dataType: string; name: string; required: boolean }>;
  revisionId?: string;
}

export interface SpaceItem {
  activeScenarios: Array<{ scenarioKey: string; summary?: null | string; title: string }>;
  counts: { linkTypes: number; objectTypes: number };
  draftId: string;
  imports?: string[];
  label: string;
  maintainerKey?: string;
  packageKey: string;
  releaseId?: null | string;
  releaseTag?: null | string;
  scope?: string;
  space: string;
}

interface DraftSnapshot {
  draftId: string;
  etag: number;
  mode: string;
  packageKey: string;
  releaseSetId?: string;
}

interface CanvasSnapshot extends DraftSnapshot {
  edges: CanvasEdge[];
  nodes: CanvasNode[];
}

interface WorkingCopy extends DraftSnapshot {
  constraints?: Array<{ elementId: string; label: string }>;
  interfaces?: Array<{ elementId: string; label?: string; localName: string }>;
  imports?: string[];
  layout?: { nodes?: Record<string, { x: number; y: number }> };
  linkTypes?: LinkType[];
  objectTypes: ObjectType[];
  properties?: Array<{
    dataType: string;
    elementId: string;
    label?: string;
    localName: string;
    ownerTypeId: string;
    required: boolean;
    revisionId?: string;
  }>;
}

interface ChangePreview {
  changeSetId: null | string;
  diff: unknown[];
  draftId: string;
  etag: number;
  source?: string;
}

export const useStudioStore = defineStore('studio', {
  state: () => ({
    canvas: null as CanvasSnapshot | null,
    viewVersion: 0,
    previewVersion: 0,
    error: '',
    loading: false,
    mode: 'draft',
    releaseSetId: null as null | string,
    packageKey: 'itsm',
    lastAppliedChangeSetId: null as null | string,
    lastAppliedDraftId: null as null | string,
    preview: null as ChangePreview | null,
    selection: null as null | { id: string; kind: 'link' | 'object' },
    spaces: [] as SpaceItem[],
    workingCopy: null as null | WorkingCopy,
  }),
  getters: {
    activeDraft(state) {
      const draft = state.workingCopy;
      if (state.loading || state.mode !== 'draft' || draft?.mode !== 'draft') return null;
      return draft.packageKey === state.packageKey ? draft : null;
    },
    visibleSpaces(state) {
      return state.mode === 'release'
        ? state.spaces.filter((item) => ['core', 'itsm'].includes(item.packageKey))
        : state.spaces;
    },
    canUndo(): boolean {
      return Boolean(this.lastAppliedChangeSetId && this.activeDraft?.draftId === this.lastAppliedDraftId);
    },
    importedObjects(state) {
      if (!state.canvas) return [];
      return state.canvas.nodes.filter((node) => node.packageKey !== state.packageKey);
    },
    readonlySelection(): boolean {
      const selected = this.selectedObject;
      return Boolean(selected && selected.packageKey && selected.packageKey !== this.packageKey);
    },
    selectedLink(state) {
      if (!state.selection || state.selection.kind !== 'link') return null;
      const fromCanvas = state.canvas?.edges.find((item) => item.id === state.selection?.id);
      const fromDraft = state.workingCopy?.linkTypes?.find((item) => item.elementId === state.selection?.id);
      if (!fromCanvas && !fromDraft) return null;
      return {
        cardinality: fromDraft?.cardinality || fromCanvas?.cardinality || '',
        id: state.selection.id,
        label: fromDraft?.label || fromCanvas?.label || '',
        localName: fromDraft?.localName || fromCanvas?.localName || '',
        revisionId: fromDraft?.revisionId || fromCanvas?.revisionId,
        sourceTypeId: fromDraft?.sourceTypeId || fromCanvas?.sourceTypeId || '',
        targetTypeId: fromDraft?.targetTypeId || fromCanvas?.targetTypeId || '',
      };
    },
    selectedObject(state): null | ObjectType {
      if (!state.selection || state.selection.kind !== 'object' || !state.workingCopy) return null;
      const owned = state.workingCopy.objectTypes.find((item) => item.elementId === state.selection?.id);
      if (owned) return owned;
      const node = state.canvas?.nodes.find((item) => item.id === state.selection?.id);
      if (!node) return null;
      return {
        ...node,
        elementId: node.elementId || node.id,
        properties: node.propertiesPreview || node.properties || [],
      };
    },
  },
  actions: {
    async loadSpaces() {
      this.spaces = (await api<{ items?: SpaceItem[] }>('/api/v1/spaces')).payload.items || [];
      if (!this.spaces.some((item) => item.packageKey === this.packageKey) && this.spaces[0]) {
        this.packageKey = this.spaces[0].packageKey;
      }
    },
    cancelPreview() {
      this.previewVersion += 1;
      this.preview = null;
    },
    async requestPreview(path: string, body: Record<string, unknown> | string) {
      const draft = this.activeDraft;
      if (!draft) throw new Error('请先打开可编辑的草稿');
      this.cancelPreview();
      const version = this.previewVersion;
      try {
        const { payload } = await api<ChangePreview>(path, {
          body: typeof body === 'string' ? body : JSON.stringify(body),
          headers: { 'If-Match': String(draft.etag) },
          method: 'POST',
        });
        if (version !== this.previewVersion || this.activeDraft !== draft) return;
        if (payload.draftId !== draft.draftId || payload.etag !== draft.etag) {
          throw new Error('草稿已变化，请刷新后重新预览');
        }
        if (!payload.changeSetId) throw new Error('没有需要确认的变更');
        this.preview = payload;
      } catch (error) {
        if (version === this.previewVersion && this.activeDraft === draft) throw error;
      }
    },
    async confirmPreview() {
      const draft = this.activeDraft;
      const preview = this.preview;
      if (!draft || !preview?.changeSetId || preview.draftId !== draft.draftId || preview.etag !== draft.etag) {
        return null;
      }
      const { changeSetId } = preview;
      const applied = (
        await api<Record<string, unknown>>(`/api/v1/changes/${changeSetId}/confirm`, {
          headers: { 'If-Match': String(preview.etag) },
          method: 'POST',
        })
      ).payload;
      if (this.activeDraft !== draft) return null;
      this.lastAppliedChangeSetId = changeSetId;
      this.lastAppliedDraftId = draft.draftId;
      await this.openPackage(draft.packageKey);
      return applied;
    },
    async openPackage(packageKey: string, mode?: string, releaseSetId?: null | string) {
      const nextMode = (mode ?? this.mode) === 'release' ? 'release' : 'draft';
      const requestedSet = releaseSetId === undefined ? this.releaseSetId : releaseSetId;
      const nextSet = nextMode === 'release' ? requestedSet : null;
      const query = snapshotQuery(nextMode, nextSet);
      const version = ++this.viewVersion;
      if (packageKey !== this.packageKey) {
        this.lastAppliedChangeSetId = null;
        this.lastAppliedDraftId = null;
        this.selection = null;
      }
      this.cancelPreview();
      this.packageKey = packageKey;
      this.mode = nextMode;
      this.releaseSetId = nextSet;
      this.loading = true;
      this.error = '';
      this.workingCopy = null;
      this.canvas = null;
      try {
        const [working, canvas] = await Promise.all([
          api<WorkingCopy>(`/api/v1/packages/${packageKey}/working-copy?${query}`),
          api<CanvasSnapshot>(`/api/v1/packages/${packageKey}/canvas?${query}`),
        ]);
        if (version !== this.viewVersion) return;
        if (working.payload.packageKey !== packageKey || canvas.payload.packageKey !== packageKey ||
          working.payload.mode !== nextMode || canvas.payload.mode !== nextMode ||
          working.payload.draftId !== canvas.payload.draftId || working.payload.etag !== canvas.payload.etag ||
          (nextMode === 'release' && (!working.payload.releaseSetId ||
            working.payload.releaseSetId !== canvas.payload.releaseSetId ||
            (nextSet !== null && working.payload.releaseSetId !== nextSet)))) {
          throw new Error('画布和模型版本不一致，请重新加载');
        }
        this.releaseSetId = working.payload.releaseSetId ?? null;
        this.workingCopy = working.payload;
        this.canvas = canvas.payload;
      } catch (error) {
        if (version !== this.viewVersion) return;
        this.error = error instanceof Error ? error.message : '读取草稿失败';
        throw error;
      } finally {
        if (version === this.viewVersion) this.loading = false;
      }
    },
    async previewCardinality(elementId: string, revisionId: string, cardinality: string) {
      const draft = this.activeDraft;
      if (!draft) throw new Error('尚未打开草稿');
      await this.requestPreview(
        `/api/v1/packages/${draft.packageKey}/drafts/${draft.draftId}/changes/preview`,
        {
          operations: [{
            baseRevisionId: revisionId,
            cardinality,
            elementId,
            kind: 'update_link_cardinality',
          }],
          source: 'manual',
        },
      );
    },
    async previewProperty(ownerTypeId: string, body: Record<string, unknown>) {
      await this.requestPreview(`/api/v1/object-types/${ownerTypeId}/properties`, body);
    },
    select(kind: 'link' | 'object', id?: string) {
      this.selection = id ? { id, kind } : null;
    },
    async openLocation(query: Record<string, unknown>) {
      if (!query.packageKey && !query.elementId && !query.mode && !query.releaseSetId) {
        await this.openPackage(this.packageKey);
        return;
      }
      const packageKey = typeof query.packageKey === 'string' ? query.packageKey : this.packageKey;
      const mode = query.mode === 'release' ? 'release' : 'draft';
      const setId = typeof query.releaseSetId === 'string' ? query.releaseSetId : null;
      const expectedVersion = this.viewVersion + 1;
      await this.openPackage(packageKey, mode, setId);
      if (this.viewVersion === expectedVersion) this.restoreSelection(query);
    },
    restoreSelection(query: { elementId?: unknown; kind?: unknown }) {
      const elementId = typeof query.elementId === 'string' ? query.elementId : undefined;
      this.select(query.kind === 'link' ? 'link' : 'object', elementId);
    },
    locationQuery() {
      return {
        elementId: this.selection?.id,
        kind: this.selection?.kind,
        mode: this.mode === 'release' ? 'release' : undefined,
        packageKey: this.packageKey,
        releaseSetId: this.releaseSetId ?? undefined,
      };
    },
    clearSessionState() {
      this.canvas = null;
      this.workingCopy = null;
      this.preview = null;
      this.selection = null;
      this.error = '';
      this.lastAppliedChangeSetId = null;
      this.lastAppliedDraftId = null;
      this.spaces = [];
      this.packageKey = 'itsm';
      this.mode = 'draft';
      this.releaseSetId = null;
    },
    async undoLast() {
      const draft = this.activeDraft;
      if (!this.canUndo || !draft) return;
      await api(`/api/v1/changes/${this.lastAppliedChangeSetId}/undo`, {
        headers: { 'If-Match': String(draft.etag) },
        method: 'POST',
      });
      if (this.activeDraft !== draft) return;
      this.lastAppliedChangeSetId = null;
      this.lastAppliedDraftId = null;
      await this.openPackage(draft.packageKey);
    },
  },
});
