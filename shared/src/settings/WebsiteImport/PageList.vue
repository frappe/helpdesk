<template>
  <SettingsBody>
    <RecordList :columns="columns" :items="sorted" @open="open">
      <template #page="{ item }">
        <div class="flex min-w-0 items-center gap-2">
          <span class="truncate text-base-medium text-ink-gray-7">
            {{ item.title || pagePath(item.url) }}
          </span>
          <span class="min-w-0 flex-1 truncate text-sm text-ink-gray-5">
            {{
              item.change_status === "Failed"
                ? errorText(item.error)
                : pagePath(item.url)
            }}
          </span>
        </div>
      </template>
      <template #status="{ item }">
        <Badge variant="subtle" v-bind="pageBadge(item)" />
      </template>
    </RecordList>
  </SettingsBody>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { Badge, SettingsBody } from "frappe-ui";
import { computed } from "vue";
import RecordList from "./RecordList.vue";
import {
  errorText,
  type Page,
  path,
  type Source,
  useWebsiteImportHost,
} from "./websiteImport";

/** Every page the source read, and how that went. A page opens its article. */
const props = defineProps<{ source: Source; pages: Page[] }>();
const importHost = useWebsiteImportHost();

const columns = [
  { key: "page", label: __("Page"), width: "minmax(0,1fr)" },
  { key: "status", label: __("Status"), width: "7rem" },
];

const isRead = (page: Page) =>
  !["Failed", "Removed"].includes(page.change_status);
// the ones that need a look come first
const sorted = computed(() =>
  [...props.pages].sort((a, b) => Number(isRead(a)) - Number(isRead(b)))
);

function pageBadge(page: Page) {
  if (page.change_status === "Failed")
    return { label: __("Failed"), theme: "red" };
  if (page.change_status === "Removed")
    return { label: __("Removed"), theme: "gray" };
  if (page.needs_review) return { label: __("Changed"), theme: "amber" };
  return { label: __("Read"), theme: "green" };
}

function open(page: Page) {
  if (page.article) importHost.openArticle(page.article);
  else window.open(page.url, "_blank", "noopener");
}

// Paths below the website's own path, e.g. /helpdesk/sla shows as /sla.
function pagePath(url: string) {
  const page = path(url);
  const base = path(props.source.url).replace(/\/$/, "");
  return base && page.startsWith(`${base}/`) ? page.slice(base.length) : page;
}
</script>
