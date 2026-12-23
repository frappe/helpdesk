<template>
  <WebsiteList
    v-if="step === 'list'"
    :sources="sources"
    @new="edit()"
    @settings="step = 'settings'"
    @open="open"
    @edit="edit"
  />
  <WebsiteForm
    v-else-if="step === 'form'"
    :source="editing"
    @back="leaveForm"
    @saved="leaveForm"
  />
  <CrawlLimits v-else-if="step === 'settings'" @back="showList" />
  <WebsiteView
    v-else-if="current"
    :key="current"
    :name="current"
    :title="currentRow?.category_name || ''"
    @back="showList"
    @edit="edit"
  />
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction } from "../../utils";
import { call, createListResource, toast } from "frappe-ui";
import { computed, ref } from "vue";
import CrawlLimits from "./CrawlLimits.vue";
import WebsiteForm from "./WebsiteForm.vue";
import WebsiteList from "./WebsiteList.vue";
import WebsiteView from "./WebsiteView.vue";
import {
  newDraftsText,
  provideWebsiteImportHost,
  RUNNING,
  SOURCE,
  type Source,
  useSourceProgress,
  type WebsiteImportHost,
} from "./websiteImport";

const props = defineProps<WebsiteImportHost>();
provideWebsiteImportHost(props);

const step = ref<"list" | "form" | "view" | "settings">("list");
const current = ref<string | null>(null);
// none while the form starts a new import
const editing = ref<Source>();

const sources = createListResource({
  doctype: SOURCE,
  fields: [
    "name",
    "url",
    "favicon",
    "status",
    "error",
    "pages_crawled",
    "last_synced_on",
    "category.category_name as category_name",
  ],
  orderBy: "creation desc",
  pageLength: 500,
  auto: true,
});
const currentRow = computed(() =>
  sources.data?.find((source: Source) => source.name === current.value)
);

useSourceProgress(props.socket, (update) => {
  const row = sources.data?.find((source) => source.name === update.name);
  if (!row) return sources.reload();
  const wasRunning = RUNNING.includes(row.status);
  Object.assign(row, update);
  if (wasRunning && !RUNNING.includes(row.status)) showResult(row);
});

function showResult(source: Source) {
  if (source.error) toast.error(source.error);
  else toast.success(newDraftsText(source));
}

function showList() {
  current.value = null;
  step.value = "list";
  sources.reload();
}

function open(name: string) {
  current.value = name;
  step.value = "view";
}

// the form opens from the list or from a site's pages
function leaveForm() {
  if (current.value) open(current.value);
  else showList();
}

async function edit(source?: Source) {
  await runAction(() => openForm(source?.name), {
    fallback: __("Couldn't open this website"),
  });
}

async function openForm(name?: string) {
  // list rows lack the form's fields, so the form gets the whole source
  editing.value = name
    ? await call("helpdesk.api.docs_import.get_source", { source: name })
    : undefined;
  step.value = "form";
}
</script>
