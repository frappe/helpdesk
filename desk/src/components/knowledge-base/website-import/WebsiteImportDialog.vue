<template>
  <Dialog
    v-model:open="open"
    :title="title"
    :size="step === 'sections' ? 'xl' : 'lg'"
  >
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
      v-model:raises-limit="raisesLimit"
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
        :description="__('Link of content source which you want to import.')"
      />
      <FormControl
        v-model="categoryName"
        :label="__('Category')"
        :placeholder="defaultName"
        :description="
          __('Content will be imported in the selected category above.')
        "
      />
      <Switch v-model="isSorted">
        <template #label>
          <span class="flex items-center gap-1.5">
            {{ __("Smart import") }}
            <HoverCard :hover-delay="250" side="right">
              <template #trigger>
                <span
                  class="lucide-info size-3.5 cursor-pointer text-ink-gray-5"
                />
              </template>
              <p
                class="max-w-64 rounded-5 bg-surface-base p-2.5 text-p-sm text-ink-gray-6"
              >
                {{ SMART_IMPORT_HELP }}
              </p>
            </HoverCard>
          </span>
        </template>
      </Switch>
    </div>
    <ErrorMessage
      class="mt-4"
      :message="serverError || (url && urlError(url))"
    />
    <template #actions>
      <div class="flex justify-end">
        <Button
          variant="solid"
          :label="existing ? __('Sync now') : __('Start import')"
          :loading="isStarting"
          :disabled="Boolean(urlError(url)) || hasNoSectionPicked"
          @click="start"
        />
      </div>
    </template>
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
import {
  Button,
  call,
  Dialog,
  ErrorMessage,
  FormControl,
  HoverCard,
  Switch,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import ImportSections from "./ImportSections.vue";
import {
  limitNeeded,
  raisePageLimit,
  type ImportedSite,
  type Section,
  type SiteIndex,
} from "./websiteImportState";

const API = "helpdesk.api.docs_import";
const SMART_IMPORT_HELP = __(
  "Sorts pages by section. For example, docs.site.com/guide/install goes under the Guide category."
);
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
const raisesLimit = ref(false);
// the site's earlier import, which is synced instead of copied
const existing = ref<ImportedSite | null>(null);
watch(open, (isOpen) => {
  if (!isOpen) return;
  steps.value = null;
  sections.value = [];
  isSorted.value = true;
  raisesLimit.value = false;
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

async function importSite() {
  if (raisesLimit.value) await raiseLimitToFit();
  return props.onStart(address.value, chosenCategory.value, sectionSettings());
}

async function raiseLimitToFit() {
  const needed = limitNeeded(sections.value, siteIndex.value!);
  if (needed) await raisePageLimit(needed);
}

function sectionSettings() {
  const skipped = sections.value.filter((each) => !each.picked);
  return {
    group_by_section: isSorted.value,
    exclude_paths: skipped.map((each) => each.skip_path).join("\n"),
  };
}
</script>
