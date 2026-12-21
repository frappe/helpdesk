<template>
  <SettingsTableFrame :columns="frameColumns">
    <div class="divide-y divide-outline-gray-2">
      <ListRow
        v-for="item in items"
        :key="item.name"
        class="min-h-12 cursor-pointer hover:bg-surface-sidebar"
      >
        <ListCell
          v-for="(column, index) in columns"
          :key="column.key"
          class="self-stretch"
          :class="column.class"
          :tabindex="index ? undefined : 0"
          @click="emit('open', item)"
          @keydown.enter="emit('open', item)"
        >
          <slot :name="column.key" :item="item" />
        </ListCell>
        <ListCell v-if="options">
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
    </div>
  </SettingsTableFrame>
</template>

<script setup lang="ts" generic="T extends { name: string }">
import { __ } from "../../translation";
import { Button, Dropdown } from "frappe-ui";
import { ListCell, ListRow } from "frappe-ui/list";
import { computed } from "vue";
import SettingsTableFrame from "../SettingsTableFrame.vue";
import { MENU_COLUMN, type SettingsTableColumn } from "../tableRows";

/** A read-only settings table: rows open, with an optional ⋯ menu. */
const props = defineProps<{
  columns: SettingsTableColumn[];
  items: T[];
  options?: (item: T) => object[];
}>();
const emit = defineEmits<{ open: [item: T]; menuOpen: [] }>();

const frameColumns = computed(() =>
  props.options ? [...props.columns, MENU_COLUMN] : props.columns
);
</script>
