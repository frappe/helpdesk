<template>
  <Dialog v-model:open="open" :title="title" :actions="actions">
    <p v-if="existing" class="text-p-base text-ink-gray-7">
      {{
        __(
          "{0} is in {1}. Sync it to get its new and changed pages, without a second copy.",
          [displayUrl(existing.url), existing.category_name]
        )
      }}
    </p>
    <RoughImportNotice v-else-if="isRough" :url="address" />
    <div v-else class="space-y-4" @keydown.enter="start">
      <FormControl
        v-model="url"
        autofocus
        type="url"
        :label="__('Website')"
        placeholder="https://docs.example.com"
        :description="__('Usually the home page of your docs.')"
      />
      <FormControl
        v-model="categoryName"
        :label="__('Category')"
        :placeholder="defaultName"
        :description="
          __('Where the drafts go. A new name makes a new category.')
        "
      />
    </div>
    <ErrorMessage
      class="mt-4"
      :message="serverError || (url && urlError(url))"
    />
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { getErrorMessage } from "@/utils";
import {
  fullUrl,
  displayUrl,
  siteName,
  urlError,
} from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import RoughImportNotice from "@helpdesk/shared/settings/WebsiteImport/RoughImportNotice.vue";
import { call, Dialog, ErrorMessage, FormControl } from "frappe-ui";
import { computed, ref, watch } from "vue";
import type { ImportedSite } from "./websiteImportState";

const props = defineProps<{
  onStart: (url: string, categoryName: string) => Promise<void>;
  onSync: (resume: boolean, site: ImportedSite) => Promise<void>;
}>();
const open = defineModel<boolean>({ required: true });

const url = ref("");
const categoryName = ref("");
const serverError = ref("");
const isStarting = ref(false);
// a site without Markdown is read from its HTML, which people agree to first
const isRough = ref(false);
// the site's earlier import, which is synced instead of copied
const existing = ref<ImportedSite | null>(null);
watch(open, (isOpen) => {
  if (!isOpen) return;
  isRough.value = false;
  existing.value = null;
  serverError.value = "";
});
watch(url, () => (serverError.value = ""));
const address = computed(() => fullUrl(url.value));
const defaultName = computed(() =>
  urlError(url.value) ? "" : siteName(address.value)
);

const title = computed(() => {
  if (existing.value) return __("Already imported");
  return isRough.value
    ? __("Here's what to expect")
    : __("Import from a website");
});

const actions = computed(() => [
  {
    label: existing.value ? __("Sync now") : __("Start import"),
    variant: "solid",
    loading: isStarting.value,
    disabled: Boolean(urlError(url.value)),
    onClick: start,
  },
]);

async function start() {
  if (urlError(url.value) || isStarting.value) return;
  isStarting.value = true;
  serverError.value = "";
  try {
    if (existing.value) await props.onSync(false, existing.value);
    else if (isRough.value || (await isReady())) await importSite();
    // closed meanwhile, or asking first
    else return;
    open.value = false;
    url.value = "";
    categoryName.value = "";
  } catch (error) {
    serverError.value = getErrorMessage(error);
  } finally {
    isStarting.value = false;
  }
}

async function isReady(): Promise<boolean> {
  existing.value = await call("helpdesk.api.docs_import.find_source", {
    url: address.value,
  });
  if (existing.value) return false;
  isRough.value = !(await hasMarkdown());
  return open.value && !isRough.value;
}

function importSite() {
  return props.onStart(
    address.value,
    categoryName.value.trim() || defaultName.value
  );
}

function hasMarkdown(): Promise<boolean> {
  return call("helpdesk.api.docs_import.has_markdown", {
    url: address.value,
  });
}
</script>
