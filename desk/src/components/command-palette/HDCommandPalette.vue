<template>
  <CommandPalette
    v-slot="{ active }"
    v-model:open="isOpen"
    :query="query"
    :filterable="false"
    :title="__('Command Palette')"
    @update:query="onQueryChange"
    @select="onSelect"
  >
    <div v-if="context" class="px-4.5 pt-3">
      <Badge size="sm" class="max-w-[30%]">
        <span class="shrink-0 text-ink-gray-7">{{ context.label }}</span>
        <span class="shrink-0 text-ink-gray-4">⋅</span>
        <span class="truncate text-ink-gray-5">{{
          context.title || __("Ticket")
        }}</span>
      </Badge>
    </div>

    <CommandPaletteInput
      :placeholder="placeholder"
      :aria-label="
        context
          ? __('Search commands for {0}', [context.label])
          : __('Search commands')
      "
      spellcheck="false"
      @keydown="onKeydown($event, active)"
    >
      <template #prefix>
        <Button
          v-if="stepLabel"
          variant="ghost"
          class="-ms-2 shrink-0"
          :label="stepLabel"
          :icon-right="LucideChevronRight"
          @mousedown.prevent
          @click="backToInput"
        />
        <LucideSearch class="size-4 shrink-0 text-ink-gray-6" />
      </template>
      <template v-if="isLoading" #suffix>
        <Spinner size="md" class="shrink-0 text-ink-gray-5" />
      </template>
    </CommandPaletteInput>

    <CommandPaletteList class="scroll-py-2">
      <CommandPaletteGroup
        v-for="(group, groupIndex) in groups"
        :key="`${depth}:${groupIndex}:${group.title}`"
        :label="group.title || undefined"
      >
        <CommandPaletteRow
          v-for="command in group.items"
          :key="`${group.title}:${command.id}`"
          :command="command"
        />
      </CommandPaletteGroup>
    </CommandPaletteList>

    <CommandPaletteEmpty>{{ emptyMessage }}</CommandPaletteEmpty>

    <CommandPaletteFooter class="justify-between text-xs">
      <div class="flex items-center gap-4">
        <div class="flex items-center gap-1">
          <ShortcutKey combo="ArrowDown" />
          <ShortcutKey combo="ArrowUp" />
          <span class="ms-1">{{ __("to navigate") }}</span>
        </div>
        <div class="flex items-center gap-1">
          <ShortcutKey combo="Enter" />
          <span class="ms-1">{{ __("to select") }}</span>
        </div>
        <div class="flex items-center gap-1">
          <ShortcutKey combo="Escape" />
          <span class="ms-1">{{ escapeLabel }}</span>
        </div>
      </div>
      <div class="flex items-center gap-1">
        <ShortcutKey combo="Mod+K" />
        <span class="ms-1">{{ __("to open") }}</span>
      </div>
    </CommandPaletteFooter>
  </CommandPalette>
</template>

<script setup lang="ts">
import ShortcutKey from "@helpdesk/shared/ShortcutKey.vue";
import { __ } from "@/translation";
import { Badge, Button, Spinner, useKeyboardShortcut } from "frappe-ui";
import {
  CommandPalette,
  CommandPaletteEmpty,
  CommandPaletteFooter,
  CommandPaletteGroup,
  CommandPaletteInput,
  CommandPaletteList,
  type CommandPaletteSelectEvent,
  type CommandPaletteValue,
} from "frappe-ui/experimental";
import { computed, watch } from "vue";

import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideSearch from "~icons/lucide/search";
import CommandPaletteRow from "./CommandPaletteRow.vue";
import type { Command } from "./paletteTypes";
import {
  back,
  breadcrumb,
  closePalette,
  context,
  depth,
  dismissContext,
  groups,
  isLoading,
  isOpen,
  onQueryChange,
  openPalette,
  query,
  resetPalette,
  run,
} from "./useCommandPalette";

const stepLabel = computed(() => (depth.value ? breadcrumb.value.at(-1) : ""));

const emptyMessage = computed(() => {
  if (isLoading.value) return "";
  if (query.value) return __('No results for "{0}"', query.value);
  if (stepLabel.value) return __("Nothing left in {0}", stepLabel.value);
  return __("No commands found");
});

const escapeLabel = computed(() => {
  if (query.value) return __("to clear");
  if (stepLabel.value) return __("to go back");
  return context.value ? __("to remove context") : __("to close");
});

const placeholder = computed(() =>
  stepLabel.value ? __("Search…") : __("Search tickets or type a command…")
);

function onSelect(
  value: CommandPaletteValue,
  event: CommandPaletteSelectEvent
) {
  // run() decides drill, toggle or close, so fui never closes.
  event.preventDefault();
  const command = value as Command;
  run(command);
}

function onKeydown(event: KeyboardEvent, active: CommandPaletteValue) {
  if (READLINE_KEYS[event.key] && isOnlyControl(event)) moveWithReadline(event);
  else if (event.key === "Escape") peelOnEscape(event);
  else if (event.key === "Backspace" && !query.value) peelOnBackspace(event);
  else if (event.key === "ArrowRight") drillIn(event, active as Command);
}

/** The button is gone after `back()`, so hand focus to the input or typing is lost. */
function backToInput(event: MouseEvent) {
  const input = (event.currentTarget as HTMLElement)
    .closest('[data-slot="command-palette-input"]')
    ?.querySelector("input");
  back();
  input?.focus();
}

// Ctrl+N/P are what readline-shaped hands reach for, and Raycast honours them.
const READLINE_KEYS: Record<string, string> = { n: "ArrowDown", p: "ArrowUp" };

function isOnlyControl(event: KeyboardEvent) {
  return event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey;
}

/** The listbox only reads arrow keys, so replay the press as one. */
function moveWithReadline(event: KeyboardEvent) {
  event.preventDefault();
  event.target?.dispatchEvent(
    new KeyboardEvent("keydown", {
      key: READLINE_KEYS[event.key],
      bubbles: true,
    })
  );
}

function peelOnEscape(event: KeyboardEvent) {
  if (!query.value && !depth.value && !context.value) return;
  event.preventDefault();
  event.stopPropagation();
  if (query.value) onQueryChange("");
  else if (depth.value) back();
  else dismissContext();
}

function peelOnBackspace(event: KeyboardEvent) {
  if (depth.value) back();
  else if (context.value) dismissContext();
  else return;
  event.preventDefault();
}

function drillIn(event: KeyboardEvent, command?: Command) {
  const input = event.target as HTMLInputElement;
  const modified =
    event.metaKey || event.ctrlKey || event.altKey || event.shiftKey;
  const caretAtEnd =
    input.selectionStart === input.selectionEnd &&
    input.selectionEnd === input.value.length;
  if (modified || !caretAtEnd || !command?.children) return;
  event.preventDefault();
  run(command);
}

// Reset on open: on close it revived the chip mid-fade.
watch(isOpen, (open) => {
  if (open) resetPalette();
});

// ProseMirror owns Mod-k; never open over another dialog.
useKeyboardShortcut({
  combo: "Mod+K",
  description: __("Open command palette"),
  group: __("General"),
  allowInInput: true,
  allowInDialog: true,
  enabled: () => {
    const focused = document.activeElement;
    if (focused?.closest?.(".ProseMirror")) return false;
    return isOpen.value || !focused?.closest?.('[role="dialog"]');
  },
  handler: () => (isOpen.value ? closePalette() : openPalette()),
});
</script>
