import { useDevice } from "@/composables";
import { useScreenSize } from "@/composables/screen";
import { useAuthStore } from "@/stores/auth";
import { useUserStore } from "@/stores/user";
import { capture } from "@/telemetry";
import { __ } from "@/translation";
import { addPendingActivity } from "@framework/ui/ActivityTimeline";
import type {
  CommentPayload,
  EmailPayload,
  Recipient,
} from "@framework/ui/components/Composer/index.ts";
import { useOnboarding } from "@framework/ui";
import { createResource, dayjs, toast } from "frappe-ui";
import { showCommentBox, showEmailBox } from "@/pages/ticket/modalStates";
import { computed, type Ref } from "vue";

type Pending = ReturnType<typeof addPendingActivity>;

/**
 * Sends the email reply and the comment. The sent row shows in the timeline at
 * once; the hidden composer keeps the draft until the write lands, so a failed
 * send reopens it intact.
 */
export function useComposerSend(options: {
  doctype: string;
  ticketId: string;
  drafts: {
    emailBody: Ref<string>;
    quotedContent: Ref<string | null>;
    commentBody: Ref<string | null>;
  };
  uploads: {
    isUploading: Readonly<Ref<boolean>>;
    dropUnused: (keep: string) => void;
  };
  outgoingEmails: Readonly<Ref<{ email_account: string; email_id: string }[]>>;
  onEmailSent: () => void;
  onEmailFailed: () => void;
  onCommentSent: () => void;
  onCommentFailed: () => void;
}) {
  const { doctype, ticketId, drafts, uploads, outgoingEmails } = options;
  const { isMac } = useDevice();
  const { isMobileView } = useScreenSize();
  const { updateOnboardingStep } = useOnboarding("helpdesk") ?? {};
  const authStore = useAuthStore();
  const { getUser } = useUserStore();

  let pendingEmail: Pending | null = null;
  let pendingComment: Pending | null = null;

  function addPendingRow(
    type: "email" | "comment",
    sender: string,
    data: Record<string, unknown>
  ) {
    return addPendingActivity(doctype, ticketId, {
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
    pending: Pending | null,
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
      options.onEmailSent();
      if (authStore.isManager) {
        updateOnboardingStep?.("reply_on_ticket");
      }
    },
    onError: () => {
      toast.error(__("Could not send the reply"));
      pendingEmail?.drop();
      pendingEmail = null;
      options.onEmailFailed();
    },
  });

  const sendComment = createResource({
    url: "run_doc_method",
    onSuccess: (res: { message?: string } | string) => {
      resolvePending(pendingComment, "comment", res);
      pendingComment = null;
      capture("comment_added");
      options.onCommentSent();
      if (authStore.isManager) {
        updateOnboardingStep?.("comment_on_ticket");
      }
    },
    onError: () => {
      toast.error(__("Could not add the comment"));
      pendingComment?.drop();
      pendingComment = null;
      options.onCommentFailed();
    },
  });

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
    if (sendMail.loading || uploads.isUploading.value) return;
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
    const sender =
      payload.from || (getUser(authStore.userId)?.email ?? authStore.userId);
    pendingEmail = addPendingRow("email", sender, {
      sender,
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
    uploads.dropUnused(`${payload.body}${drafts.commentBody.value ?? ""}`);
    showEmailBox.value = false;

    sendMail.submit({
      dt: doctype,
      dn: ticketId,
      method: "reply_via_agent",
      args: {
        attachments: payload.attachments.map((file) => file.name),
        from_email: outgoingEmails.value.find(
          (e) => e.email_id === payload.from
        ),
        to: emails(to).join(","),
        cc: emails(cc).join(","),
        bcc: emails(bcc).join(","),
        message: payload.body,
      },
    });
  }

  function onCommentSubmit(payload: CommentPayload) {
    if (sendComment.loading || uploads.isUploading.value) return;
    pendingComment = addPendingRow(
      "comment",
      getUser(authStore.userId)?.email ?? authStore.userId,
      { content: payload.body, attachments: payload.attachments }
    );
    uploads.dropUnused(
      `${payload.body}${drafts.emailBody.value}${
        drafts.quotedContent.value ?? ""
      }`
    );
    showCommentBox.value = false;

    sendComment.submit({
      dt: doctype,
      dn: ticketId,
      method: "new_comment",
      args: {
        content: payload.body,
        attachments: payload.attachments,
      },
    });
  }

  return {
    sendMail,
    sendComment,
    emailSubmitLabel,
    commentSubmitLabel,
    onEmailSubmit,
    onCommentSubmit,
  };
}
