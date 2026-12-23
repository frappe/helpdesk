<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <div class="flex items-start justify-between gap-4">
        <SettingsBackButton :label="title" @click="leave" />
        <Button
          class="shrink-0"
          variant="solid"
          :label="articleImport ? __('Save') : __('Import')"
          :loading="isSaving"
          :disabled="!canSave"
          @click="save"
        />
      </div>
    </SettingsHeader>
    <SettingsBody>
      <div class="space-y-8">
        <div class="divide-y divide-outline-gray-1">
          <SettingsRow
            :title="__('Website')"
            :description="
              __('Link of content source which you want to import.')
            "
          >
            <div class="w-72">
              <TextInput
                v-model="form.url"
                type="url"
                placeholder="https://docs.example.com"
                :disabled="Boolean(articleImport)"
                :aria-invalid="Boolean(form.url && urlProblem) || undefined"
              />
              <ErrorMessage
                class="mt-1.5"
                :message="form.url ? urlProblem : undefined"
              />
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Category')"
            :description="
              articleImport
                ? __('Parsed content is stored in the above selected category.')
                : __('Destination for the draft articles created after import.')
            "
          >
            <div class="w-72">
              <TextInput
                v-if="!articleImport"
                v-model="form.category"
                :placeholder="defaultCategory"
              />
              <TextInput
                v-else
                :model-value="articleImport.category_name"
                disabled
              />
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Sync automatically')"
            :description="
              __('Automatically sync your articles on a weekly or daily basis.')
            "
          >
            <div class="w-72">
              <FormControl
                v-model="form.auto_sync"
                type="select"
                :options="[
                  { label: __('Every week'), value: 'Weekly' },
                  { label: __('Every day'), value: 'Daily' },
                  { label: __('Off'), value: 'Off' },
                ]"
              />
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Include paths')"
            :description="
              __(
                'To import only part of the site, type what those page links have in common, like /guide/. One per line. Leave empty to import everything.'
              )
            "
          >
            <div class="w-72">
              <Textarea
                v-model="form.include_paths"
                :rows="2"
                placeholder="/guide/"
                class="font-mono"
              />
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Skip paths')"
            :description="
              __(
                'To leave pages out, type what their links have in common, like /blog/. One per line.'
              )
            "
          >
            <div class="w-72">
              <Textarea
                v-model="form.exclude_paths"
                :rows="2"
                placeholder="/blog/"
                class="font-mono"
              />
            </div>
          </SettingsRow>
        </div>

        <ErrorMessage :message="serverError" />
      </div>
    </SettingsBody>
    <Dialog
      v-model:open="isConfirmingHtmlImport"
      :title="__('Here\'s what to expect')"
      :actions="[
        {
          label: __('Import'),
          variant: 'solid',
          onClick: () => submit(startImport),
        },
      ]"
    >
      <HtmlImportNotice :url="address" />
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import SettingsBackButton from "../SettingsBackButton.vue";
import { __ } from "../../translation";
import { askConfirm, runAction, setValues } from "../../utils";
import {
  Button,
  call,
  Dialog,
  ErrorMessage,
  FormControl,
  SettingsBody,
  SettingsHeader,
  SettingsRow,
  Textarea,
  TextInput,
  toast,
} from "frappe-ui";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import HtmlImportNotice from "./HtmlImportNotice.vue";
import {
  API,
  ARTICLE_IMPORT,
  type ArticleImport,
  displayUrl,
  fullUrl,
  siteName,
  urlError,
  useArticleImportHost,
} from "./articleImport";

/** Without an import, the form starts a new import. */
const props = defineProps<{
  articleImport?: ArticleImport;
}>();

const emit = defineEmits<{ back: []; saved: [] }>();

const form = reactive(savedForm());
const isDirty = computed(
  () => JSON.stringify(form) !== JSON.stringify(savedForm())
);

function savedForm() {
  const { articleImport } = props;
  return {
    url: articleImport?.url ?? "",
    // a new import names its category, which may not exist yet
    category: articleImport?.category ?? "",
    include_paths: articleImport?.include_paths ?? "",
    exclude_paths: articleImport?.exclude_paths ?? "",
    auto_sync: articleImport?.auto_sync ?? "Weekly",
  };
}
const importHost = useArticleImportHost();
watch(isDirty, (now) => importHost.onDirty?.(now));
onBeforeUnmount(() => importHost.onDirty?.(false));

const isSaving = ref(false);
const serverError = ref("");
// a site without Markdown is read from its HTML, which people agree to first
const isConfirmingHtmlImport = ref(false);
const address = computed(() => fullUrl(form.url));
const urlProblem = computed(() => urlError(form.url));
const defaultCategory = computed(() =>
  urlProblem.value ? "" : siteName(address.value)
);
const title = computed(() => {
  if (!props.articleImport) return __("New import");
  return (
    props.articleImport.category_name || displayUrl(props.articleImport.url)
  );
});
const canSave = computed(() => isDirty.value && !urlProblem.value);

function leave() {
  if (isDirty.value) confirmLeave();
  else emit("back");
}

function confirmLeave() {
  askConfirm({
    title: __("Unsaved changes"),
    message: __("Leave without saving? Your changes will be lost."),
    label: __("Leave"),
    action: () => emit("back"),
  });
}

function save() {
  return submit(props.articleImport ? update : startOrConfirmHtmlImport);
}

function submit(action: () => Promise<void>) {
  if (!canSave.value) return;
  const fallback = props.articleImport
    ? __("Couldn't save the setting")
    : __("Couldn't sync this source");
  return runAction(action, { busy: isSaving, error: serverError, fallback });
}

async function update() {
  // the website and its category are fixed once the import exists
  const { url, category, ...settings } = form;
  await setValues(ARTICLE_IMPORT, props.articleImport!.name, settings);
  toast.success(__("Import updated"));
  emit("saved");
}

async function startOrConfirmHtmlImport() {
  const hasMarkdown = await call(`${API}.has_markdown`, { url: address.value });
  isConfirmingHtmlImport.value = !hasMarkdown;
  if (hasMarkdown) await startImport();
}

async function startImport() {
  isConfirmingHtmlImport.value = false;
  const { url, category, ...settings } = form;
  await importHost.startImport!(
    address.value,
    category.trim() || defaultCategory.value,
    settings
  );
  toast.success(__("Import started"));
  emit("saved");
}
</script>
