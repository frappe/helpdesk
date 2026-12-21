<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <div class="flex items-start justify-between gap-4">
        <SettingsBackButton :label="host(source.url)" @click="leave" />
        <Button
          class="shrink-0"
          variant="solid"
          :label="__('Save')"
          :loading="saving"
          :disabled="
            !isDirty || Boolean(urlError || limitError) || !form.category
          "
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
              <!-- Errors sit outside TextInput: its error prop rebuilds the input, which loses focus. -->
              <TextInput
                v-model="form.url"
                type="url"
                placeholder="https://docs.example.com"
                :aria-invalid="Boolean(urlError) || undefined"
              >
                <template #prefix>
                  <span
                    class="lucide-globe size-4 text-ink-gray-5"
                    aria-hidden="true"
                  />
                </template>
              </TextInput>
              <Transition v-bind="FOLD">
                <div v-if="urlError" class="grid grid-rows-[1fr]">
                  <p
                    role="alert"
                    class="overflow-hidden text-p-sm text-ink-red-5"
                  >
                    <span class="block pt-1.5">{{ urlError }}</span>
                  </p>
                </div>
              </Transition>
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Category')"
            :description="__('Drafts land here. You can move them later.')"
          >
            <div class="w-72">
              <Combobox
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
            :title="__('Pages to read')"
            :description="__('The sitemap is the most reliable list.')"
          >
            <div class="w-72">
              <FormControl
                v-model="form.sitemap"
                type="select"
                :options="[
                  { label: __('Sitemap and linked pages'), value: 'Also' },
                  { label: __('Pages in the sitemap'), value: 'Only' },
                  { label: __('Linked pages only'), value: 'Ignore' },
                ]"
              />
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Page limit')"
            :description="__('Up to {0} per crawl.', [maxPages])"
          >
            <div class="w-24">
              <TextInput
                v-model="form.page_limit"
                type="number"
                :aria-invalid="Boolean(limitError) || undefined"
              />
              <Transition v-bind="FOLD">
                <div v-if="limitError" class="grid grid-rows-[1fr]">
                  <p
                    role="alert"
                    class="overflow-hidden text-p-sm text-ink-red-5"
                  >
                    <span class="block pt-1.5">{{ limitError }}</span>
                  </p>
                </div>
              </Transition>
            </div>
          </SettingsRow>
          <SettingsRow
            :title="__('Sync automatically')"
            :description="__('Changed pages are flagged for you to review.')"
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
            :title="__('Skip paths')"
            :description="__('One per line. Use * to match the rest.')"
          >
            <div class="w-72">
              <Textarea
                v-model="form.exclude_paths"
                :rows="2"
                placeholder="/blog/*"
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
  </div>
</template>

<script setup lang="ts">
import CategoryIcon from "../../CategoryIcon.vue";
import SettingsBackButton from "../../../../studio/helpdesk/components/settings/SettingsBackButton.vue";
import { __ } from "../../translation";
import { getErrorMessage, setValues } from "../../utils";
import {
  Button,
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
import {
  FOLD,
  fullUrl,
  host,
  SOURCE,
  type Source,
  urlError as urlErrorOf,
  useWebsiteImportHost,
} from "./websiteImport";

const props = defineProps<{
  source: Source;
}>();

const emit = defineEmits<{ back: []; saved: [] }>();

const form = reactive({
  url: props.source.url,
  category: props.source.category,
  sitemap: props.source.sitemap,
  page_limit: String(props.source.page_limit),
  exclude_paths: props.source.exclude_paths ?? "",
  auto_sync: props.source.auto_sync,
});
const saved = JSON.stringify(form);
const isDirty = computed(() => JSON.stringify(form) !== saved);
const isLeaving = ref(false);
const importHost = useWebsiteImportHost();
watch(isDirty, (now) => importHost.onDirty?.(now));
onBeforeUnmount(() => importHost.onDirty?.(false));

const saving = ref(false);
const serverError = ref("");

const settings = createDocumentResource({
  doctype: "HD Settings",
  name: "HD Settings",
  auto: true,
});
const maxPages = computed(() => settings.doc?.crawl_max_pages ?? 200);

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
  if (!Number.isInteger(limit) || limit < 1) return __("At least 1");
  return limit > maxPages.value ? __("Max {0}", [maxPages.value]) : undefined;
});

function leave() {
  if (isDirty.value) isLeaving.value = true;
  else emit("back");
}

async function save() {
  if (urlError.value || limitError.value) return;
  saving.value = true;
  serverError.value = "";
  try {
    await setValues(SOURCE, props.source.name, {
      ...form,
      url: fullUrl(form.url),
      page_limit: Number(form.page_limit),
    });
    toast.success(__("Settings saved"));
    emit("saved");
  } catch (error) {
    serverError.value = getErrorMessage(error);
  } finally {
    saving.value = false;
  }
}
</script>
