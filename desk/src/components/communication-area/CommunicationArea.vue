<template>
  <div
    ref="rootRef"
    class="max-sm:w-screen"
    :class="{ 'cursor-ns-resize': isResizing }"
  >
    <!-- minimized pill, the default state, opens the composer window -->
    <div v-show="!windowOpen" class="flex items-center gap-2 px-4 py-3">
      <div
        ref="pillRef"
        role="button"
        tabindex="0"
        class="flex w-full min-w-0 cursor-pointer items-center gap-3 rounded-6 bg-surface-elevation-2 py-1 pl-2 pr-1 text-base text-ink-gray-5 shadow-md hover:bg-surface-elevation-3 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
        @click="openComposer()"
        @keydown.enter.prevent="openComposer()"
        @keydown.space.prevent="openComposer()"
      >
        <Avatar :image="userImage" :label="userName" size="md" />
        <span class="min-w-0 flex-1 truncate py-1 text-left">
          {{ minimizedLabel }}
        </span>
        <TypingIndicator :ticketId="ticketId" />
        <Button
          v-if="!isMobileView"
          variant="ghost"
          class="group hover:bg-transparent active:bg-transparent"
          :label="__('Expand')"
          :tooltip="__('Expand')"
          @click.stop="openFloatingComposer"
        >
          <template #icon>
            <PopOutIcon
              class="size-4 text-ink-gray-5 group-hover:text-ink-gray-8"
            />
          </template>
        </Button>
      </div>
      <div class="flex shrink-0 rounded-6 bg-surface-elevation-2 p-1 shadow-md">
        <Button
          variant="ghost"
          class="group hover:bg-transparent active:bg-transparent"
          :label="channels[otherChannel].label"
          :tooltip="channels[otherChannel].label"
          @click="channel = otherChannel"
        >
          <template #icon>
            <component
              :is="channels[otherChannel].icon"
              class="size-4 text-ink-gray-5 group-hover:text-ink-gray-8"
            />
          </template>
        </Button>
      </div>
    </div>
    <Transition
      :enter-active-class="
        isResizing
          ? ''
          : 'transition-[opacity,transform] duration-100 ease-out motion-reduce:transition-none'
      "
      :enter-from-class="isResizing ? '' : 'opacity-0'"
      @leave="(_, done) => done()"
    >
      <div v-show="windowOpen" class="px-4 pb-3">
        <FloatingWindow
          v-model:mode="windowMode"
          :storage-key="WINDOW_STORAGE_KEY"
          class="ticket-composer-window group/composer"
          :data-composer="ticketId"
          :class="{ 'composer-resized': dockedHeight > 0 && !isMobileView }"
        >
          <!-- header area having switcher and actions left and right respectively -->
          <template #header="{ mode, dock, float }">
            <div
              class="flex w-full items-center justify-between gap-2 px-2.5 py-2"
            >
              <!-- handle to resize in docked state -->
              <div
                v-if="mode === 'docked'"
                role="separator"
                aria-orientation="horizontal"
                tabindex="0"
                class="absolute left-1/2 -top-0.5 z-10 hidden h-6 w-24 -translate-x-1/2 cursor-ns-resize touch-none items-center justify-center rounded-full opacity-60 transition-opacity hover:opacity-100 focus:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3 group-hover/composer:opacity-100 sm:flex"
                :aria-label="__('Resize composer')"
                @pointerdown.stop.prevent="startDockedResize($event)"
                @keydown.up.prevent="resizeDockedBy(16)"
                @keydown.down.prevent="resizeDockedBy(-16)"
              >
                <span class="h-1 w-10 rounded-full bg-surface-gray-4" />
              </div>
              <TabButtons
                :key="tabsKey"
                v-model="channel"
                :options="channelOptions"
                class="[&_[data-slot=tab-buttons]]:ring-1 [&_[data-slot=tab-buttons]]:ring-inset [&_[data-slot=tab-buttons]]:ring-outline-gray-2"
              />
              <div class="min-w-0 flex-1">
                <TypingIndicator :ticketId="ticketId" />
              </div>

              <div class="mr-px flex shrink-0 items-center gap-1">
                <Button
                  v-if="!isMobileView"
                  variant="ghost"
                  :label="mode === 'floating' ? __('Dock') : __('Pop out')"
                  :tooltip="mode === 'floating' ? __('Dock') : __('Pop out')"
                  @click="mode === 'floating' ? dock() : float()"
                >
                  <template #icon>
                    <PopOutIcon :dock="mode === 'floating'" class="size-4" />
                  </template>
                </Button>
                <Button
                  variant="ghost"
                  :label="__('Close')"
                  :tooltip="__('Close')"
                  @click="collapseToPill"
                >
                  <template #icon><LucideX class="size-4" /></template>
                </Button>
              </div>
            </div>
          </template>
          <!-- Esc button and close button minmize and put composer in dockd state-->
          <div
            ref="columnRef"
            class="grid min-h-0 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)]"
            :class="windowMode === 'floating' ? 'h-full' : ''"
            :style="dockedBodyStyle"
            @keydown.esc.capture="onEscape"
          >
            <div
              class="col-start-1 row-start-1 flex min-h-0 min-w-0 flex-col px-[9px] pt-2"
              :class="showEmailBox ? '' : 'invisible'"
            >
              <EmailComposer
                ref="emailComposerRef"
                v-model="emailBody"
                v-model:to="to"
                v-model:cc="cc"
                v-model:bcc="bcc"
                v-model:quoted="quotedContent"
                v-model:from="fromEmail"
                class="min-h-0 flex-1"
                :show-from="hasMultipleSenders"
                :senders="senders"
                :search-recipients="searchRecipients"
                :upload-function="uploadFile"
                :extensions="helpdeskExtensions"
                :toolbar="compactToolbar"
                :placeholder="__('Hi John, we are looking into this issue.')"
                :submit-label="emailSubmitLabel"
                :submitting="sendMail.loading || mediaUploading"
                @submit="onEmailSubmit"
                @remove-attachment="
                  (file) => removeAttachmentFromServer(file.name)
                "
              >
                <template #attachments="{ attachments, remove }">
                  <AttachmentList :attachments="attachments" @remove="remove" />
                </template>
                <template #actions>
                  <Button
                    variant="ghost"
                    size="sm"
                    :label="__('Saved replies')"
                    :tooltip="__('Saved replies')"
                    @click="showSavedRepliesSelectorModal = true"
                  >
                    <template #icon><ZapIcon class="size-4" /></template>
                  </Button>
                </template>
                <!-- Saved reply actions, applied once the reply is sent -->
                <template #footer>
                  <SavedReplyActions
                    ref="savedReplyActionsRef"
                    class="mb-2"
                    :ticket-id="ticketId"
                    :doctype="doctype"
                  />
                </template>
              </EmailComposer>
            </div>
            <div
              class="col-start-1 row-start-1 flex min-h-0 min-w-0 flex-col px-[9px] pt-2"
              :class="showCommentBox ? '' : 'invisible'"
            >
              <CommentComposer
                ref="commentComposerRef"
                v-model="commentBody"
                class="min-h-0 flex-1"
                :mentions="mentionOptions"
                :upload-function="uploadFile"
                :extensions="helpdeskExtensions"
                :toolbar="compactToolbar"
                :placeholder="__('@John could you please look into this?')"
                :submit-label="commentSubmitLabel"
                :submitting="sendComment.loading || mediaUploading"
                @submit="onCommentSubmit"
                @remove-attachment="
                  (file) => removeAttachmentFromServer(file.name)
                "
              >
                <template #attachments="{ attachments, remove }">
                  <AttachmentList :attachments="attachments" @remove="remove" />
                </template>
              </CommentComposer>
            </div>
          </div>
        </FloatingWindow>
      </div>
    </Transition>
    <SavedRepliesSelectorModal
      v-model="showSavedRepliesSelectorModal"
      :doctype="doctype"
      :ticketId="ticketId"
      @apply="applySavedReplies"
    />
  </div>
</template>

<script setup lang="ts">
import {
  AttachmentList,
  SavedRepliesSelectorModal,
  TypingIndicator,
} from "@/components";
import { createDialog } from "@/components/dialogs";
import { CommentIcon } from "@/components/icons";
import { helpdeskExtensions } from "@/components/editor/config";
import SavedReplyActions from "@/components/SavedReplyActions/SavedReplyActions.vue";
import { useDevice } from "@/composables";
import { useTyping } from "@/composables/realtime";
import { useScreenSize } from "@/composables/screen";
import { getUserEmailInfo } from "@/composables/useUserEmailInfo";
import { useUploadTracker } from "@/composables/useUploadTracker";
import {
  replyComposer,
  showCommentBox,
  showEmailBox,
  toggleCommentBox,
  toggleEmailBox,
} from "@/pages/ticket/modalStates";
import { useAgentStore } from "@/stores/agent";
import { useAuthStore } from "@/stores/auth";
import { useUserStore } from "@/stores/user";
import { capture } from "@/telemetry";
import { __ } from "@/translation";
import { RenderedSavedReply, ReplyPayload, TicketSymbol } from "@/types";
import {
  htmlToText,
  isContentEmpty,
  removeAttachmentFromServer,
  uploadFunction,
} from "@/utils";
import type {
  CommentPayload,
  EmailPayload,
  MentionOption,
  Recipient,
} from "@framework/ui/components/Composer/index.ts";
import {
  CommentComposer,
  EmailComposer,
  compactToolbar,
} from "@framework/ui/components/Composer/index.ts";
import { addPendingActivity } from "@framework/ui/ActivityTimeline";
import { useShortcut } from "@helpdesk/shared/shortcuts";
import { onClickOutside, useStorage } from "@vueuse/core";
import { Avatar, TabButtons, createResource, dayjs, toast } from "frappe-ui";
import { FloatingWindow, type WindowMode } from "frappe-ui/experimental";
import { useOnboarding } from "@framework/ui";
import { storeToRefs } from "pinia";
import {
  computed,
  inject,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import LucideMail from "~icons/lucide/mail";
import LucideX from "~icons/lucide/x";
import ZapIcon from "~icons/lucide/zap";
import {
  nameRecipients,
  searchRecipients,
  toRecipientList,
} from "./recipients";
import PopOutIcon from "./PopOutIcon.vue";
import { useDockedResize } from "./useDockedResize";
import { useModeTransition } from "./useModeTransition";

const ticket = inject(TicketSymbol)!;

const props = withDefaults(
  defineProps<{
    ticketId: string;
    doctype?: string;
  }>(),
  { doctype: "HD Ticket" }
);

const emit = defineEmits(["update"]);

const { isMac } = useDevice();
const { isMobileView } = useScreenSize();
const { updateOnboardingStep } = useOnboarding("helpdesk") ?? {};
const authStore = useAuthStore();
const { isManager, userImage, userName } = authStore;
const { getUser } = useUserStore();
const { onUserType, cleanup } = useTyping(props.ticketId);

const rootRef = ref<HTMLElement | null>(null);
const pillRef = ref<HTMLElement | null>(null);
const columnRef = ref<HTMLElement | null>(null);
const emailComposerRef = ref<InstanceType<typeof EmailComposer> | null>(null);
const commentComposerRef = ref<InstanceType<typeof CommentComposer> | null>(
  null
);
const savedReplyActionsRef = ref<InstanceType<typeof SavedReplyActions>>();

// ─── Drafts & signature ──────────────────────────────────────
// declared first, the channel table and the pill read these
const cachedEmail = useStorage<string | null>(
  "emailBoxContent" + props.ticketId,
  null
);
const emailBody = ref<string>(cachedEmail.value ?? "");
const quotedContent = useStorage<string | null>(
  "quotedEmailBoxContent" + props.ticketId,
  null
);
const emailSignature = ref<string | null>(null);
const commentBody = useStorage<string | null>(
  "commentBoxContent" + props.ticketId,
  null
);

function isOnlySignature(content: string | null) {
  if (!content || !emailSignature.value) return false;
  return htmlToText(content) === htmlToText(emailSignature.value);
}

const hasTypedEmail = computed(
  () => !isContentEmpty(emailBody.value) && !isOnlySignature(emailBody.value)
);
const hasEmailDraft = computed(
  () => hasTypedEmail.value || !!quotedContent.value
);
const hasCommentDraft = computed(() => !isContentEmpty(commentBody.value));

const userResource = getUserEmailInfo();

watch(
  () => userResource.data,
  (data: { email_signature?: string } | null) => {
    if (!data?.email_signature) return;
    emailSignature.value = `<br>${data.email_signature}`;
    if (isOnlySignature(cachedEmail.value)) {
      cachedEmail.value = null;
    }
    if (isContentEmpty(emailBody.value) && !quotedContent.value) {
      emailBody.value = emailSignature.value;
    }
  },
  { immediate: true }
);

watch(emailBody, (value, oldValue) => {
  // the signature fills an empty editor on load and on every reply, dont treat that as typing
  if (value !== oldValue && hasTypedEmail.value) {
    onUserType();
  }

  if (!value) {
    savedReplyActionsRef.value?.clear();
  }
  cachedEmail.value = isOnlySignature(value) ? null : value || null;
});

watch(commentBody, (value, oldValue) => {
  if (value !== oldValue && value) {
    onUserType();
  }
});

// ─── Window state ─────────────────────────────────────────────
const windowOpen = computed(() => showEmailBox.value || showCommentBox.value);
const windowMode = ref<WindowMode>("docked");
const lastWindowMode = useStorage<WindowMode>("composerWindowMode", "docked");

// a closed composer must not restore as floating
const WINDOW_STORAGE_KEY = "composerWindow";
const savedWindow = localStorage.getItem(WINDOW_STORAGE_KEY);
if (savedWindow && !windowOpen.value) {
  localStorage.setItem(
    WINDOW_STORAGE_KEY,
    JSON.stringify({ ...JSON.parse(savedWindow), mode: "docked" })
  );
}
// remount so the tab indicator is measured unscaled
const tabsKey = ref(0);

useModeTransition(
  windowMode,
  () =>
    document.querySelector<HTMLElement>(
      `.ticket-composer-window[data-composer="${props.ticketId}"]`
    ),
  () => pillRef.value,
  () => tabsKey.value++
);

// preserve last state while reopening
watch(windowOpen, (open) => {
  if (!open) {
    lastWindowMode.value = windowMode.value;
    windowMode.value = "docked";
    return;
  }
  windowMode.value = isMobileView.value ? "docked" : lastWindowMode.value;
  if (windowMode.value === "docked") nextTick(growFromPill);
});

// if mobile view switch to docked
watch([isMobileView, windowMode], ([mobile, mode]) => {
  if (mobile && mode !== "docked") {
    windowMode.value = "docked";
  }
});

function closeComposer() {
  showEmailBox.value = false;
  showCommentBox.value = false;
}

//handles unexpected closing in case a popover is open
function onEscape(event: KeyboardEvent) {
  event.stopPropagation();
  if (!document.querySelector("[data-slot='content'][data-state='open']")) {
    collapseToPill();
    return;
  }
  window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
}

// hand focus to the pill, an open recipient list only closes once focus moves away
async function collapseToPill() {
  if (windowMode.value === "docked") await shrinkToPill();
  else closeComposer();
  nextTick(() => pillRef.value?.focus());
}

// ─── Channel & pill ───────────────────────────────────────────
type Channel = "email" | "comment";

const channels = {
  email: {
    box: showEmailBox,
    label: __("Email"),
    icon: LucideMail,
    composer: emailComposerRef,
    hasDraft: hasEmailDraft,
  },
  comment: {
    box: showCommentBox,
    label: __("Comment"),
    icon: CommentIcon,
    composer: commentComposerRef,
    hasDraft: hasCommentDraft,
  },
};

const channelOptions = (Object.keys(channels) as Channel[]).map((value) => ({
  label: channels[value].label,
  value,
}));

const channel = computed({
  get: (): Channel => (showCommentBox.value ? "comment" : "email"),
  set: (value: Channel) => {
    showEmailBox.value = value === "email";
    showCommentBox.value = value === "comment";
  },
});

function otherOf(name: Channel): Channel {
  return name === "email" ? "comment" : "email";
}

// The channel the agent last had open, kept per ticket like the drafts.
const lastChannel = useStorage<Channel>(
  "composerChannel" + props.ticketId,
  "email"
);

// Opening a channel records it and focuses its composer.
for (const [name, { box, composer }] of Object.entries(channels)) {
  watch(box, (open) => {
    if (!open) return;
    lastChannel.value = name as Channel;
    nextTick(() => composer.value?.focus());
  });
}

// Reopen where the agent left off, unless only the other channel holds a draft.
const nextChannel = computed<Channel>(() => {
  const last = lastChannel.value;
  const other = otherOf(last);
  return !channels[last].hasDraft.value && channels[other].hasDraft.value
    ? other
    : last;
});
const otherChannel = computed(() => otherOf(nextChannel.value));

function openComposer() {
  channel.value = nextChannel.value;
}

// Pops straight out; an already open window keeps its channel.
function openFloatingComposer() {
  lastWindowMode.value = "floating";
  if (!windowOpen.value) openComposer();
  windowMode.value = "floating";
}

const minimizedLabel = computed(() => {
  let draft: string | null = null;
  if (nextChannel.value === "comment") {
    draft = commentBody.value;
  } else if (hasEmailDraft.value) {
    // Quoted-only drafts (reply started, nothing typed) preview the quote.
    draft = hasTypedEmail.value ? emailBody.value : quotedContent.value;
  }
  if (sendMail.loading || sendComment.loading) return __("Sending…");
  const preview = draft ? htmlToText(draft).trim() : "";
  return preview || __("Send a reply");
});

// ─── Docked-height resize ─────────────────────────────────────
const {
  dockedHeight,
  dockedBodyStyle,
  isResizing,
  justResized,
  startDockedResize,
  resizeDockedBy,
  shrinkToPill,
  growFromPill,
} = useDockedResize({
  windowMode,
  column: columnRef,
  root: rootRef,
  onCollapse: closeComposer,
});

// ─── Sender identities ────────────────────────────────────────
const fromEmail = useStorage<string>("from-email", "");

const outgoingEmails = computed<{ email_account: string; email_id: string }[]>(
  () => userResource.data?.outgoing_emails ?? []
);

const senders = computed<Recipient[]>(() => {
  if (!outgoingEmails.value.length) return [];
  if (
    outgoingEmails.value.length === 1 &&
    outgoingEmails.value[0].email_id === userResource.data?.email
  )
    return [];
  return outgoingEmails.value.map((e) => ({
    label: e.email_account + " <" + e.email_id + ">",
    email: e.email_id,
  }));
});

const hasMultipleSenders = computed(() => senders.value.length > 1);

watch(
  senders,
  (options) => {
    if (!options.find((option) => option.email === fromEmail.value)) {
      fromEmail.value = options.length ? options[0].email : "";
    }
  },
  { immediate: true }
);

// ─── Recipients ───────────────────────────────────────────────
const to = ref<Recipient[]>([]);
const cc = ref<Recipient[]>([]);
const bcc = ref<Recipient[]>([]);

// ─── Attachments ──────────────────────────────────────────────
const { isUploading: mediaUploading, track, dropUnused } = useUploadTracker();

// `options` carries the editor's signal and progress callback, which drive the
// upload's progress ring and its cancel button. The paperclip passes none: its
// files are sent as attachments, so they stay out of the tracker's cleanup.
function uploadFile(
  file: File,
  options?: { signal?: AbortSignal; onProgress?: (p: unknown) => void }
) {
  const upload = uploadFunction(
    file,
    props.doctype,
    props.ticketId,
    true,
    options
  );
  return options ? track(upload) : upload;
}

// ─── Saved replies ────────────────────────────────────────────
const showSavedRepliesSelectorModal = ref(false);

/** A reply is only replaced when another one is already applied. */
function applySavedReplies(reply: RenderedSavedReply) {
  const staged = savedReplyActionsRef.value?.stagedSummary();
  if (!staged) {
    insertSavedReply(reply);
    return;
  }
  createDialog({
    title: __("Replace saved reply"),
    message: __(
      'Applying "{0}" discards the reply you have now, along with its {1} action(s).',
      [reply.title, staged.count]
    ),
    actions: [
      { label: __("Cancel") },
      {
        label: __("Replace"),
        variant: "solid",
        onClick: ({ close }: { close: () => void }) => {
          replaceSavedReply(reply);
          close();
        },
      },
    ],
  });
}

/** First reply of a draft: added to whatever the agent has already written. */
function insertSavedReply(reply: RenderedSavedReply) {
  const editor = emailComposerRef.value?.editor;
  if (!editor) return;
  editor.chain().focus("start").insertContent(reply.message).run();
  savedReplyActionsRef.value?.add(reply);
}

/** Confirmed replace: the new reply's body and actions stand alone. */
function replaceSavedReply(reply: RenderedSavedReply) {
  emailBody.value = reply.message + (emailSignature.value ?? "");
  savedReplyActionsRef.value?.add(reply);
  nextTick(() => emailComposerRef.value?.focus());
}

// ─── Email Helpers ───────────────────────────────────────────────
// The sent row shows in the timeline at once; the hidden composer keeps the
// draft until the write lands, so a failed send reopens it intact.
let pendingEmail: ReturnType<typeof addPendingActivity> | null = null;
let pendingComment: ReturnType<typeof addPendingActivity> | null = null;

function addPendingRow(
  type: "email" | "comment",
  sender: string,
  data: Record<string, unknown>
) {
  return addPendingActivity(props.doctype, props.ticketId, {
    type,
    timestamp: dayjs().format("YYYY-MM-DD HH:mm:ss"),
    author: {
      email: sender,
      // the users list may still be a stub with a guessed name and no avatar
      fullname: authStore.userName,
      image:
        sender === getUser(authStore.userId)?.email
          ? authStore.userImage
          : undefined,
    },
    data: { name: "", ...data },
  });
}

/** run_doc_method answers with the whole body, since it always carries `docs`. */
function resolvePending(
  pending: ReturnType<typeof addPendingActivity> | null,
  type: "email" | "comment",
  res: { message?: string } | string
) {
  const name = typeof res === "string" ? res : res?.message;
  // unkeyed, the pending row would outlive the real one
  name ? pending?.resolve(`${type}:${name}`) : pending?.drop();
}

const sendMail = createResource({
  url: "run_doc_method",
  debounce: 300,
  onSuccess: (res: { message?: string } | string) => {
    resolvePending(pendingEmail, "email", res);
    pendingEmail = null;
    savedReplyActionsRef.value?.submit();
    // reset() clears the to/cc/bcc models itself, so re-seed after it.
    emailComposerRef.value?.reset();
    resetRecipients();
    emailBody.value = emailSignature.value ?? "";
    emit("update");
    if (isManager) {
      updateOnboardingStep?.("reply_on_ticket");
    }
  },
  onError: () => {
    toast.error(__("Could not send the reply"));
    pendingEmail?.drop();
    pendingEmail = null;
    channel.value = "email";
  },
});

function resetRecipients() {
  to.value = toRecipientList([ticket.value.doc?.raised_by]);
  cc.value = [];
  bcc.value = [];
  nameRecipients(to);
}
resetRecipients();

function replyToEmail(data: ReplyPayload) {
  const wasComposing = showEmailBox.value;
  showCommentBox.value = false;
  showEmailBox.value = true;

  to.value = toRecipientList(data.to);
  cc.value = toRecipientList(data.cc);
  bcc.value = toRecipientList(data.bcc);
  nameRecipients(to, cc, bcc);

  // Plain-text emails (e.g. Thunderbird) have no HTML tags, so their
  // newlines/spacing would be lost in the quoted block.
  let body = data.content;
  const parsed = new DOMParser().parseFromString(body, "text/html");
  if (parsed.body.children.length === 0) {
    body = `<div style="white-space: pre-wrap; line-height: 1.5">${parsed.body.innerHTML}</div>`;
  }
  quotedContent.value = body;
  if (wasComposing) return;

  nextTick(() => {
    emailBody.value = emailSignature.value ?? "";
    emailComposerRef.value?.focus();
  });
}

// ─── Comment Helpers ──────────────────────────────────────────────────
const agentStore = useAgentStore();
const { dropdown } = storeToRefs(agentStore);
const mentionOptions = computed<MentionOption[]>(() => dropdown.value ?? []);

const sendComment = createResource({
  url: "run_doc_method",
  onSuccess: (res: { message?: string } | string) => {
    resolvePending(pendingComment, "comment", res);
    pendingComment = null;
    capture("comment_added");
    commentComposerRef.value?.reset();
    emit("update");
    if (isManager) {
      updateOnboardingStep?.("comment_on_ticket");
    }
  },
  onError: () => {
    toast.error(__("Could not add the comment"));
    pendingComment?.drop();
    pendingComment = null;
    channel.value = "comment";
  },
});

// ─── Sending ──────────────────────────────────────────────────
// Short on mobile, shortcut hint on desktop, the progressive form while busy.
function submitLabel(verb: string, busy: string, loading: boolean) {
  if (loading) return busy;
  if (isMobileView.value) return verb;
  return isMac ? `${verb} (⌘ + ⏎)` : `${verb} (Ctrl + ⏎)`;
}

const emailSubmitLabel = computed(() =>
  submitLabel(__("Send"), __("Sending"), sendMail.loading)
);

const commentSubmitLabel = computed(() =>
  submitLabel(__("Comment"), __("Commenting"), sendComment.loading)
);

function onEmailSubmit(payload: EmailPayload) {
  // the keyboard shortcut reaches here past the disabled button
  if (sendMail.loading || mediaUploading.value) return;
  const { to, cc, bcc } = payload;
  if (!to.length && !cc.length && !bcc.length) {
    toast.warning(
      __(
        "Email has no recipients. Please add at least one recipient (To, Cc, or Bcc) before sending."
      )
    );
    return;
  }

  const emails = (list: Recipient[]) => list.map((r) => r.email);
  pendingEmail?.drop();
  pendingEmail = addPendingRow("email", payload.from || authStore.userId, {
    sender: payload.from || authStore.userId,
    to: emails(to).join(", "),
    cc: emails(cc).join(", "),
    bcc: emails(bcc).join(", "),
    content: payload.body,
    attachments: payload.attachments.map((file) => ({
      file_url: file.file_url,
      file_name: file.file_name,
      is_private: file.is_private,
    })),
  });
  dropUnused(`${payload.body}${commentBody.value ?? ""}`);
  showEmailBox.value = false;

  sendMail.submit({
    dt: props.doctype,
    dn: props.ticketId,
    method: "reply_via_agent",
    args: {
      attachments: payload.attachments.map((file) => file.name),
      from_email: outgoingEmails.value.find((e) => e.email_id === payload.from),
      to: emails(to).join(","),
      cc: emails(cc).join(","),
      bcc: emails(bcc).join(","),
      message: payload.body,
    },
  });
}

function onCommentSubmit(payload: CommentPayload) {
  if (sendComment.loading || mediaUploading.value) return;
  pendingComment = addPendingRow(
    "comment",
    getUser(authStore.userId)?.email ?? authStore.userId,
    { content: payload.body, attachments: payload.attachments }
  );
  dropUnused(`${payload.body}${emailBody.value}${quotedContent.value ?? ""}`);
  showCommentBox.value = false;

  sendComment.submit({
    dt: props.doctype,
    dn: props.ticketId,
    method: "new_comment",
    args: {
      content: payload.body,
      attachments: payload.attachments,
    },
  });
}

// ─── Shortcuts ───────────────────────────────
useShortcut("r", () => {
  toggleEmailBox();
});
useShortcut("c", () => {
  toggleCommentBox();
});
useShortcut("e", () => {
  openFloatingComposer();
});

// Overlays and controls that live outside the composer but belong to it.
const IGNORED_SELECTORS = [
  ".activity-timeline",
  ".tippy-content",
  ".PopoverContent",
  '[role="dialog"]',
  '[role="presentation"]',
  '[role="menu"]',
  ".dialog-overlay",
  "[data-reka-popper-content-wrapper]",
  // the editor's table and selection menus are teleported to the body
  '[data-slot="table-menu"]',
  '[data-slot="table-size-picker"]',
  '[data-slot="bubble-menu"]',
  '[data-slot="floating-menu"]',
  // Grammarly suggestions appear outside the box, allow them to stop collapsing.
  "grammarly-extension",
  "grammarly-popups",
  "[data-grammarly-part]",
];

function isIgnored(event: Event): boolean {
  const target = event.target as HTMLElement | null;
  return Boolean(target?.closest?.(IGNORED_SELECTORS.join(", ")));
}

onClickOutside(
  rootRef,
  (event) => {
    // only the docked composer closes on outside clicks, a floating one sits outside the page flow
    if (windowMode.value !== "docked") return;
    if (justResized.value) return;
    if (isIgnored(event)) return;
    shrinkToPill();
  },
  {
    ignore: IGNORED_SELECTORS,
  }
);

onMounted(() => {
  // Published for the command palette, which opens the email box itself
  // before inserting. See modalStates.ts.
  replyComposer.value = applySavedReplies;
  agentStore.loadOnce();
});

onBeforeUnmount(() => {
  replyComposer.value = null;
  cleanup();
  // the saved drafts still reference what they show, so only what they dropped goes
  dropUnused(
    `${emailBody.value}${quotedContent.value ?? ""}${commentBody.value ?? ""}`
  );
  if (isContentEmpty(commentBody.value)) {
    localStorage.removeItem("commentBoxContent" + props.ticketId);
  }
});

defineExpose({
  replyToEmail,
  toggleEmailBox,
  toggleCommentBox,
});
</script>

<style>
.ticket-composer-window[data-state="docked"] {
  border: 1px solid var(--outline-gray-2);
}

/* stretch the composer's full-width dividers across the column's 9px inset */
.ticket-composer-window[data-state] .composer-body {
  margin-inline: -9px;
  padding-inline: calc(0.625rem + 9px);
}

.ticket-composer-window[data-state]
  div:has(> .composer-body)
  > div:first-child
  > .border-b:last-child {
  margin-left: calc(-0.625rem - 9px);
  margin-right: calc(-0.25rem - 9px);
}

.ticket-composer-window[data-state="floating"] .composer-body {
  max-height: none;
}

/* Docked state the composer CC and BCC rows grow the window upwards. */
.ticket-composer-window.composer-resized[data-state="docked"] .composer-body {
  max-height: none;
  flex: 1 1 auto;
  height: var(--composer-body-height);
}
</style>
