<template>
  <SettingsBody>
    <RecordList
      :columns="columns"
      :items="sorted"
      :options="options"
      @open="open"
    >
      <template #page="{ item }">
        <RecordTitle
          class="py-2.5"
          :title="item.title || pagePath(item.url)"
          :subtitle="
            item.change_status === 'Failed'
              ? errorText(item.error)
              : pagePath(item.url)
          "
        />
      </template>
      <template #status="{ item }">
        <Badge variant="subtle" v-bind="pageBadge(item)" />
      </template>
    </RecordList>
  </SettingsBody>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction } from "../../utils";
import { Badge, call, SettingsBody, toast } from "frappe-ui";
import { computed, ref } from "vue";
import RecordList from "./RecordList.vue";
import RecordTitle from "./RecordTitle.vue";
import {
  errorText,
  type Page,
  path,
  RUNNING,
  type Source,
  useWebsiteImportHost,
} from "./websiteImport";

/** Every page the source read, and how that went. A page opens its article. */
const props = defineProps<{ source: Source; pages: Page[] }>();
const emit = defineEmits<{ retried: [] }>();
const importHost = useWebsiteImportHost();
const retrying = ref("");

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
  if (page.name === retrying.value)
    return { label: __("Retrying"), theme: "gray" };
  if (page.change_status === "Failed")
    return { label: __("Failed"), theme: "red" };
  if (page.change_status === "Removed")
    return { label: __("Removed"), theme: "gray" };
  if (page.needs_review) return { label: __("Changed"), theme: "amber" };
  return { label: __("Read"), theme: "green" };
}

const options = (page: Page) => [
  {
    label: __("Retry"),
    icon: "lucide-refresh-cw",
    condition: () => page.change_status === "Failed",
    disabled: Boolean(retrying.value) || RUNNING.includes(props.source.status),
    onClick: () => retry(page),
  },
  {
    label: __("Open article"),
    icon: "lucide-file-text",
    condition: () => Boolean(page.article),
    onClick: () => open(page),
  },
  {
    label: __("Open original page"),
    icon: "lucide-external-link",
    onClick: () => openOriginal(page),
  },
];

async function retry(page: Page) {
  retrying.value = page.name;
  await runAction(() => readAgain(page), {
    fallback: __("Couldn't read the page"),
  });
  retrying.value = "";
}

async function readAgain(page: Page) {
  const error = await call("helpdesk.api.knowledge_source.retry_page", {
    page: page.name,
  });
  if (error) toast.error(errorText(error));
  else toast.success(__("Page read"));
  emit("retried");
}

function open(page: Page) {
  if (page.article) importHost.openArticle(page.article);
  else openOriginal(page);
}

function openOriginal(page: Page) {
  window.open(page.url, "_blank", "noopener");
}

// Paths below the website's own path, e.g. /helpdesk/sla shows as /sla.
function pagePath(url: string) {
  const page = path(url);
  const base = path(props.source.url).replace(/\/$/, "");
  return base && page.startsWith(`${base}/`) ? page.slice(base.length) : page;
}
</script>
