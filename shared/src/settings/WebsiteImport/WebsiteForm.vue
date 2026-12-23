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
            :description="__('Usually the home page of your docs.')"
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
                ? __('Drafts land here. You can move them later.')
                : __('Where the drafts go. A new name makes a new category.')
            "
          >
            <div class="w-72">
              <TextInput
                v-if="!source"
                v-model="form.category"
                :placeholder="defaultCategory"
              />
              <Combobox
                v-else
                v-model="form.category"
                class="w-full"
                :options="categoryOptions"
                :placeholder="__('Pick a category')"
              >
                <template #item-prefix="{ item }">
                  <CategoryIcon
                    :icon="item.categoryIcon"
                    class="size-4 text-ink-gray-6"
                  />
                </template>
              </Combobox>
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Page limit')"
            :description="__('The most pages one sync reads.')"
          >
            <div class="w-24">
              <TextInput
                v-model="form.page_limit"
                type="number"
                :aria-invalid="Boolean(limitError) || undefined"
              />
              <FieldError :message="limitError" />
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Sync automatically')"
            :description="
              __('New pages become drafts. Unedited drafts are updated.')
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
                'One per line. Only pages whose address contains the text are read. * matches anything. Leave empty to read every page.'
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
                'One per line. A page is skipped if its address contains the text. * matches anything.'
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
import CategoryIcon from "../../CategoryIcon.vue";
import FieldError from "./FieldError.vue";
import SettingsBackButton from "../SettingsBackButton.vue";
import { __ } from "../../translation";
import { getErrorMessage, setValues } from "../../utils";
import {
  Button,
  call,
  Combobox,
  createDocumentResource,
  createListResource,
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
  NEW_PAGE_LIMIT,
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

const settings = createDocumentResource({
  doctype: "HD Settings",
  name: "HD Settings",
  auto: true,
});
const maxPages = computed(() => settings.doc?.crawl_max_pages ?? 1000);

const form = reactive(savedValues());
const isDirty = computed(
  () => JSON.stringify(form) !== JSON.stringify(savedValues())
);
// the cap loads after the form opens, and may be under a new import's limit
watch(maxPages, () => {
  if (!props.source) form.page_limit = savedValues().page_limit;
});

function savedValues() {
  const { source } = props;
  return {
    url: source?.url ?? "",
    // a new import names its category, which may not exist yet
    category: source?.category ?? "",
    page_limit: String(
      source?.page_limit ?? Math.min(NEW_PAGE_LIMIT, maxPages.value)
    ),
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

const categories = createListResource({
  doctype: "HD Article Category",
  fields: ["name", "category_name", "icon"],
  orderBy: "category_name asc",
  pageLength: 999,
  auto: true,
});
const categoryOptions = computed(() =>
  (categories.data || []).map((row) => ({
    label: row.category_name,
    value: row.name,
    categoryIcon: row.icon,
  }))
);

const urlError = computed(() => urlErrorOf(form.url));
const limitError = computed(() => {
  const limit = Number(form.page_limit);
  if (!Number.isInteger(limit)) return __("Enter a whole number");
  if (limit < 1) return __("At least 1");
  // a cap lowered since must not block the other settings
  if (form.page_limit === savedValues().page_limit) return undefined;
  return limit > maxPages.value ? __("Max {0}", [maxPages.value]) : undefined;
});
const canSave = computed(() => {
  if (!isDirty.value || urlError.value || limitError.value) return false;
  return !props.source || Boolean(form.category);
});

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
  // the website is fixed once the import exists
  const { url, ...settings } = form;
  await setValues(SOURCE, props.source!.name, {
    ...settings,
    page_limit: Number(form.page_limit),
  });
  toast.success(__("Settings saved"));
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
    { ...settings, page_limit: Number(form.page_limit) }
  );
  emit("saved");
}
</script>
