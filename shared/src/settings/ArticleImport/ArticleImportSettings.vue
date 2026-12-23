<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <SettingsBackButton
        :label="__('Article import settings')"
        @click="emit('back')"
      />
    </SettingsHeader>
    <SettingsBody>
      <div class="divide-y divide-outline-gray-1">
        <SettingsRow
          v-for="limit in LIMITS"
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
import { keepDigitsOnly, saveSetting } from "../../utils";
import { getHdSettings } from "../hdSettings";
import SettingsBackButton from "../SettingsBackButton.vue";
import {
  SettingsBody,
  SettingsHeader,
  SettingsRow,
  TextInput,
} from "frappe-ui";
import { until } from "@vueuse/core";

const emit = defineEmits<{ back: [] }>();
const settings = getHdSettings();

const LIMITS = [
  {
    fieldname: "crawl_max_pages",
    label: __("Page limit"),
    description: __("The most pages one import or sync can read."),
  },
  {
    fieldname: "crawl_max_minutes",
    label: __("Time limit (minutes)"),
    description: __("The longest one import or sync can run."),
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
      "Number of web pages read at the same time. Setting more than 5 can trip a site's bot protection."
    ),
  },
  {
    fieldname: "crawl_max_page_size",
    label: __("Max page size (MB)"),
    description: __("Pages beyond this size are not imported."),
  },
];

/** Each limit saves when it changes. The server checks it, and a refused value snaps back. */
async function save(fieldname: string, input: HTMLInputElement) {
  // a quick second edit waits for the first, as one save runs at a time
  await until(() => settings.setValue.loading).toBe(false);
  saveSetting(settings, fieldname, Number(input.value));
}
</script>
