<template>
  <Dialog
    v-model:open="open"
    :title="title"
    :size="step === 'sections' ? 'xl' : 'lg'"
  >
    <p v-if="existingImport" class="text-p-base text-ink-gray-7">
      {{
        __(
          "{0} is in {1}. Sync it to get its new and changed pages, without a second copy.",
          [displayUrl(existingImport.url), existingImport.category_name]
        )
      }}
    </p>
    <ImportSections
      v-else-if="step === 'sections'"
      v-model="sections"
      v-model:is-raising-page-limit="isRaisingPageLimit"
      :site-address="displayUrl(address)"
      :site-index="siteIndex!"
      :category-name="chosenCategory"
      :is-grouped-by-section="isGroupedBySection"
    />
    <HtmlImportNotice v-else-if="step === 'htmlNotice'" :url="address" />
    <div v-else class="space-y-4" @keydown.enter="confirm">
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
        :placeholder="defaultCategory"
        :description="
          __('Content will be imported in the selected category above.')
        "
      />
      <Switch v-model="isGroupedBySection">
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
          :label="existingImport ? __('Sync now') : __('Import')"
          :loading="isStarting"
          :disabled="Boolean(urlError(url)) || hasNoSectionPicked"
          @click="confirm"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import {
  API,
  displayUrl,
  fullUrl,
  siteName,
  type StartImport,
  urlError,
} from "@helpdesk/shared/settings/ArticleImport/articleImport";
import HtmlImportNotice from "@helpdesk/shared/settings/ArticleImport/HtmlImportNotice.vue";
import { runAction } from "@helpdesk/shared/utils";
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
import type { ImportReference } from "./articleImportState";
import {
  limitNeeded,
  raisePageLimit,
  type Section,
  type SiteIndex,
} from "./siteSections";

const SMART_IMPORT_HELP = __(
  "Sorts pages by section. For example, docs.site.com/guide/install goes under the Guide category."
);
const TITLES = {
  sections: __("Choose sections to import"),
  htmlNotice: __("Here's what to expect"),
};
type Step = keyof typeof TITLES;

const props = defineProps<{
  onStart: StartImport;
  onSync: (articleImport: ImportReference) => Promise<void>;
}>();
const open = defineModel<boolean>({ required: true });

const url = ref("");
const categoryName = ref("");
const serverError = ref("");
const isStarting = ref(false);
// What people agree to before the import starts: the sections to read, and that
// a site without Markdown is read from its HTML. Unknown until the site is checked.
const steps = ref<Step[] | null>(null);
const step = computed(() => steps.value?.[0]);
const sections = ref<Section[]>([]);
const siteIndex = ref<SiteIndex | null>(null);
const isGroupedBySection = ref(true);
const isRaisingPageLimit = ref(false);
// the site's earlier import, which is synced instead of copied
const existingImport = ref<ImportReference | null>(null);
watch(open, (isOpen) => {
  if (!isOpen) return;
  steps.value = null;
  sections.value = [];
  isGroupedBySection.value = true;
  isRaisingPageLimit.value = false;
  existingImport.value = null;
  serverError.value = "";
});
watch(url, () => (serverError.value = ""));
const address = computed(() => fullUrl(url.value));
const defaultCategory = computed(() =>
  urlError(url.value) ? "" : siteName(address.value)
);

const chosenCategory = computed(
  () => categoryName.value.trim() || defaultCategory.value
);

const title = computed(() => {
  if (existingImport.value) return __("Already imported");
  return step.value ? TITLES[step.value] : __("Import from a website");
});

const hasNoSectionPicked = computed(
  () =>
    step.value === "sections" &&
    !sections.value.some((section) => section.isPicked)
);
const hasAgreedToEveryStep = computed(
  () => open.value && !existingImport.value && steps.value?.length === 0
);

function confirm() {
  if (urlError(url.value)) return;
  return runAction(confirmStep, {
    busy: isStarting,
    error: serverError,
    fallback: __("Couldn't sync this source"),
  });
}

async function confirmStep() {
  if (!existingImport.value) {
    await showNextStep();
    // closed meanwhile, or the next step asks first
    if (!hasAgreedToEveryStep.value) return;
  }
  await startOrSync();
  open.value = false;
  url.value = "";
  categoryName.value = "";
}

async function showNextStep() {
  if (steps.value) steps.value.shift();
  else await checkSite();
}

function startOrSync() {
  return existingImport.value
    ? props.onSync(existingImport.value)
    : importSite();
}

async function checkSite() {
  const site = { url: address.value };
  existingImport.value = await call(`${API}.find_import`, site);
  if (existingImport.value) return;
  const found: SiteIndex = await call(`${API}.check_site`, site);
  siteIndex.value = found;
  // one section is the whole website
  sections.value =
    found.sections.length > 1
      ? found.sections.map((section) => ({ ...section, isPicked: true }))
      : [];
  steps.value = stepsToConfirm(found);
}

function stepsToConfirm(found: SiteIndex): Step[] {
  const pending: Step[] = [];
  if (sections.value.length) pending.push("sections");
  if (!found.has_markdown) pending.push("htmlNotice");
  return pending;
}

async function importSite() {
  if (isRaisingPageLimit.value) await raiseLimitToFit();
  return props.onStart(address.value, chosenCategory.value, sectionSettings());
}

async function raiseLimitToFit() {
  const needed = limitNeeded(sections.value, siteIndex.value!);
  if (needed) await raisePageLimit(needed);
}

function sectionSettings() {
  const skipped = sections.value.filter((section) => !section.isPicked);
  return {
    group_by_section: isGroupedBySection.value,
    exclude_paths: skipped.map((section) => section.skip_path).join("\n"),
  };
}
</script>
