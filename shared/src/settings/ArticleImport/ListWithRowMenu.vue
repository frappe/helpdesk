<template>
  <List
    :columns="columnWidths"
    class="-mx-2 [--list-gap:1rem] [--list-row-padding-x:0.5rem]"
  >
    <ListHeader>
      <ListHeaderCell v-for="column in columns" :key="column.key">
        {{ column.label }}
      </ListHeaderCell>
    </ListHeader>
    <ListRow
      v-for="row in rows"
      :key="row.name"
      class="min-h-12.5 rounded-4"
      :class="{ 'cursor-pointer hover:bg-surface-sidebar': isOpenable }"
    >
      <ListCell
        v-for="(column, index) in columns"
        :key="column.key"
        class="self-stretch"
        :tabindex="isRowFocusTarget(index) ? 0 : undefined"
        @click="open(row)"
        @keydown.enter="open(row)"
      >
        <slot :name="column.key" :row="row" />
      </ListCell>
      <ListCell>
        <Dropdown
          align="end"
          :options="options(row)"
          @update:open="onMenuToggle"
        >
          <Button
            variant="ghost"
            icon="lucide-more-horizontal"
            :label="__('Options')"
          />
        </Dropdown>
      </ListCell>
    </ListRow>
  </List>
</template>

<script setup lang="ts" generic="T extends { name: string }">
import { __ } from "../../translation";
import { Button, Dropdown } from "frappe-ui";
import {
  List,
  ListCell,
  ListHeader,
  ListHeaderCell,
  ListRow,
} from "frappe-ui/list";
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    columns: { key: string; label: string; width: string }[];
    rows: T[];
    options: (row: T) => object[];
    isOpenable?: boolean;
  }>(),
  { isOpenable: true }
);
const emit = defineEmits<{ open: [row: T]; menuOpen: [] }>();

const columnWidths = computed(() => [
  ...props.columns.map((column) => column.width),
  "1.75rem",
]);

function isRowFocusTarget(columnIndex: number) {
  return props.isOpenable && columnIndex === 0;
}

function open(row: T) {
  if (props.isOpenable) emit("open", row);
}

function onMenuToggle(isMenuOpen: boolean) {
  if (isMenuOpen) emit("menuOpen");
}
</script>
