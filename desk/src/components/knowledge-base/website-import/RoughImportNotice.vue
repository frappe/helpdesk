<template>
  <div>
    <p class="text-p-base text-ink-gray-7">
      {{
        __(
          "{0} doesn't offer a clean copy of its pages, so we'll read them as they appear on the web.",
          [host(url)]
        )
      }}
    </p>
    <ul
      class="mt-4 divide-y divide-outline-gray-1 rounded-5 border border-outline-gray-2"
    >
      <li
        v-for="point in POINTS"
        :key="point.text"
        class="flex items-center gap-3 px-3 py-2.5 text-base text-ink-gray-8"
      >
        <span class="size-4 shrink-0" :class="point.icon" aria-hidden="true" />
        {{ point.text }}
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { host } from "@helpdesk/shared/settings/WebsiteImport/websiteImport";

/** What to expect from a site that only has HTML. */
defineProps<{ url: string }>();

const POINTS = [
  {
    text: __("Words and links copy over"),
    icon: "lucide-check text-ink-green-6",
  },
  {
    text: __("Tables and code may lose layout and formatting"),
    icon: "lucide-triangle-alert text-ink-amber-6",
  },
  {
    text: __("Pages arrive as drafts for you to check"),
    icon: "lucide-check text-ink-green-6",
  },
];
</script>
