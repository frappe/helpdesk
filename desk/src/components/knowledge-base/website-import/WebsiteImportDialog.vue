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
    <ImportSections
      v-else-if="step === 'sections'"
      v-model="sections"
      :website="displayUrl(address)"
      :site-index="siteIndex!"
      :category-name="chosenCategory"
      :is-sorted="isSorted"
    />
    <RoughImportNotice v-else-if="step === 'rough'" :url="address" />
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
      <Switch
        v-model="isSorted"
        :label="__('Create subcategories')"
        :description="
          __('One for each section of the site, like Guide or API.')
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
import type { ImportSettings } from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { call, Dialog, ErrorMessage, FormControl, Switch } from "frappe-ui";
import { computed, ref, watch } from "vue";
import ImportSections from "./ImportSections.vue";
import {
  type ImportedSite,
  type Section,
  type SiteIndex,
} from "./websiteImportState";

const API = "helpdesk.api.docs_import";
const TITLES = {
  sections: __("Choose sections to import"),
  rough: __("Here's what to expect"),
};

const props = defineProps<{
  onStart: (
    url: string,
    categoryName: string,
    settings?: Partial<ImportSettings>
  ) => Promise<void>;
  onSync: (resume: boolean, site: ImportedSite) => Promise<void>;
}>();
const open = defineModel<boolean>({ required: true });

const url = ref("");
const categoryName = ref("");
const serverError = ref("");
const isStarting = ref(false);
// What people agree to before the import starts: the sections to read, and that
// a site without Markdown is read from its HTML. Empty until the site is checked.
const steps = ref<(keyof typeof TITLES)[] | null>(null);
const step = computed(() => steps.value?.[0]);
const sections = ref<Section[]>([]);
const siteIndex = ref<SiteIndex | null>(null);
const isSorted = ref(true);
// the site's earlier import, which is synced instead of copied
const existing = ref<ImportedSite | null>(null);
watch(open, (isOpen) => {
  if (!isOpen) return;
  steps.value = null;
  sections.value = [];
  isSorted.value = true;
  existing.value = null;
  serverError.value = "";
});
watch(url, () => (serverError.value = ""));
const address = computed(() => fullUrl(url.value));
const defaultName = computed(() =>
  urlError(url.value) ? "" : siteName(address.value)
);

const chosenCategory = computed(
  () => categoryName.value.trim() || defaultName.value
);

const title = computed(() => {
  if (existing.value) return __("Already imported");
  return step.value ? TITLES[step.value] : __("Import from a website");
});

const actions = computed(() => [
  {
    label: existing.value ? __("Sync now") : __("Start import"),
    variant: "solid",
    loading: isStarting.value,
    disabled: Boolean(urlError(url.value)) || hasNoSectionPicked.value,
    onClick: start,
  },
]);

async function start() {
  if (urlError(url.value) || isStarting.value) return;
  isStarting.value = true;
  serverError.value = "";
  try {
    if (existing.value) await props.onSync(false, existing.value);
    else if (await isReady()) await importSite();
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

const hasNoSectionPicked = computed(
  () => step.value === "sections" && !sections.value.some((each) => each.picked)
);

async function isReady(): Promise<boolean> {
  if (steps.value) steps.value.shift();
  else await checkSite();
  return open.value && !existing.value && !steps.value?.length;
}

async function checkSite() {
  const site = { url: address.value };
  existing.value = await call(`${API}.find_source`, site);
  if (existing.value) return;
  const [hasMarkdown, found] = await Promise.all([
    call(`${API}.has_markdown`, site),
    call(`${API}.find_sections`, site),
  ]);
  siteIndex.value = found;
  // one section is the whole website
  sections.value =
    found.sections.length > 1 ? found.sections.map(asPicked) : [];
  steps.value = [
    ...(sections.value.length ? (["sections"] as const) : []),
    ...(hasMarkdown ? [] : (["rough"] as const)),
  ];
}

function asPicked(section: Omit<Section, "picked">): Section {
  return { ...section, picked: true };
}

function importSite() {
  return props.onStart(address.value, chosenCategory.value, sectionSettings());
}

function sectionSettings() {
  const skipped = sections.value.filter((each) => !each.picked);
  return {
    group_by_section: isSorted.value,
    exclude_paths: skipped.map((each) => each.skip_path).join("\n"),
  };
}
</script>
