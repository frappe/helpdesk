<template>
  <div
    v-if="email.loading && !email.data"
    class="flex-1 space-y-4 p-4"
    aria-busy="true"
  >
    <Skeleton class="h-5 w-3/4" />
    <Skeleton class="h-12 w-full" />
    <Skeleton class="h-16 w-full" />
    <Skeleton class="h-24 w-full" />
  </div>

  <div
    v-else-if="email.error || !email.data"
    role="alert"
    class="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center"
  >
    <LucideTriangleAlert class="size-6 text-ink-gray-5" />
    <p class="text-base text-ink-gray-8">
      {{ __("Couldn't open this email") }}
    </p>
    <p class="text-p-sm text-ink-gray-5">
      {{ __("It may have been deleted. Try again, or close this panel.") }}
    </p>
    <Button :label="__('Retry')" @click="email.reload()" />
  </div>

  <div v-else class="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
    <h2 dir="auto" class="break-words text-xl-semibold text-ink-gray-9">
      {{ email.data.subject || __("(No subject)") }}
    </h2>

    <div class="flex gap-3">
      <Avatar size="2xl" :label="senderName" />
      <div class="min-w-0 flex-1 space-y-1">
        <div class="flex items-baseline gap-3">
          <div class="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2">
            <span
              dir="auto"
              class="min-w-0 break-words text-p-base font-semibold text-ink-gray-9"
            >
              {{ senderName }}
            </span>
            <span
              v-if="email.data.sender_full_name"
              class="hidden break-all text-p-sm text-ink-gray-5 sm:inline"
            >
              {{ email.data.sender }}
            </span>
          </div>
          <time class="shrink-0 whitespace-nowrap text-p-xs text-ink-gray-5">
            {{ dayjsLocal(email.data.creation).format("ddd, MMM D, h:mm A") }}
          </time>
        </div>
        <!-- on a phone the address gets its own full line -->
        <div
          v-if="email.data.sender_full_name"
          class="break-all text-p-sm text-ink-gray-5 sm:hidden"
        >
          {{ email.data.sender }}
        </div>
        <div
          v-if="email.data.customer || email.data.blocked"
          class="flex flex-wrap items-center gap-2"
        >
          <span
            v-if="email.data.customer"
            class="flex min-w-0 items-center gap-1.5 text-p-sm text-ink-gray-6"
          >
            <LucideUser class="size-3.5 shrink-0 text-ink-gray-5" />
            <span class="sr-only">{{ __("Customer") }}:</span>
            <span dir="auto" class="break-words">{{
              email.data.customer
            }}</span>
          </span>
          <Badge v-if="email.data.blocked" :label="__('Blocked')" />
        </div>
        <div v-if="recipients.length" class="break-words text-p-sm">
          <span class="text-ink-gray-5">{{ __("To") }}: </span>
          <span class="text-ink-gray-6">{{ shownRecipients.join(", ") }}</span>
          <button
            v-if="recipients.length > 2"
            type="button"
            class="ms-1 text-ink-gray-6 underline"
            :aria-expanded="showAll"
            @click="showAll = !showAll"
          >
            {{
              showAll
                ? __("Show fewer")
                : __("and {0} more", [recipients.length - 2])
            }}
          </button>
        </div>
      </div>
    </div>

    <Alert
      :title="email.data.hold_title"
      :description="email.data.hold_description"
      :primary-action="email.data.blocked ? unblockAction : recoverAction"
      :secondary-action="blockAction"
    />

    <!-- full height: the panel scrolls, not the mail inside it -->
    <EmailContent
      v-if="email.data.content"
      class="!max-h-none"
      :content="email.data.content"
    />
    <p v-else class="text-p-base text-ink-gray-5">
      {{ __("This email has no text.") }}
    </p>

    <ul
      v-if="email.data.attachments.length"
      class="flex flex-wrap gap-2"
      :aria-label="__('Attachments')"
    >
      <li
        v-for="(file, i) in email.data.attachments"
        :key="i"
        class="flex max-w-full items-center gap-2 rounded-4 border px-2.5 py-1.5 text-sm"
      >
        <LucideFile class="size-4 shrink-0 text-ink-gray-5" />
        <span class="truncate text-ink-gray-8" :title="file.file_name">
          {{ file.file_name }}
        </span>
        <span class="shrink-0 text-ink-gray-5">
          {{ formatSize(file.file_size) }}
        </span>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import EmailContent from "@framework/ui/components/ActivityTimeline/EmailContent.vue";
import {
  Alert,
  Avatar,
  Badge,
  Button,
  createResource,
  dayjsLocal,
  Skeleton,
} from "frappe-ui";
import { computed, ref, watch } from "vue";

const props = defineProps<{
  name: string;
  recovering: boolean;
  unblocking: boolean;
  blockedAt: number;
}>();
const emit = defineEmits<{ recover: []; block: []; unblock: [] }>();

const email = createResource({
  url: "helpdesk.api.suspended_email.get_suspended_email",
  params: { name: props.name },
  auto: true,
});

// a block or unblock, from here or the list, may have changed this sender's mark
watch(
  () => props.blockedAt,
  () => email.reload()
);

// the standard button, not Alert's raised one
const actionStyle = { variant: "outline", size: "sm" } as const;

// a blocked sender's mail only offers to unblock them; one with no sender, nothing
const canAct = computed(() => email.data.sender && !email.data.blocked);
const recoverAction = computed(() =>
  canAct.value
    ? {
        ...actionStyle,
        label: __("Recover as ticket"),
        loading: props.recovering,
        onClick: () => emit("recover"),
      }
    : undefined
);
const blockAction = computed(() =>
  canAct.value
    ? {
        size: "sm" as const,
        label: __("Block sender"),
        onClick: () => emit("block"),
      }
    : undefined
);

const unblockAction = computed(() => ({
  ...actionStyle,
  label: __("Unblock sender"),
  loading: props.unblocking,
  onClick: () => emit("unblock"),
}));

const senderName = computed(
  () => email.data.sender_full_name || email.data.sender || __("Unknown sender")
);

// A long recipient list folds so the mail itself stays on screen
const showAll = ref(false);
const recipients = computed<string[]>(() =>
  email.data.to.map(({ name, email: address }) =>
    name ? `${name} <${address}>` : address
  )
);
const shownRecipients = computed(() =>
  showAll.value ? recipients.value : recipients.value.slice(0, 2)
);

const formatSize = (bytes: number) =>
  bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
</script>
