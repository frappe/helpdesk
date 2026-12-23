<template>
  <Dialog v-model:open="open" :title="__('Read more pages')" :actions="actions">
    <div @keydown.enter="raise" @beforeinput="keepDigitsOnly">
      <FormControl
        v-model="limit"
        autofocus
        type="number"
        :label="__('Page limit')"
        :description="description"
      />
    </div>
    <ErrorMessage class="mt-3" :message="serverError || limitError" />
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { getErrorMessage } from "@/utils";
import {
  createDocumentResource,
  Dialog,
  ErrorMessage,
  FormControl,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import { keepDigitsOnly } from "@helpdesk/shared/settings/ArticleImport/articleImport";
import { raisePageLimit } from "./articleImportState";

const props = defineProps<{
  pagesRead: number;
  /** Pages the import saw on the site, when it is known. */
  pagesFound?: number;
  onRaise: () => Promise<void>;
}>();
const open = defineModel<boolean>({ required: true });

const SETTINGS = "HD Settings";
const settings = createDocumentResource({
  doctype: SETTINGS,
  name: SETTINGS,
  auto: true,
});
const maxPages = computed(() => settings.doc?.crawl_max_pages ?? 1000);

// enough for the whole site, with room for a few pages found on the way
const suggested = computed(() => {
  const isKnown = (props.pagesFound ?? 0) > props.pagesRead;
  const pages = isKnown ? props.pagesFound! : props.pagesRead * 2;
  return Math.ceil(pages / 10) * 10;
});
const typed = ref<string>();
const limit = computed({
  get: () => typed.value ?? String(suggested.value),
  set: (value) => (typed.value = String(value)),
});
watch(open, () => {
  typed.value = undefined;
  serverError.value = "";
});

const description = computed(() => {
  const found = props.pagesFound
    ? __("The site has about {0} pages.", [props.pagesFound])
    : "";
  const raises = __(
    "This raises the Page limit in the Article import settings from {0}, for every import.",
    [maxPages.value]
  );
  return `${found} ${raises}`.trim();
});
const limitError = computed(() => {
  const pages = Number(limit.value);
  if (!Number.isInteger(pages)) return __("Enter a whole number");
  return pages <= props.pagesRead
    ? __("Enter more than the {0} pages already read.", [props.pagesRead])
    : "";
});
const isValid = computed(() => !limitError.value);

const isStarting = ref(false);
const serverError = ref("");
const actions = computed(() => [
  {
    label: __("Continue"),
    variant: "solid",
    loading: isStarting.value,
    disabled: !isValid.value,
    onClick: raise,
  },
]);

async function raise() {
  if (!isValid.value || isStarting.value) return;
  isStarting.value = true;
  serverError.value = "";
  try {
    await raiseMost(Number(limit.value));
    await props.onRaise();
    open.value = false;
  } catch (error) {
    serverError.value = getErrorMessage(error);
  } finally {
    isStarting.value = false;
  }
}

async function raiseMost(pages: number) {
  await raisePageLimit(pages);
  settings.reload();
}
</script>
