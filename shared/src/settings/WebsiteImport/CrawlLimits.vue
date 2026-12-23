<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <SettingsBackButton
        :label="__('Article import settings')"
        @click="emit('back')"
      />
    </SettingsHeader>
    <SettingsBody>
      <div class="divide-y divide-outline-gray-1 [&>*]:py-3.5">
        <SettingsRow
          v-for="limit in limits"
          :key="limit.fieldname"
          :title="limit.label"
          :description="limit.description"
        >
          <div class="w-24" @beforeinput="keepDigitsOnly">
            <TextInput
              type="number"
              :model-value="settings.doc?.[limit.fieldname]"
              :aria-label="limit.label"
              @change="(event) => save(limit.fieldname, event.target)"
            />
          </div>
        </SettingsRow>
      </div>
    </SettingsBody>
  </div>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { saveSetting } from "../../utils";
import { useKnowledgeBaseDraft } from "../knowledgeBaseDraft";
import SettingsBackButton from "../SettingsBackButton.vue";
import {
  SettingsBody,
  SettingsHeader,
  SettingsRow,
  TextInput,
  toast,
} from "frappe-ui";
import { keepDigitsOnly } from "./websiteImport";
import { until } from "@vueuse/core";
import { computed } from "vue";

const emit = defineEmits<{ back: [] }>();
// Each limit saves when it changes.
const { settings } = useKnowledgeBaseDraft();

const limits = computed(() => [
  {
    fieldname: "crawl_max_pages",
    label: __("Page limit"),
    description: __(
      "Maximum number of pages a single crawl can read while an import."
    ),
  },
  {
    fieldname: "crawl_max_minutes",
    label: __("Max crawl time"),
    description: __("Time limit upto which a crawl can run."),
  },
  {
    fieldname: "crawl_max_depth",
    label: __("Link depth"),
    description: __(
      "How many clicks away from the start page to follow, on a website with no sitemap or llms.txt."
    ),
  },
  {
    fieldname: "crawl_concurrency",
    label: __("Pages read at once"),
    description: __(
      "Number of web pages a crawl reads at one time. Setting more than 5 can trip a site's bot protection."
    ),
  },
  {
    fieldname: "crawl_max_page_size",
    label: __("Max page size (MB)"),
    description: __("Pages beyond this size are not imported."),
  },
]);

async function save(fieldname: string, input: HTMLInputElement) {
  // a quick second edit waits for the first, as one save runs at a time
  await until(() => settings.setValue.loading).toBe(false);
  const number = Number(input.value);
  const isValid = Number.isInteger(number) && number >= 1;
  if (!isValid) toast.error(__("Enter a whole number of at least 1"));
  if (!isValid || !saveSetting(settings, fieldname, number))
    input.value = settings.doc[fieldname];
}
</script>
