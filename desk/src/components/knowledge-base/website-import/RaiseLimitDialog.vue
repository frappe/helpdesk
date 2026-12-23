<template>
  <Dialog v-model:open="open" :title="__('Read more pages')" :actions="actions">
    <div @keydown.enter="raise">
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

const props = defineProps<{
  pagesRead: number;
  /** Pages the import saw on the site, when it is known. */
  pagesFound?: number;
  onRaise: (limit: number) => Promise<void>;
}>();
const open = defineModel<boolean>({ required: true });

const settings = createDocumentResource({
  doctype: "HD Settings",
  name: "HD Settings",
  auto: true,
});
const maxPages = computed(() => settings.doc?.crawl_max_pages ?? 1000);

// enough for the whole site, with room for a few pages found on the way
const suggested = computed(() => {
  const isKnown = (props.pagesFound ?? 0) > props.pagesRead;
  const pages = isKnown ? props.pagesFound! : props.pagesRead * 2;
  return Math.min(Math.ceil(pages / 10) * 10, maxPages.value);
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
  if (props.pagesRead >= maxPages.value)
    return __(
      "{0} pages is the most an import can read. Raise Pages per sync in Settings, under Docs import, to read more.",
      [maxPages.value]
    );
  const most = __("An import can read up to {0}.", [maxPages.value]);
  if (!props.pagesFound) return most;
  return `${__("The site has about {0} pages.", [props.pagesFound])} ${most}`;
});
const limitError = computed(() => {
  // the description already says there is no more to raise
  if (props.pagesRead >= maxPages.value) return "";
  const pages = Number(limit.value);
  if (!Number.isInteger(pages)) return __("Enter a whole number");
  if (pages <= props.pagesRead)
    return __("Enter more than the {0} pages already read.", [props.pagesRead]);
  return pages > maxPages.value
    ? __("Enter {0} or less.", [maxPages.value])
    : "";
});
const isValid = computed(
  () => props.pagesRead < maxPages.value && !limitError.value
);

const isStarting = ref(false);
const serverError = ref("");
const actions = computed(() => [
  {
    label: __("Continue import"),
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
    await props.onRaise(Number(limit.value));
    open.value = false;
  } catch (error) {
    serverError.value = getErrorMessage(error);
  } finally {
    isStarting.value = false;
  }
}
</script>
