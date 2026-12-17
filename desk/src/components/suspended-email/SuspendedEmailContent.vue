<template>
  <div
    v-if="!email.data && !email.error"
    class="flex-1 space-y-4 p-4"
    aria-busy="true"
  >
    <Skeleton class="h-5 w-3/4" />
    <Skeleton class="h-12 w-full" />
    <Skeleton class="h-16 w-full" />
    <Skeleton class="h-24 w-full" />
  </div>

  <div v-else-if="email.error" role="alert" class="relative flex-1">
    <EmptyState
      variant="badge"
      :icon="LucideTriangleAlert"
      :title="__('Couldn\'t open this email')"
      :description="
        __('It may have been deleted. Try again, or pick another email.')
      "
      :actions="[
        {
          label: __('Retry'),
          iconLeft: 'lucide-refresh-cw',
          onClick: () => email.reload(),
        },
      ]"
    />
  </div>

  <div v-else class="flex min-h-0 flex-1 flex-col overflow-y-auto">
    <div class="shrink-0 border-b px-7 pb-4 pt-6">
      <h2 dir="auto" class="break-words text-xl-medium text-ink-gray-9">
        {{ email.data.subject || __("(No subject)") }}
      </h2>

      <div class="mt-5 flex items-center gap-3">
        <Avatar size="2xl" :label="senderName" />
        <div class="min-w-0 flex-1">
          <div class="flex items-baseline gap-3">
            <span
              dir="auto"
              class="min-w-0 flex-1 break-words text-p-base-medium text-ink-gray-9"
            >
              {{ senderName }}
            </span>
            <TimeAgo
              :timestamp="email.data.creation"
              class="shrink-0 text-sm"
            />
          </div>
          <!-- its own full line, so a long address is not squeezed beside the date -->
          <div
            v-if="email.data.sender_full_name"
            class="text-p-sm text-ink-gray-5 [overflow-wrap:anywhere]"
          >
            {{ email.data.sender }}
          </div>
          <div
            v-if="recipients.length"
            class="flex items-center gap-1 text-p-sm text-ink-gray-6"
          >
            <span class="truncate">{{ __("to {0}", [shownRecipients]) }}</span>
            <span v-if="otherCount > 0" class="shrink-0">{{
              otherCount === 1
                ? __("and 1 other")
                : __("and {0} others", [otherCount])
            }}</span>
            <Popover side="bottom" align="start">
              <template #trigger="{ open }">
                <Button size="xs" variant="ghost" :label="__('Show details')">
                  <template #icon>
                    <LucideChevronDown
                      class="size-3.5 transition-transform duration-200 motion-reduce:transition-none"
                      :class="{ 'rotate-180': open }"
                      aria-hidden="true"
                    />
                  </template>
                </Button>
              </template>
              <dl
                class="grid w-[26rem] max-w-[calc(100vw-2rem)] grid-cols-[auto_minmax(0,1fr)] gap-x-5 gap-y-2.5 p-4 text-p-sm"
              >
                <template v-for="row in details" :key="row.label">
                  <dt class="text-ink-gray-5">{{ row.label }}</dt>
                  <dd
                    dir="auto"
                    class="text-ink-gray-8 [overflow-wrap:anywhere]"
                  >
                    {{ row.value }}
                  </dd>
                </template>
              </dl>
            </Popover>
          </div>
        </div>
      </div>

      <section
        class="-mx-3 mt-5 rounded-4 bg-surface-gray-2 px-3"
        :aria-label="email.data.hold_title"
      >
        <div
          class="flex h-9 cursor-pointer select-none items-center gap-2"
          @click="isHoldOpen = !isHoldOpen"
        >
          <LucideTriangleAlert
            class="size-4 shrink-0 text-ink-amber-6"
            aria-hidden="true"
          />
          <p class="min-w-0 flex-1 truncate text-sm-medium text-ink-gray-8">
            {{ email.data.hold_title }}
          </p>
          <Button
            class="-me-2"
            variant="ghost"
            size="xs"
            :label="isHoldOpen ? __('Hide') : __('Show')"
            :aria-expanded="isHoldOpen"
            aria-controls="hold-details"
          >
            <template #icon>
              <LucideChevronDown
                class="size-3.5 transition-transform duration-200 motion-reduce:transition-none"
                :class="{ 'rotate-180': isHoldOpen }"
                aria-hidden="true"
              />
            </template>
          </Button>
        </div>
        <div
          id="hold-details"
          class="grid transition-[grid-template-rows] duration-200 ease-out motion-reduce:transition-none"
          :class="isHoldOpen ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'"
          :inert="!isHoldOpen"
        >
          <div class="min-h-0 overflow-hidden">
            <p
              class="text-p-sm text-ink-gray-6 transition-opacity duration-200 motion-reduce:transition-none"
              :class="isHoldOpen ? 'opacity-100' : 'opacity-0'"
            >
              {{ email.data.hold_description }}
            </p>
            <div v-if="$slots.actions" class="flex flex-wrap gap-2 pb-3 pt-2.5">
              <slot name="actions" />
            </div>
            <div v-else class="pb-3" />
          </div>
        </div>
      </section>
    </div>

    <div ref="scroller" class="min-h-40 flex-1 overflow-y-auto px-7 pb-10 pt-2">
      <EmailContent
        v-if="email.data.content"
        class="!max-h-none [&>iframe]:!max-h-none"
        :content="plainTextToHtml(email.data.content)"
      />
      <p v-else class="mt-3 text-p-base text-ink-gray-5">
        {{ __("This email has no text.") }}
      </p>

      <section
        v-if="email.data.attachments.length"
        class="mt-8"
        :aria-label="__('Attachments')"
      >
        <p class="text-sm text-ink-gray-5">{{ __("Attachments") }}</p>
        <ul
          class="-mx-3 mt-2 divide-y divide-outline-gray-1 rounded-4 border border-outline-gray-1"
        >
          <li
            v-for="file in email.data.attachments"
            :key="file.name"
            class="flex h-9 items-center gap-2 px-3"
          >
            <LucidePaperclip
              class="size-4 shrink-0 text-ink-gray-5"
              aria-hidden="true"
            />
            <span
              class="min-w-0 flex-1 truncate text-sm text-ink-gray-7"
              :title="file.file_name"
            >
              {{ file.file_name }}
            </span>
            <span
              v-if="file.file_size"
              class="shrink-0 text-sm tabular-nums text-ink-gray-5"
            >
              {{ formatBytes(file.file_size) }}
            </span>
          </li>
        </ul>
        <p class="mt-2 text-p-sm text-ink-gray-5">
          {{ __("Recover the email to open its attachments.") }}
        </p>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import { __ } from "@/translation";
import { dateFormat } from "@/utils";
import { plainTextToHtml } from "@helpdesk/shared/utils";
import EmailContent from "@framework/ui/components/ActivityTimeline/EmailContent.vue";
import TimeAgo from "@framework/ui/components/ActivityTimeline/TimeAgo.vue";
import { formatBytes } from "@framework/ui/components/FileUpload/useUploader";
import { Avatar, Button, createResource, Popover, Skeleton } from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";

const props = defineProps<{ name: string }>();

// the shown mail stays until the next one arrives, so moving between mails does not flash
const email = createResource({
  url: "helpdesk.api.suspended_email.get_suspended_email",
  makeParams: () => ({ name: props.name }),
  auto: true,
});

watch(
  () => props.name,
  () => {
    // a slower answer for the mail before must not replace this one
    email.abort();
    email.reload();
  }
);

// the page's actions act on `name`, so they wait, disabled, for its mail to be the one shown
const isShown = computed(() => email.data?.name === props.name);
defineExpose({ email, isShown });

const isHoldOpen = ref(false);
const scroller = ref<HTMLElement>();
watch(
  () => email.data?.name,
  () => {
    isHoldOpen.value = false;
    scroller.value?.scrollTo({ top: 0 });
  }
);

const senderName = computed(
  () => email.data.sender_full_name || email.data.sender || __("Unknown sender")
);

const recipients = computed<string[]>(() => [
  ...email.data.to,
  ...email.data.cc,
]);

// the first two, then the rest as a count, so the line never wraps
const shownRecipients = computed(() => recipients.value.slice(0, 2).join(", "));
const otherCount = computed(() => recipients.value.length - 2);

const details = computed(() =>
  [
    {
      label: __("from"),
      value: email.data.sender_full_name
        ? `${email.data.sender_full_name} <${email.data.sender}>`
        : email.data.sender,
    },
    { label: __("to"), value: email.data.to.join(", ") },
    { label: __("cc"), value: email.data.cc.join(", ") },
    { label: __("subject"), value: email.data.subject },
    {
      label: __("date"),
      value: dateFormat(email.data.creation, "ddd, MMM D, YYYY · h:mm A"),
    },
  ].filter((row) => row.value)
);
</script>
