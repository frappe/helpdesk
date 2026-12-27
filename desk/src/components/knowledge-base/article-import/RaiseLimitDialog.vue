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
import { keepDigitsOnly, runAction } from "@helpdesk/shared/utils";
import { Dialog, ErrorMessage, FormControl } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { raisePageLimit, roundUpToTen } from "./siteSections";

const props = defineProps<{
  /** The Page limit of the Article import settings now. */
  pageLimit: number;
  pagesRead: number;
  /** Pages the import saw on the site, when it is known. */
  pagesFound?: number;
  onRaise: () => Promise<void>;
}>();
const open = defineModel<boolean>({ required: true });

// enough for the whole site, with room for a few pages found on the way
const suggestedLimit = computed(() => {
  const isSiteSizeKnown = (props.pagesFound ?? 0) > props.pagesRead;
  return roundUpToTen(
    isSiteSizeKnown ? props.pagesFound! : props.pagesRead * 2
  );
});
const typedLimit = ref<string>();
const limit = computed({
  get: () => typedLimit.value ?? String(suggestedLimit.value),
  set: (value) => (typedLimit.value = String(value)),
});
watch(open, () => {
  typedLimit.value = undefined;
  serverError.value = "";
});

const description = computed(() => {
  const found = props.pagesFound
    ? __("The site has about {0} pages.", [props.pagesFound])
    : "";
  const raises = __(
    "This raises the Page limit in the Article import settings from {0}, for every import.",
    [props.pageLimit]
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

const isRaising = ref(false);
const serverError = ref("");
const actions = computed(() => [
  {
    label: __("Continue"),
    variant: "solid",
    disabled: !isValid.value,
    onClick: raise,
  },
]);

function raise() {
  if (!isValid.value) return;
  return runAction(raiseThenResume, {
    busy: isRaising,
    error: serverError,
    fallback: __("Couldn't save the setting"),
  });
}

async function raiseThenResume() {
  await raisePageLimit(Number(limit.value));
  await props.onRaise();
  open.value = false;
}
</script>
