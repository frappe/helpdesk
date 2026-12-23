<template>
  <div>
    <p class="text-p-base text-ink-gray-7">
      {{ introduction }}
    </p>
    <div class="mt-4 overflow-hidden rounded-5 border border-outline-gray-2">
      <div
        class="flex items-center justify-between gap-3 bg-surface-gray-1 px-3 py-2"
      >
        <Checkbox v-model="allPicked" :label="__('All sections')" />
        <span class="text-p-sm tabular-nums text-ink-gray-6">
          {{ __("{0} of {1}", [picked.length, sections.length]) }}
        </span>
      </div>
      <ScrollArea
        class="border-t border-outline-gray-2"
        viewport-class="max-h-52"
      >
        <ul class="divide-y divide-outline-gray-1">
          <li
            v-for="section in sections"
            :key="section.skip_path"
            class="flex min-h-10 items-center gap-2 px-3 text-base"
          >
            <Checkbox v-model="section.picked" :label="section.name" />
            <span class="truncate text-p-sm text-ink-gray-4">
              /{{ section.folder }}
            </span>
            <span
              class="ms-auto shrink-0 tabular-nums"
              :class="section.picked ? 'text-ink-gray-6' : 'text-ink-gray-4'"
            >
              {{ section.picked ? pagesLabel(section.pages) : __("Skipped") }}
            </span>
          </li>
        </ul>
      </ScrollArea>
    </div>
    <p
      v-if="isOverLimit"
      class="mt-2 flex items-center gap-1.5 text-p-sm text-ink-gray-5"
    >
      <span class="lucide-info size-3.5 shrink-0" aria-hidden="true" />
      {{
        __(
          "An import reads up to {0} pages. Raise the Page limit in the settings to read more.",
          [siteIndex.max_pages.toLocaleString()]
        )
      }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { countLabel } from "@helpdesk/shared/utils";
import { Checkbox, ScrollArea } from "frappe-ui";
import { computed } from "vue";
import {
  pagesToRead,
  type Section,
  type SiteIndex,
} from "./websiteImportState";

const props = defineProps<{
  website: string;
  categoryName: string;
  siteIndex: SiteIndex;
  isSorted: boolean;
}>();
const introduction = computed(() => {
  const names = [props.website, props.categoryName];
  return props.isSorted
    ? __("Each ticked section of {0} becomes a subcategory of {1}.", names)
    : __("Each ticked section of {0} is imported into {1}.", names);
});
const sections = defineModel<Section[]>({ required: true });

const picked = computed(() => sections.value.filter((each) => each.picked));
const allPicked = computed({
  get: () => picked.value.length === sections.value.length,
  set: (all) => sections.value.forEach((each) => (each.picked = all)),
});
const isOverLimit = computed(
  () => pagesToRead(sections.value, props.siteIndex) > props.siteIndex.max_pages
);

function pagesLabel(pages: number) {
  return countLabel(pages, __("1 page"), __("{0} pages"));
}
</script>
