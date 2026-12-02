<template>
  <Dialog v-model:open="open" :title="__('Keyboard Shortcuts')" size="4xl">
    <template #default>
      <div class="w-full grid grid-cols-2 gap-10 py-1 shortcutsModal">
        <div
          v-for="group in shortcutGroups"
          :key="group.title"
          class="pb-4"
          :class="!group.hideBorder && 'border-b border-outline-gray-2'"
        >
          <h2 class="text-md-semibold text-ink-gray-9 mb-4">
            {{ group.title }}
          </h2>
          <ul class="space-y-2">
            <li
              v-for="(shortcut, index) in group.shortcuts"
              :key="index"
              class="flex items-start justify-between gap-4"
            >
              <div class="text-ink-gray-7 text-base flex-1">
                {{ shortcut.description }}
              </div>
              <KeyboardShortcut :combo="shortcut.combo" />
            </li>
          </ul>
        </div>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import KeyboardShortcut from "@helpdesk/shared/KeyboardShortcut.vue";
import { useShortcut } from "@helpdesk/shared/shortcuts";
import { Dialog } from "frappe-ui";
import { computed, onMounted } from "vue";
import { __ } from "@/translation";

const props = defineProps({
  modelValue: Boolean,
});
const emit = defineEmits(["update:modelValue"]);
const open = defineModel<boolean>();

interface Shortcut {
  combo: string;
  description: string;
}

interface ShortcutGroup {
  title: string;
  shortcuts: Shortcut[];
  hideBorder?: boolean;
}

const shortcutGroups = computed<ShortcutGroup[]>(() => [
  {
    title: __("General"),
    shortcuts: [
      { combo: "Mod+K", description: __("Open command palette") },
      { combo: "Mod+Comma", description: __("Open settings") },
      { combo: "Mod+Slash", description: __("Show keyboard shortcuts") },
      { combo: "Mod+H", description: __("Open help") },
    ],
  },
  {
    title: __("Ticket Management"),
    shortcuts: [
      { combo: "T", description: __("Change ticket type") },
      { combo: "P", description: __("Change priority") },
      { combo: "Shift+T", description: __("Change team") },
      { combo: "A", description: __("Assign ticket") },
      { combo: "S", description: __("Change status") },
      { combo: "G", description: __("Add tags") },
      { combo: "Mod+Period", description: __("Copy ticket id") },
      { combo: "Mod+Shift+Period", description: __("Copy ticket URL") },
    ],
  },
  {
    title: __("Communication"),
    shortcuts: [
      { combo: "R", description: __("Open reply box") },
      { combo: "C", description: __("Open comment box") },
      { combo: "E", description: __("Expand reply box") },
    ],
    hideBorder: true,
  },
  {
    title: __("Navigation"),
    shortcuts: [
      { combo: "Shift+Period", description: __("Next ticket") },
      { combo: "Shift+Comma", description: __("Previous ticket") },
    ],
    hideBorder: true,
  },
]);

onMounted(() => {
  useShortcut({ key: "/", meta: true }, () => {
    open.value = !open.value;
  });
});
</script>
<style>
/* Hack to remove focus ring from buttons in shortcuts modal */
.bg-surface-elevation-2:has(.shortcutsModal) button {
  @apply focus-visible:ring-0;
}
</style>
