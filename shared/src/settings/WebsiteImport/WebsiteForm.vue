<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <div class="flex items-start justify-between gap-4">
        <SettingsBackButton :label="title" @click="leave" />
        <Button
          class="shrink-0"
          variant="solid"
          :label="source ? __('Save') : __('Start import')"
          :loading="saving"
          :disabled="!canSave"
          @click="save"
        />
      </div>
    </SettingsHeader>
    <SettingsBody>
      <div class="space-y-8">
        <div class="divide-y divide-outline-gray-1 [&>*]:py-3.5">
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
                :disabled="Boolean(source)"
                :aria-invalid="Boolean(form.url && urlError) || undefined"
              />
              <FieldError :message="form.url ? urlError : undefined" />
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Category')"
            :description="
              source
                ? __('Parsed content is stored in the above selected category.')
                : __('Destination for the draft articles created after import.')
            "
          >
            <div class="w-72">
              <TextInput
                v-if="!source"
                v-model="form.category"
                :placeholder="defaultCategory"
              />
              <TextInput v-else :model-value="source.category_name" disabled />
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
      v-model:open="isLeaving"
      :title="__('Unsaved changes')"
      :message="__('Leave without saving? Your changes will be lost.')"
      :actions="[
        { label: __('Leave'), variant: 'solid', onClick: () => emit('back') },
      ]"
    />
    <Dialog
      v-model:open="isRough"
      :title="__('Here\'s what to expect')"
      :actions="[
        {
          label: __('Start import'),
          variant: 'solid',
          onClick: () => submit(startImport),
        },
      ]"
    >
      <RoughImportNotice :url="address" />
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import FieldError from "./FieldError.vue";
import SettingsBackButton from "../SettingsBackButton.vue";
import { __ } from "../../translation";
import { getErrorMessage, setValues } from "../../utils";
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
import RoughImportNotice from "./RoughImportNotice.vue";
import {
  fullUrl,
  displayUrl,
  siteName,
  SOURCE,
  type Source,
  urlError as urlErrorOf,
  useWebsiteImportHost,
} from "./websiteImport";

/** Without a source, the form starts a new import. */
const props = defineProps<{
  source?: Source;
}>();

const emit = defineEmits<{ back: []; saved: [] }>();

const form = reactive(savedValues());
const isDirty = computed(
  () => JSON.stringify(form) !== JSON.stringify(savedValues())
);

function savedValues() {
  const { source } = props;
  return {
    url: source?.url ?? "",
    // a new import names its category, which may not exist yet
    category: source?.category ?? "",
    include_paths: source?.include_paths ?? "",
    exclude_paths: source?.exclude_paths ?? "",
    auto_sync: source?.auto_sync ?? "Weekly",
  };
}
const isLeaving = ref(false);
const importHost = useWebsiteImportHost();
watch(isDirty, (now) => importHost.onDirty?.(now));
onBeforeUnmount(() => importHost.onDirty?.(false));

const saving = ref(false);
const serverError = ref("");
// a site without Markdown is read from its HTML, which people agree to first
const isRough = ref(false);
const address = computed(() => fullUrl(form.url));
const defaultCategory = computed(() =>
  urlError.value ? "" : siteName(address.value)
);
const title = computed(() => {
  if (!props.source) return __("New import");
  return props.source.category_name || displayUrl(props.source.url);
});

const urlError = computed(() => urlErrorOf(form.url));
const canSave = computed(() => isDirty.value && !urlError.value);

function leave() {
  if (isDirty.value) isLeaving.value = true;
  else emit("back");
}

function save() {
  return submit(props.source ? update : startIfClean);
}

async function submit(action: () => Promise<void>) {
  if (!canSave.value || saving.value) return;
  saving.value = true;
  serverError.value = "";
  try {
    await action();
  } catch (error) {
    serverError.value = getErrorMessage(error);
  } finally {
    saving.value = false;
  }
}

async function update() {
  // the website and its category are fixed once the import exists
  const { url, category, ...settings } = form;
  await setValues(SOURCE, props.source!.name, settings);
  toast.success(__("Import updated"));
  emit("saved");
}

async function startIfClean() {
  isRough.value = !(await call("helpdesk.api.docs_import.has_markdown", {
    url: address.value,
  }));
  if (!isRough.value) await startImport();
}

async function startImport() {
  isRough.value = false;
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
