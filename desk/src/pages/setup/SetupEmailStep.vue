<template>
  <section class="space-y-8">
    <div class="space-y-1.5">
      <h1 class="text-2xl-semibold text-ink-gray-9">
        {{ __("Connect your support email") }}
      </h1>
      <p class="text-p-base text-ink-gray-6">
        {{ __("Emails sent to this mailbox become tickets in Helpdesk.") }}
      </p>
    </div>

    <Transition v-bind="reveal">
      <div v-if="!setup.mailbox" key="providers">
        <EmailAccounts
          ref="panel"
          doctype="HD Ticket"
          guided
          @created="onCreated"
        />
      </div>

      <div v-else key="connected" class="space-y-4">
        <div
          class="flex items-center gap-3 rounded-5 border border-outline-gray-1 bg-surface-elevation-1 p-3"
        >
          <div
            class="flex size-9 shrink-0 items-center justify-center rounded-4 bg-surface-gray-2 text-ink-gray-7"
          >
            <img
              v-if="mailboxLogo"
              :src="mailboxLogo"
              alt=""
              class="size-5 object-contain"
            />
            <LucideMail v-else class="size-4" aria-hidden="true" />
          </div>
          <div class="min-w-0 flex-1">
            <p
              class="truncate text-base text-ink-gray-8"
              :title="setup.mailbox.address"
            >
              {{ setup.mailbox.address }}
            </p>
            <p class="text-sm text-ink-gray-5">{{ __("Incoming mail") }}</p>
          </div>
          <Badge :label="__('Connected')" theme="green" variant="subtle" />
        </div>

        <Banner
          v-if="setup.mailbox.receiveOnly"
          theme="amber"
          :title="__('Connected for receiving only')"
          :description="
            defaultOutgoing.data?.email_id
              ? __(
                  'Microsoft doesn\'t let personal Outlook.com mailboxes send email from other apps. Replies go out from {0}.',
                  [defaultOutgoing.data.email_id]
                )
              : __(
                  'Microsoft doesn\'t let personal Outlook.com mailboxes send email from other apps. Replies go out from your default outgoing account.'
                )
          "
        />

        <div
          class="rounded-5 border border-outline-gray-1 p-4"
          aria-live="polite"
        >
          <div class="flex items-start gap-3">
            <span class="mt-0.5 flex size-4 shrink-0">
              <LucideCircleCheck
                v-if="ready"
                class="size-4 text-ink-green-5"
                aria-hidden="true"
              />
              <Spinner v-else class="size-4 text-ink-gray-5" />
            </span>
            <div class="min-w-0 flex-1">
              <Transition
                mode="out-in"
                enter-active-class="transition duration-300 ease-out motion-reduce:transition-none"
                enter-from-class="opacity-0 translate-y-1"
                leave-active-class="transition duration-200 ease-in motion-reduce:transition-none"
                leave-to-class="opacity-0 -translate-y-1"
              >
                <p
                  :key="ready ? 'ready' : phase"
                  class="text-base text-ink-gray-8"
                >
                  {{ ready ? __("Emails queued for import") : PHASES[phase] }}
                </p>
              </Transition>
              <div
                class="grid transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none"
                :class="
                  ready
                    ? 'grid-rows-[1fr] opacity-100'
                    : 'grid-rows-[0fr] opacity-0'
                "
              >
                <div class="min-h-0 overflow-hidden">
                  <p class="truncate pt-0.5 text-p-sm text-ink-gray-5">
                    {{
                      __(
                        "Tickets will arrive shortly. You can proceed with the setup."
                      )
                    }}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Transition>

    <Transition v-bind="reveal">
      <Alert
        v-if="confirmSkip"
        ref="skipQuestion"
        key="confirm-skip"
        :title="__('Skip email for now?')"
        :description="
          __(
            'Without a connected mailbox, no tickets will be created from email. You can connect one from Settings.'
          )
        "
        :icon="false"
        :primary-action="{
          label: __('Connect email'),
          variant: 'solid',
          onClick: () => (confirmSkip = false),
        }"
        :secondary-action="{
          label: __('Skip anyway'),
          onClick: skipEmail,
        }"
      />
      <div
        v-else-if="setup.mailbox || screen === 'providers'"
        key="actions"
        class="flex items-center justify-end gap-2"
      >
        <Button
          v-if="!setup.mailbox"
          :label="__('Set up later')"
          @click="confirmSkip = true"
        />
        <Button
          v-if="setup.mailbox"
          variant="solid"
          theme="gray"
          :label="__('Continue')"
          @click="next()"
        />
      </div>
    </Transition>
  </section>
</template>

<script setup lang="ts">
import { capture } from "@/telemetry";
import { __ } from "@/translation";
import { useOnboarding } from "@framework/ui";
import { EmailAccounts, type EmailAccount } from "@framework/ui/EmailAccounts";
import { Alert, Badge, Button, Spinner, createResource } from "frappe-ui";
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import Banner from "@framework/ui/components/EmailAccounts/Banner.vue";
import {
  isConnectedResult,
  serviceOf,
} from "@framework/ui/components/EmailAccounts/services";
import { IMPORT_PHASES, useSetupFlow } from "./setup";

const PHASES = [
  __("Knocking on your inbox…"),
  __("Turning emails into tickets…"),
  __("Starting the SLA clocks…"),
];

const {
  importPhase: phase,
  next,
  reportError,
  setStepBack,
  setup,
} = useSetupFlow();
const ready = computed(() => phase.value >= IMPORT_PHASES);
const { updateOnboardingStep } = useOnboarding("helpdesk") ?? {};
const mailboxLogo = computed(
  () => setup.mailbox && serviceOf({ service: setup.mailbox.service }).logo
);
const reveal = {
  enterActiveClass:
    "transition duration-300 ease-out motion-reduce:transition-none",
  enterFromClass: "opacity-0 translate-y-1",
  leaveActiveClass: "hidden",
};
const panel = ref<InstanceType<typeof EmailAccounts> | null>(null);
const screen = computed(() => panel.value?.screen ?? "providers");
const defaultOutgoing = createResource({
  url: "frappe.client.get_value",
  params: {
    doctype: "Email Account",
    filters: { default_outgoing: 1 },
    fieldname: "email_id",
  },
});

// The panel takes the sign-in result off the URL as it mounts.
const signInResult = new URL(window.location.href).searchParams.get(
  "email_oauth"
);
if (signInResult && !isConnectedResult(signInResult))
  reportError("email_sign_in", signInResult);

setStepBack({
  canGoBack: () => screen.value !== "providers",
  back: () => panel.value?.back(),
});
onUnmounted(() => setStepBack(null));

const confirmSkip = ref(false);
// Opening a provider leaves the list, so the question under it no longer applies.
watch(screen, () => {
  confirmSkip.value = false;
  document.querySelector("[data-slot=setup-flow-scroll]")?.scrollTo({ top: 0 });
});
// On a short screen the question opens below the fold; the step scrolls to show it.
const skipQuestion = ref<{ $el: HTMLElement } | null>(null);
watch(confirmSkip, async (open) => {
  if (!open) return;
  await nextTick();
  skipQuestion.value?.$el?.scrollIntoView({
    block: "nearest",
    behavior: "smooth",
  });
});

/** Drops the Team step first, so SetupFlow sees Email as the last step and finishes. */
async function skipEmail() {
  setup.emailSkipped = true;
  await nextTick();
  next({ skipped: true });
}

function onCreated(service: string, account?: EmailAccount) {
  if (!account)
    throw new Error(`No Email Account for the new ${service} mailbox`);
  const receiveOnly = !account.enable_outgoing;
  setup.mailbox = {
    name: account.name,
    address: account.email_id,
    service: account.service,
    receiveOnly,
  };
  if (receiveOnly) defaultOutgoing.fetch();
  updateOnboardingStep?.("setup_email_account");
  capture("email_account_created", {
    data: {
      source: "setup",
      service: service || "Custom",
      receive_only: receiveOnly,
    },
  });
}
</script>
