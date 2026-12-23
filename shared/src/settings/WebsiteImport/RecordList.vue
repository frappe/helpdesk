<template>
  <List
    :columns="tracks"
    class="-mx-2 [--list-gap:1rem] [--list-row-padding-x:0.5rem]"
  >
    <ListHeader>
      <ListHeaderCell v-for="column in columns" :key="column.key">
        {{ column.label }}
      </ListHeaderCell>
    </ListHeader>
    <ListRow
      v-for="item in items"
      :key="item.name"
      class="min-h-12.5 rounded-4"
      :class="{ 'cursor-pointer hover:bg-surface-sidebar': openable }"
    >
      <ListCell
        v-for="(column, index) in columns"
        :key="column.key"
        class="self-stretch"
        :tabindex="index || !openable ? undefined : 0"
        @click="open(item)"
        @keydown.enter="open(item)"
      >
        <slot :name="column.key" :item="item" />
      </ListCell>
      <ListCell>
        <Dropdown
          align="end"
          :options="options(item)"
          @update:open="(open) => open && emit('menuOpen')"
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
    items: T[];
    options: (item: T) => object[];
    openable?: boolean;
  }>(),
  { openable: true }
);
const emit = defineEmits<{ open: [item: T]; menuOpen: [] }>();

function open(item: T) {
  if (props.openable) emit("open", item);
}

const tracks = computed(() => [
  ...props.columns.map((column) => column.width),
  "1.75rem",
]);
</script>
