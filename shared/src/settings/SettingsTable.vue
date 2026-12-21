<template>
  <SettingsTableFrame
    :columns="frameColumns"
    :empty-text="items.length ? '' : emptyText"
  >
    <Draggable
      v-model="items"
      :item-key="(item) => item"
      handle=".lucide-grip-vertical"
      v-bind="DRAG_OPTIONS"
      class="divide-y divide-outline-gray-2"
    >
      <template #item="{ element, index }">
        <ListRow
          class="min-h-12 !items-start py-2.5 [&>[data-slot=list-cell]]:min-h-7"
        >
          <ListCell class="justify-center">
            <span
              class="lucide-grip-vertical size-4 cursor-grab text-ink-gray-4"
              aria-hidden="true"
            />
          </ListCell>
          <ListCell
            v-for="column in columns"
            :key="column.key"
            :class="column.class"
          >
            <slot :name="column.key" :item="element" :index="index" />
          </ListCell>
          <ListCell>
            <Dropdown
              align="end"
              :options="optionsFor(index)"
              @update:open="(open) => open && (isConfirmingDelete = false)"
            >
              <Button
                variant="ghost"
                icon="lucide-more-horizontal"
                :label="
                  __('Options for {0}', [rowLabel(element) || __('Untitled')])
                "
              />
            </Dropdown>
          </ListCell>
        </ListRow>
      </template>
    </Draggable>
  </SettingsTableFrame>
</template>

<script setup lang="ts" generic="T">
import { Button, Dropdown } from "frappe-ui";
import { ListCell, ListRow } from "frappe-ui/list";
import { computed, ref } from "vue";
import Draggable from "vuedraggable";
import { __ } from "../translation";
import SettingsTableFrame from "./SettingsTableFrame.vue";
import {
  DRAG_OPTIONS,
  MENU_COLUMN,
  rowOptions,
  type SettingsTableColumn,
} from "./tableRows";

const props = defineProps<{
  columns: SettingsTableColumn[];
  emptyText: string;
  rowLabel: (item: T) => string;
  remove?: { label: string; icon: string };
}>();
const items = defineModel<T[]>({ required: true });

const frameColumns = computed(() => [
  { key: "drag", label: "", width: "16px" },
  ...props.columns,
  MENU_COLUMN,
]);

const isConfirmingDelete = ref(false);
const optionsFor = (index: number) =>
  rowOptions(items, index, isConfirmingDelete, props.remove);
</script>
