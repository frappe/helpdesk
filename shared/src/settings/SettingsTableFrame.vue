<template>
  <div
    class="flex shrink-0 flex-col overflow-hidden rounded-5 border border-outline-gray-2 text-sm"
  >
    <p
      v-if="emptyText"
      class="my-1 flex min-h-11 items-center justify-center px-3 text-center text-p-base text-ink-gray-6 sm:min-h-10"
    >
      {{ emptyText }}
    </p>
    <List
      v-else
      :columns="columns.map((column) => column.width)"
      divider="none"
      class="[--list-gap:1rem] [--list-row-padding-x:1rem]"
    >
      <ListHeader
        class="h-9 border-b border-outline-gray-2 bg-surface-gray-2 text-ink-gray-6 [&_[data-slot=list-header-border]]:hidden"
      >
        <ListHeaderCell
          v-for="column in columns"
          :key="column.key"
          :class="column.class"
        >
          {{ column.label }}
        </ListHeaderCell>
      </ListHeader>
      <slot />
    </List>
  </div>
</template>

<script setup lang="ts">
import { List, ListHeader, ListHeaderCell } from "frappe-ui/list";
import type { SettingsTableColumn } from "./tableRows";

/** The border and header every settings table shares. */
defineProps<{ columns: SettingsTableColumn[]; emptyText?: string }>();
</script>
