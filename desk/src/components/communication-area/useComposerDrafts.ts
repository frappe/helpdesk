import { htmlToText, isContentEmpty } from "@/utils";
import { useStorage } from "@vueuse/core";
import { computed, ref, watch } from "vue";

/**
 * The email, quoted reply and comment being written on a ticket, kept in
 * local storage so a reload keeps them. The agent's signature fills an empty
 * email but never counts as a draft on its own.
 */
export function useComposerDrafts(options: {
  ticketId: string;
  userResource: { data: { email_signature?: string } | null };
  onTyping: () => void;
  onEmailCleared: () => void;
}) {
  const { ticketId, userResource, onTyping, onEmailCleared } = options;

  const cachedEmail = useStorage<string | null>(
    "emailBoxContent" + ticketId,
    null
  );
  const emailBody = ref<string>(cachedEmail.value ?? "");
  const quotedContent = useStorage<string | null>(
    "quotedEmailBoxContent" + ticketId,
    null
  );
  const emailSignature = ref<string | null>(null);
  const commentBody = useStorage<string | null>(
    "commentBoxContent" + ticketId,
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

  watch(
    () => userResource.data,
    (data) => {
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
      onTyping();
    }
    if (!value) {
      onEmailCleared();
    }
    cachedEmail.value = isOnlySignature(value) ? null : value || null;
  });

  watch(commentBody, (value, oldValue) => {
    if (value !== oldValue && value) {
      onTyping();
    }
  });

  return {
    emailBody,
    quotedContent,
    commentBody,
    emailSignature,
    hasTypedEmail,
    hasEmailDraft,
    hasCommentDraft,
  };
}
