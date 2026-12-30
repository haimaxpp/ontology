import { h } from 'vue';
import type { Slots, VNode } from 'vue';

function content(_: unknown, { slots }: { slots: Slots }): VNode[] | undefined {
  return slots.default?.();
}

export const Page = content;
export const controls = {
  Alert: (props: { message: string }, { slots }: { slots: Slots }) =>
    h('section', [props.message, slots.description?.()]),
  Button: (props: { disabled?: boolean; loading?: boolean }, { slots }: { slots: Slots }) =>
    h('button', { disabled: Boolean(props.disabled) || Boolean(props.loading) }, slots.default?.()),
  Card: content,
  Checkbox: () => null,
  Input: (
    props: { 'onUpdate:value'?: (value: string) => void; placeholder: string; value: string },
  ) => h('input', {
    placeholder: props.placeholder,
    value: props.value,
    onInput: (event: Event) => props['onUpdate:value']?.((event.target as HTMLInputElement).value),
  }),
  Select: () => null,
  Space: content,
  Table: () => null,
};
