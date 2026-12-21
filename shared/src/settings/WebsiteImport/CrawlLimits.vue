<template>
  <p class="!pb-1 !pt-6 text-base font-medium text-ink-gray-8">
    {{ __("Web crawl limits") }}
  </p>
  <SettingsRow
    v-for="limit in limits"
    :key="limit.fieldname"
    :title="limit.label"
    :description="limit.description"
  >
    <div class="w-24">
      <TextInput
        type="number"
        :model-value="settings.doc?.[limit.fieldname]"
        :aria-label="limit.label"
        @change="(event) => save(limit.fieldname, event.target)"
      />
    </div>
  </SettingsRow>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { saveSetting } from "../../utils";
import { useKnowledgeBaseDraft } from "../knowledgeBaseDraft";
import { SettingsRow, TextInput, toast } from "frappe-ui";
import { computed } from "vue";

// Like the switches above, each limit saves when it changes.
const { settings } = useKnowledgeBaseDraft();

const limits = computed(() => [
  {
    fieldname: "crawl_max_pages",
    label: __("Pages per crawl"),
    description: __("No crawl reads more pages than this."),
  },
  {
    fieldname: "crawl_max_minutes",
    label: __("Minutes per crawl"),
    description: __("A crawl stops after this long."),
  },
  {
    fieldname: "crawl_max_depth",
    label: __("Link depth"),
    description: __("How many clicks away from the start page to follow."),
  },
  {
    fieldname: "crawl_concurrency",
    label: __("Pages read at once"),
    description: __("More than 5 can trip a site's bot protection."),
  },
  {
    fieldname: "crawl_max_page_size",
    label: __("Largest page (MB)"),
    description: __("Bigger pages are skipped."),
  },
]);

function save(fieldname: string, input: HTMLInputElement) {
  const number = Number(input.value);
  if (!Number.isInteger(number) || number < 1) {
    toast.error(__("Enter a whole number of at least 1"));
    return;
  }
  if (!saveSetting(settings, fieldname, number))
    input.value = settings.doc[fieldname];
}
</script>
