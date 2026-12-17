<template>
  <div
    class="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-4 text-center"
  >
    <!-- fades the chart behind it -->
    <div
      v-if="variant === 'overlay'"
      class="absolute inset-0 -z-10"
      :style="{
        backgroundImage:
          'radial-gradient(ellipse at center, var(--surface-base) 10%, color-mix(in srgb, var(--surface-base) 90%, transparent) 25%, transparent 70%)',
      }"
    />
    <div
      v-if="icon && variant === 'badge'"
      class="flex size-11 items-center justify-center rounded-full bg-surface-gray-2"
    >
      <component :is="icon" class="size-5 text-ink-gray-5" />
    </div>
    <component v-else-if="icon" :is="icon" class="size-10 text-ink-gray-4" />
    <div class="flex max-w-80 flex-col text-balance" :class="styles.text">
      <div :class="styles.title">
        {{ onClearFilters ? __("No matching records") : __(title) }}
      </div>
      <div v-if="descriptionText" :class="styles.description">
        {{ __(descriptionText) }}
      </div>
    </div>
    <div
      v-if="buttons.length"
      class="pointer-events-auto flex flex-wrap items-center justify-center gap-2"
      :class="styles.buttons"
    >
      <Button v-for="button in buttons" :key="button.label" v-bind="button" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { Button, type ButtonProps } from "frappe-ui";
import { type Component, computed } from "vue";
import { __ } from "./translation";

type EmptyStateButton = ButtonProps & { onClick?: () => void };

const props = defineProps<{
  title: string;
  icon?: Component;
  description?: string;
  onCreate?: () => void;
  documentationLink?: string;
  // pass only while filters are on: they, not missing records, emptied the list
  onClearFilters?: () => void;
  // replaces the default line while filters are on
  filteredDescription?: string;
  actions?: EmptyStateButton[];
  // badge: smaller, icon in a circle, for settings and side panels; overlay: over a chart
  variant?: "badge" | "overlay";
}>();

const STYLES = {
  default: {
    text: "mt-2 gap-1.5",
    title: "text-md font-medium text-ink-gray-8",
    description: "text-p-base text-ink-gray-6",
    buttons: "mt-4",
  },
  badge: {
    text: "mt-3 gap-1",
    title: "text-base-medium text-ink-gray-8",
    description: "text-p-sm text-ink-gray-5",
    buttons: "mt-3",
  },
  overlay: {
    text: "gap-1.5",
    title: "text-base font-medium text-ink-gray-8",
    description: "text-p-sm text-ink-gray-6",
    buttons: "mt-4",
  },
};

const styles = computed(() => STYLES[props.variant ?? "default"]);

const descriptionText = computed(() => {
  if (props.onClearFilters) {
    return (
      props.filteredDescription ??
      __("Change or clear the filters to see more.")
    );
  }
  if (props.description) return props.description;
  return props.onCreate ? __("Create one to get started.") : "";
});

const buttons = computed<EmptyStateButton[]>(() => {
  if (props.onClearFilters) {
    return [
      {
        label: __("Clear filters"),
        iconLeft: "lucide-x",
        onClick: props.onClearFilters,
      },
    ];
  }
  const shown = [...(props.actions ?? [])];
  if (props.onCreate) {
    shown.push({
      label: __("Create"),
      iconLeft: "lucide-plus",
      onClick: props.onCreate,
    });
  }
  if (props.documentationLink) {
    shown.push({
      label: __("Documentation"),
      iconLeft: "lucide-external-link",
      variant: "outline",
      href: props.documentationLink,
    });
  }
  return shown;
});
</script>
