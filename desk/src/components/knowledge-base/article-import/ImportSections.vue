<template>
  <div>
    <p class="text-p-base text-ink-gray-7">
      {{ introduction }}
    </p>
    <div class="mt-4 overflow-hidden rounded-5 border border-outline-gray-2">
      <div
        class="flex h-8 items-center justify-between gap-3 bg-surface-gray-1 px-3"
      >
        <Checkbox
          v-model="isEveryPicked"
          :indeterminate="isPartlyPicked"
          :label="__('All sections')"
        />
        <span class="text-p-sm tabular-nums text-ink-gray-6">
          {{ __("{0} of {1}", [pickedSections.length, sections.length]) }}
        </span>
      </div>
      <ScrollArea
        class="border-t border-outline-gray-2"
        viewport-class="max-h-[50vh]"
      >
        <ul class="py-1">
          <li
            v-for="section in sections"
            :key="section.skip_path"
            class="flex min-h-8 items-center gap-2 px-3 text-base"
          >
            <Checkbox v-model="section.isPicked" :label="section.name" />
            <span class="truncate text-p-sm text-ink-gray-4">
              /{{ section.folder }}
            </span>
            <span
              class="ms-auto shrink-0 tabular-nums"
              :class="section.isPicked ? 'text-ink-gray-6' : 'text-ink-gray-4'"
            >
              {{ section.isPicked ? pagesLabel(section.pages) : __("Skipped") }}
            </span>
          </li>
        </ul>
      </ScrollArea>
    </div>
    <div
      v-if="pageLimitNeeded"
      class="mt-3 rounded-5 border border-outline-gray-2 px-3 py-2.5"
    >
      <Checkbox
        v-model="isRaisingPageLimit"
        :label="
          __('Raise the Page limit to {0} to import everything', [
            pageLimitNeeded.toLocaleString(),
          ])
        "
        :description="
          __(
            'An import stops at {0} pages now. You can also change this in the Article import settings.',
            [siteIndex.page_limit.toLocaleString()]
          )
        "
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { countLabel } from "@helpdesk/shared/utils";
import { Checkbox, ScrollArea } from "frappe-ui";
import { computed } from "vue";
import { limitNeeded, type Section, type SiteIndex } from "./siteSections";

const props = defineProps<{
  siteAddress: string;
  categoryName: string;
  siteIndex: SiteIndex;
  isGroupedBySection: boolean;
}>();
const introduction = computed(() => {
  const names = [props.siteAddress, props.categoryName];
  return props.isGroupedBySection
    ? __("Each ticked section of {0} becomes a subcategory of {1}.", names)
    : __("Each ticked section of {0} is imported into {1}.", names);
});
const sections = defineModel<Section[]>({ required: true });
const isRaisingPageLimit = defineModel<boolean>("isRaisingPageLimit", {
  required: true,
});

const pickedSections = computed(() =>
  sections.value.filter((section) => section.isPicked)
);
const isEveryPicked = computed({
  get: () => pickedSections.value.length === sections.value.length,
  set: (isPicked) =>
    sections.value.forEach((section) => (section.isPicked = isPicked)),
});
const isPartlyPicked = computed(
  () => pickedSections.value.length > 0 && !isEveryPicked.value
);
const pageLimitNeeded = computed(() =>
  limitNeeded(sections.value, props.siteIndex)
);

function pagesLabel(pages: number) {
  return countLabel(pages, __("1 page"), __("{0} pages"));
}
</script>
