<template>
  <WebsiteList
    v-if="step === 'list'"
    :sources="sources"
    @open="open"
    @edit="edit"
  />
  <WebsiteForm
    v-else-if="step === 'form' && editing"
    :source="editing"
    @back="leaveForm"
    @saved="leaveForm"
  />
  <WebsiteView
    v-else-if="current"
    :key="current"
    :name="current"
    :url="sources.data?.find((source) => source.name === current)?.url || ''"
    @back="showList"
    @edit="edit"
  />
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction } from "../../utils";
import { call, createListResource } from "frappe-ui";
import { ref } from "vue";
import WebsiteForm from "./WebsiteForm.vue";
import WebsiteList from "./WebsiteList.vue";
import WebsiteView from "./WebsiteView.vue";
import {
  provideWebsiteImportHost,
  SOURCE,
  type Source,
  useSourceProgress,
  type WebsiteImportHost,
} from "./websiteImport";

const props = defineProps<WebsiteImportHost>();
provideWebsiteImportHost(props);

const step = ref<"list" | "form" | "view">("list");
const current = ref<string | null>(null);
const editing = ref<Source | null>(null);

const sources = createListResource({
  doctype: SOURCE,
  fields: [
    "name",
    "url",
    "favicon",
    "status",
    "error",
    "page_limit",
    "pages_crawled",
    "last_synced_on",
    "category.category_name as category_name",
  ],
  orderBy: "creation desc",
  pageLength: 500,
  auto: true,
});

useSourceProgress(props.socket, (update) => {
  const row = sources.data?.find((source) => source.name === update.name);
  if (row) Object.assign(row, update);
  else sources.reload();
});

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

async function edit(source: Source) {
  await runAction(() => openForm(source.name), {
    fallback: __("Couldn't open this website"),
  });
}

async function openForm(name: string) {
  // list rows lack the form's fields, so the form gets the whole source
  editing.value = await call("helpdesk.api.knowledge_source.get_source", {
    source: name,
  });
  step.value = "form";
}
</script>
