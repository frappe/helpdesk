<template>
  <ScrollArea class="border-t border-outline-gray-1" viewport-class="max-h-48">
    <ul class="py-1 pe-2 ps-3">
      <li v-if="!pages.data" class="flex h-9 items-center">
        <LoadingIndicator class="size-4 text-ink-gray-5" />
      </li>
      <li
        v-else-if="!failed.length"
        class="flex h-9 items-center text-ink-gray-5"
      >
        {{ __("Every page is read now") }}
      </li>
      <li
        v-for="page in failed"
        :key="page.name"
        class="flex h-9 items-center gap-2.5"
      >
        <span
          class="lucide-search-x size-4 shrink-0 text-ink-gray-6"
          aria-hidden="true"
        />
        <span class="min-w-0 flex-1 truncate text-ink-gray-8" :title="page.url">
          {{ page.title || urlPath(page.url) }}
        </span>
        <span class="shrink-0 text-ink-gray-5">{{
          errorText(page.error)
        }}</span>
        <Tooltip
          v-if="noRetryReason(page.error)"
          :text="noRetryReason(page.error)"
        >
          <span
            class="grid size-7 shrink-0 place-items-center"
            tabindex="0"
            :aria-label="noRetryReason(page.error)"
          >
            <span
              class="lucide-info size-4 text-ink-gray-8"
              aria-hidden="true"
            />
          </span>
        </Tooltip>
        <Button
          v-else
          variant="ghost"
          icon="lucide-refresh-cw"
          :tooltip="__('Retry')"
          :aria-label="__('Retry')"
          :loading="retrying === page.name"
          :disabled="Boolean(retrying)"
          @click="retry(page)"
        />
      </li>
    </ul>
  </ScrollArea>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import {
  errorText,
  noRetryReason,
  type Page,
  retryPage,
  urlPath,
} from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { runAction } from "@helpdesk/shared/utils";
import {
  Button,
  createResource,
  LoadingIndicator,
  ScrollArea,
  Tooltip,
} from "frappe-ui";
import { computed, ref } from "vue";

const props = defineProps<{ source: string }>();
const emit = defineEmits<{ retried: [] }>();

const retrying = ref("");
const pages = createResource({
  url: "helpdesk.api.docs_import.get_pages",
  params: { source: props.source },
  auto: true,
});
const failed = computed<Page[]>(() =>
  (pages.data ?? []).filter((page: Page) => page.status === "Failed")
);

/** A page that is read leaves the list; one that still fails shows its reason. */
async function retry(page: Page) {
  retrying.value = page.name;
  await runAction(() => readAgain(page), {
    fallback: __("Couldn't read the page"),
  });
  retrying.value = "";
}

async function readAgain(page: Page) {
  await retryPage(page);
  await pages.reload();
  emit("retried");
}
</script>
