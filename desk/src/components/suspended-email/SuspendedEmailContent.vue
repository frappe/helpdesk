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

  <div
    v-else
    ref="scroller"
    class="min-h-0 flex-1 space-y-4 overflow-y-auto p-4"
  >
    <!-- px-3: the article lines up with the text inside the Alert -->
    <h2 dir="auto" class="break-words px-3 text-xl-semibold text-ink-gray-9">
      {{ email.data.subject || __("(No subject)") }}
    </h2>

    <div class="flex gap-3 px-3 pb-1">
      <Avatar size="2xl" :label="senderName" />
      <div class="min-w-0 flex-1 space-y-1.5">
        <div class="flex items-baseline gap-3">
          <span
            dir="auto"
            class="min-w-0 flex-1 break-words text-p-base font-semibold text-ink-gray-9"
          >
            {{ senderName }}
          </span>
          <TimeAgo :timestamp="email.data.creation" class="shrink-0 text-sm" />
        </div>
        <!-- its own full line, so a long address is not squeezed beside the date -->
        <div
          v-if="email.data.sender_full_name"
          class="text-p-sm text-ink-gray-5 [overflow-wrap:anywhere]"
        >
          {{ email.data.sender }}
        </div>
        <div
          v-if="email.data.customer || email.data.blocked"
          class="flex flex-wrap items-center gap-2 pt-1"
        >
          <span
            v-if="email.data.customer"
            class="flex min-w-0 items-center gap-1.5 text-p-sm text-ink-gray-6"
          >
            <LucideBuilding2 class="size-3.5 shrink-0 text-ink-gray-5" />
            <span class="sr-only">{{ __("Customer") }}:</span>
            <span dir="auto" class="break-words">{{
              email.data.customer
            }}</span>
          </span>
          <!-- first in its row, it pulls out so its text lines up with the name -->
          <Badge
            v-if="email.data.blocked"
            class="first:-ms-1.5"
            :label="__('Blocked')"
          />
        </div>
        <div
          v-if="recipients.length"
          class="flex items-start gap-1.5 break-words text-p-sm"
        >
          <span class="shrink-0 text-ink-gray-5">{{ __("To") }}:</span>
          <span class="min-w-0 text-ink-gray-6"
            >{{ shownRecipients.join(", ") }}
            <Button
              v-if="recipients.length > 2"
              class="ms-1"
              variant="ghost"
              size="sm"
              :label="
                showAll
                  ? __('Show fewer')
                  : __('and {0} more', [recipients.length - 2])
              "
              :aria-expanded="showAll"
              @click="showAll = !showAll"
          /></span>
        </div>
      </div>
    </div>

    <Alert
      theme="amber"
      :title="email.data.hold_title"
      :description="holdDescription"
      :primary-action="email.data.blocked ? unblockAction : recoverAction"
      :secondary-action="blockAction"
    />

    <!-- full height: the panel scrolls, not the mail inside it -->
    <EmailContent
      v-if="email.data.content"
      class="!max-h-none px-3"
      :content="email.data.content"
    />
    <p v-else class="px-3 text-p-base text-ink-gray-5">
      {{ __("This email has no text.") }}
    </p>

    <!-- no url and no pointer: the chips show the files are there but do not react -->
    <div
      v-if="email.data.attachments.length"
      class="pointer-events-none flex select-none flex-wrap gap-2"
      :aria-label="__('Attachments')"
    >
      <AttachmentItem
        v-for="file in email.data.attachments"
        :key="file.name"
        :label="file.file_name"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { AttachmentItem } from "@/components";
import { __ } from "@/translation";
import EmailContent from "@framework/ui/components/ActivityTimeline/EmailContent.vue";
import TimeAgo from "@framework/ui/components/ActivityTimeline/TimeAgo.vue";
import {
  Alert,
  Avatar,
  Badge,
  Button,
  createResource,
  Skeleton,
} from "frappe-ui";
import { computed, ref, watch } from "vue";

const props = defineProps<{
  name: string;
  recovering: boolean;
  unblocking: boolean;
  blockedAt: number;
  canManage: boolean;
}>();
const emit = defineEmits<{
  recover: [];
  block: [address: string];
  unblock: [address: string];
}>();

// the shown mail stays until the next one arrives, so moving between mails does not flash
const email = createResource({
  url: "helpdesk.api.suspended_email.get_suspended_email",
  makeParams: () => ({ name: props.name }),
  auto: true,
});

// a block or unblock, from here or the list, may have changed this sender's mark
watch(
  () => [props.name, props.blockedAt],
  () => email.reload()
);

// the actions act on `name`, so they wait, disabled, for its mail to be the one shown
const isShown = computed(() => email.data?.name === props.name);

const scroller = ref<HTMLElement>();
watch(
  () => email.data?.name,
  () => {
    showAll.value = false;
    scroller.value?.scrollTo({ top: 0 });
  }
);

// the standard button, not Alert's raised one
const actionStyle = computed(() => ({
  variant: "outline" as const,
  size: "sm" as const,
  disabled: !isShown.value,
}));

// a blocked sender's mail only offers to unblock them; one with no sender, nothing
// the same words on every held mail, after why it was held
const holdDescription = computed(
  () =>
    `${email.data.hold_description} ${__(
      "Images, scripts and attachments are blocked in held emails."
    )}`
);
const canAct = computed(
  () => props.canManage && email.data.sender && !email.data.blocked
);
const recoverAction = computed(() =>
  canAct.value
    ? {
        ...actionStyle.value,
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
        disabled: !isShown.value,
        label: __("Block sender"),
        onClick: () => emit("block", email.data.sender),
      }
    : undefined
);

const unblockAction = computed(() =>
  props.canManage
    ? {
        ...actionStyle.value,
        label: __("Unblock sender"),
        loading: props.unblocking,
        onClick: () => emit("unblock", email.data.sender),
      }
    : undefined
);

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
</script>
