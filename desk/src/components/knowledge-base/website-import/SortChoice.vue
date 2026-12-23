<template>
  <RadioGroup
    v-model="isSorted"
    orientation="horizontal"
    :label="__('How should the drafts be arranged?')"
  >
    <Radio
      v-for="choice in choices"
      :key="choice.title"
      :value="choice.isSorted"
      class="flex-1 basis-0 self-stretch rounded-5 border border-outline-gray-2 p-3 hover:border-outline-gray-3 data-[state=checked]:border-outline-gray-4"
    >
      <template #label>
        <span class="flex flex-wrap items-center gap-x-2 gap-y-1">
          {{ choice.title }}
          <Badge
            v-if="choice.isSuggested"
            :label="__('Suggested')"
            theme="blue"
          />
        </span>
      </template>
      <template #description>
        {{ choice.text }}
        <span
          class="mt-2 block space-y-2 rounded bg-surface-gray-1 p-3"
          aria-hidden="true"
        >
          <span class="flex items-center gap-1.5">
            <span
              class="lucide-folder-open size-3.5 shrink-0 text-ink-gray-6"
            />
            <span class="truncate font-medium text-ink-gray-7">
              {{ categoryName || __("Category") }}
            </span>
          </span>
          <span
            v-for="bar in BARS"
            :key="bar"
            class="flex items-center gap-1.5 ps-5"
          >
            <span
              class="size-3.5 shrink-0 text-ink-gray-5"
              :class="choice.icon"
            />
            <span class="h-1.5 rounded-full bg-surface-gray-3" :class="bar" />
          </span>
        </span>
      </template>
    </Radio>
  </RadioGroup>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Badge, Radio, RadioGroup } from "frappe-ui";

// the lines that stand for subcategories or articles in each picture
const BARS = ["w-14", "w-9", "w-12"];

defineProps<{ categoryName: string }>();
const isSorted = defineModel<boolean>({ required: true });

const choices = [
  {
    isSorted: true,
    isSuggested: true,
    title: __("Like your site"),
    text: __("Each section, like Guide or API, gets a subcategory."),
    icon: "lucide-folder",
  },
  {
    isSorted: false,
    isSuggested: false,
    title: __("All in one place"),
    text: __("Every draft goes straight into the category."),
    icon: "lucide-file-text",
  },
];
</script>
