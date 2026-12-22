<template>
  <SettingsBody>
    <RecordList
      :columns="columns"
      :items="failedFirst"
      :options="options"
      @open="open"
      @menu-open="isConfirmingDelete = false"
    >
      <template #page="{ item }">
        <RecordTitle
          class="py-2.5"
          :title="item.title || pagePath(item.url)"
          :subtitle="
            item.status === 'Failed'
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
import { ConfirmDelete, runAction } from "../../utils";
import { Badge, call, SettingsBody, toast } from "frappe-ui";
import { computed, ref } from "vue";
import RecordList from "./RecordList.vue";
import RecordTitle from "./RecordTitle.vue";
import {
  errorText,
  noRetryReason,
  type Page,
  retryPage,
  shownStatus,
  urlPath,
  RUNNING,
  type Source,
  useWebsiteImportHost,
} from "./websiteImport";

const props = defineProps<{ source: Source; pages: Page[] }>();
const emit = defineEmits<{ changed: [] }>();
const importHost = useWebsiteImportHost();
const retryingPage = ref("");
const isConfirmingDelete = ref(false);

const columns = [
  { key: "page", label: __("Page"), width: "minmax(0,1fr)" },
  { key: "status", label: __("Status"), width: "7rem" },
];

const THEMES = {
  Read: "green",
  Changed: "amber",
  Failed: "red",
  Removed: "gray",
};
const isRead = (page: Page) => !["Failed", "Removed"].includes(page.status);
const failedFirst = computed(() => [
  ...props.pages.filter((page) => !isRead(page)),
  ...props.pages.filter(isRead),
]);

function pageBadge(page: Page) {
  if (page.name === retryingPage.value)
    return { label: __("Retrying"), theme: "gray" };
  const status = shownStatus(page);
  return { label: __(status), theme: THEMES[status] };
}

const options = (page: Page) => [
  {
    label: __("Retry"),
    icon: "lucide-refresh-cw",
    condition: () => page.status === "Failed" && !noRetryReason(page.error),
    disabled:
      Boolean(retryingPage.value) || RUNNING.includes(props.source.status),
    onClick: () => retry(page),
  },
  {
    label: __("Open original"),
    icon: "lucide-external-link",
    onClick: () => openOriginal(page),
  },
  ...ConfirmDelete({
    isConfirmingDelete,
    onConfirmDelete: () => remove(page),
  }),
];

async function retry(page: Page) {
  retryingPage.value = page.name;
  await runAction(() => readAgain(page), {
    fallback: __("Couldn't read the page"),
  });
  retryingPage.value = "";
}

async function readAgain(page: Page) {
  const error = await retryPage(page);
  if (error) toast.error(errorText(error));
  else toast.success(__("Page read"));
  emit("changed");
}

async function remove(page: Page) {
  await runAction(
    () =>
      call("frappe.client.delete", {
        doctype: "HD Imported Page",
        name: page.name,
      }),
    {
      success: __("Page deleted"),
      fallback: __("Couldn't delete this page"),
    }
  );
  emit("changed");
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
  const page = urlPath(url);
  const base = urlPath(props.source.url).replace(/\/$/, "");
  return base && page.startsWith(`${base}/`) ? page.slice(base.length) : page;
}
</script>
