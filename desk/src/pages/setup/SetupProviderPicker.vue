<template>
  <Transition v-bind="swap" @before-enter="enter">
    <div v-if="screen === 'picker'" key="picker" class="space-y-4">
      <Banner
        v-if="failure"
        :theme="failure.cancelled ? 'gray' : 'red'"
        :title="
          failure.mailbox
            ? __('Couldn\'t connect {0}', [failure.mailbox])
            : __('Couldn\'t connect your mailbox')
        "
        :description="failure.message"
        dismissible
        @dismiss="failure = null"
      >
        <template v-if="failure.adminApproval" #actions>
          <Button
            :label="__('Show what your admin needs')"
            @click="openGmail(failure.mailbox || '', false, true)"
          />
        </template>
      </Banner>

      <div
        role="group"
        :aria-label="__('Choose your email provider')"
        class="grid grid-cols-1 gap-2 sm:grid-cols-2"
      >
        <Button
          v-for="p in PROVIDERS"
          :key="p.service"
          variant="outline"
          class="[height:auto] [justify-content:start] px-3 py-2.5 hover:border-outline-gray-4"
          :loading="connecting === p.service"
          :disabled="!!connecting && connecting !== p.service"
          @click="choose(p)"
        >
          <span class="flex w-full min-w-0 items-center gap-3 text-left">
            <img
              v-if="p.logo"
              :src="p.logo"
              alt=""
              class="size-6 shrink-0 object-contain"
            />
            <LucideMail v-else class="size-6 shrink-0 text-ink-gray-6" />
            <span class="min-w-0">
              <span class="block truncate text-base text-ink-gray-8">
                {{ p.label }}
              </span>
              <span class="block truncate text-sm text-ink-gray-5">
                {{ hint(p) }}
              </span>
            </span>
          </span>
        </Button>
      </div>
    </div>

    <form
      v-else-if="screen === 'gmail'"
      key="gmail"
      class="space-y-5"
      novalidate
      @submit.prevent="continueGmail"
    >
      <Alert
        v-if="wrongMailbox"
        theme="red"
        :title="__('You signed in with another Google account')"
        :description="
          __(
            'That isn\'t the address you entered. Sign in with {0}, or set up manually.',
            [gmail]
          )
        "
      />

      <FormControl
        v-model="accountName"
        :label="__('Account name')"
        :placeholder="__('Acme Support')"
        :error="nameMissing ? __('Enter an account name') : undefined"
        required
        @blur="nameMissing = !accountName.trim()"
        @update:model-value="nameMissing = false"
      />

      <FormControl
        v-model="gmail"
        type="email"
        :label="__('Email address')"
        placeholder="support@acme.com"
        required
        :description="
          __('The Gmail or Google Workspace email ID you\'re connecting.')
        "
        :error="gmailInvalid ? __('Enter a valid email address') : undefined"
        @blur="gmailInvalid = !!gmail.trim() && !kindOf(gmail)"
        @update:model-value="(wrongMailbox = false), (gmailInvalid = false)"
      >
        <template #prefix>
          <img :src="GMAIL.logo" alt="" class="size-4 object-contain" />
        </template>
      </FormControl>

      <div class="flex justify-end">
        <Button
          type="submit"
          variant="solid"
          theme="gray"
          size="md"
          :label="__('Continue')"
          :disabled="!kindOf(gmail) || !accountName.trim()"
        />
      </div>
    </form>

    <form
      v-else-if="screen === 'guide'"
      key="guide"
      class="space-y-5"
      @submit.prevent="continueGuide"
    >
      <AppPasswordCard v-if="gmailKind === 'personal'" />

      <GoogleApprovalCard v-else-if="!blocked" :client-id="clientId" />

      <section
        v-else
        class="flex flex-col gap-3 rounded-5 border border-outline-gray-2 p-3"
      >
        <div class="flex flex-col gap-1">
          <h4 class="text-p-base-medium text-ink-gray-8">
            {{ __("Your Google Workspace admin must allow Frappe first") }}
          </h4>
          <p class="text-p-base text-ink-gray-6">
            {{
              __(
                "This is a one-time step. Send these steps to your admin, or follow them if you are the admin."
              )
            }}
          </p>
        </div>
        <GmailAdminSteps :client-id="clientId" />
      </section>

      <Transition v-bind="grow">
        <ErrorMessage :message="error" />
      </Transition>

      <div class="flex items-center justify-end gap-3">
        <template v-if="gmailKind === 'company' && !blocked">
          <p class="me-auto text-p-sm text-ink-gray-5">
            {{ __("Approval can take a few minutes to apply.") }}
          </p>
          <Button
            type="submit"
            variant="solid"
            theme="gray"
            size="md"
            :label="__('Sign in with Google')"
            icon-right="lucide-arrow-up-right"
            :loading="connecting === 'GMail'"
          />
        </template>
        <template v-else-if="gmailKind === 'company'">
          <Button
            size="md"
            :label="__('Set up manually')"
            @click="manual(address)"
          />
          <Button
            type="submit"
            variant="solid"
            theme="gray"
            size="md"
            :label="__('Continue')"
            icon-right="lucide-arrow-up-right"
            :loading="connecting === 'GMail'"
          />
        </template>
        <template v-else>
          <p class="me-auto text-p-sm text-ink-gray-5">
            {{ __("Next, you'll paste your app password.") }}
          </p>
          <Button
            type="submit"
            variant="solid"
            theme="gray"
            size="md"
            :label="__('Continue')"
          />
        </template>
      </div>
    </form>

    <form
      v-else-if="selected"
      key="form"
      class="space-y-6"
      @submit.prevent="create"
    >
      <Transition v-bind="grow">
        <div
          v-if="shortcut"
          class="flex items-center gap-3 rounded-5 border border-outline-gray-2 p-3"
        >
          <img
            :src="selected.logo"
            alt=""
            class="size-6 shrink-0 object-contain"
          />
          <div class="min-w-0 flex-1">
            <p class="text-base-medium text-ink-gray-8">
              {{
                workspaceGmail
                  ? __("Sign in with Google instead")
                  : __("Sign in instead")
              }}
            </p>
            <p class="text-p-sm text-ink-gray-6">
              {{
                workspaceGmail
                  ? __(
                      "This is a Google Workspace address, so you don't need an app password."
                    )
                  : __("No password to create.")
              }}
            </p>
          </div>
          <Button
            v-if="workspaceGmail"
            :label="__('Continue')"
            @click="openGmail(normalizeEmail(form.email_id))"
          />
          <Button
            v-else
            :label="hint(selected)"
            icon-right="lucide-arrow-up-right"
            :loading="connecting === selected.service"
            @click="signIn(selected, normalizeEmail(form.email_id))"
          />
        </div>
      </Transition>
      <p v-if="formHelp" class="text-p-sm text-ink-gray-6">
        {{ formHelp }}
      </p>
      <div
        v-if="!fromGmail"
        class="relative [&_[data-slot=error]]:absolute [&_[data-slot=error]]:text-sm"
      >
        <FormControl
          v-model="form.email_account_name"
          :label="__('Account name')"
          :placeholder="__('Acme Support')"
          :error="
            invalid?.field === 'email_account_name'
              ? invalid.message
              : undefined
          "
          required
        />
      </div>
      <AccountFields
        v-model:form="form"
        guided
        :fixed-email="fromGmail"
        @focusout="formEmail = form.email_id"
        :service="selected"
        :error="invalid"
      />
      <Transition v-bind="grow">
        <ErrorMessage :message="error" />
      </Transition>
      <div class="!mt-9 flex justify-end">
        <Button
          type="submit"
          variant="solid"
          theme="gray"
          size="md"
          :label="__('Sign in')"
          :disabled="workspaceGmail"
          :loading="creating"
        />
      </div>
    </form>
  </Transition>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import type {
  EmailAccountsController,
  OneClickService,
} from "@framework/ui/EmailAccounts";
import { Alert, Button, ErrorMessage, FormControl } from "frappe-ui";
import { useEventListener } from "@vueuse/core";
import { computed, onUnmounted, ref } from "vue";
import {
  emptyForm,
  errorText,
  oauthMessage,
  services,
  validate,
  wrongPasswordError,
} from "@framework/ui/components/EmailAccounts/services";
import AccountFields from "@framework/ui/components/EmailAccounts/AccountFields.vue";
import AppPasswordCard from "@framework/ui/components/EmailAccounts/AppPasswordCard.vue";
import GmailAdminSteps from "@framework/ui/components/EmailAccounts/GmailAdminSteps.vue";
import GoogleApprovalCard from "@framework/ui/components/EmailAccounts/GoogleApprovalCard.vue";
import Banner from "@framework/ui/components/EmailAccounts/Banner.vue";
import type {
  AccountForm,
  EmailService,
  FieldError,
} from "@framework/ui/components/EmailAccounts/types";
import { validateEmailWithZod } from "@/utils";
import { type Mailbox, normalizeEmail, useSetupFlow } from "./setup";

const { reportError, setStepBack } = useSetupFlow();

const props = defineProps<{
  controller: EmailAccountsController;
  oneClick: Record<string, OneClickService>;
}>();
const emit = defineEmits<{
  connected: [mailbox: Mailbox];
  screen: [screen: Screen];
}>();

type Screen = "picker" | "gmail" | "guide" | "form";
type Failure = {
  mailbox: string | null;
  message: string;
  cancelled: boolean;
  adminApproval: boolean;
};

const PROVIDERS = services;
const GMAIL = PROVIDERS[0];

const screen = ref<Screen>("picker");
/** Starts each screen at the top, while neither screen is visible. */
function enter(el: Element) {
  el.closest("[data-slot=setup-flow-scroll]")?.scrollTo({ top: 0 });
  emit("screen", screen.value);
}
const selected = ref<EmailService | null>(null);
const form = ref<AccountForm>(emptyForm());
const invalid = ref<FieldError>();
const fromGmail = ref(false);
const connecting = ref<string | null>(null);
const creating = ref(false);
const error = ref("");
const failure = ref<Failure | null>(null);

const canSignIn = (p: EmailService) => !!props.oneClick[p.service];
const SIGN_IN_WITH: Record<string, string> = {
  GMail: "Google",
  "Outlook.com": "Microsoft",
  "Yahoo Mail": "Yahoo",
  "Yandex.Mail": "Yandex",
};
function hint(p: EmailService) {
  if (canSignIn(p))
    return __("Sign in with {0}", [SIGN_IN_WITH[p.service] ?? p.label]);
  if (p.outgoingOnly) return __("Sending only");
  if (p.kind === "frappe-mail") return __("API key");
  if (p.kind === "custom") return __("IMAP and SMTP");
  return __("App password");
}
const clientId = computed(() => props.oneClick.GMail?.client_id ?? "");

const gmail = ref("");
const accountName = ref("");
const nameMissing = ref(false);
/** The address the guide screen is for, once Continue accepted it. */
const address = ref("");
const wrongMailbox = ref(false);
/** Whether Google blocked the last sign-in until an admin allows Frappe. */
const blocked = ref(false);
function kindOf(value: string) {
  const address = normalizeEmail(value);
  if (!validateEmailWithZod(address)) return null;
  return /@(gmail|googlemail)\.com$/.test(address) ? "personal" : "company";
}
const gmailKind = computed(() => kindOf(address.value));
const gmailInvalid = ref(false);

const formEmail = ref("");
const shortcut = computed(() => {
  const p = selected.value;
  if (!p || !canSignIn(p)) return false;
  return p.service !== "GMail" || kindOf(formEmail.value) === "company";
});
const workspaceGmail = computed(
  () => shortcut.value && selected.value?.service === "GMail"
);
const formHelp = computed(() =>
  selected.value?.outgoingOnly
    ? __("Sends email only. Replies will not become tickets.")
    : ""
);

function choose(p: EmailService) {
  failure.value = null;
  if (p.service === "GMail" && canSignIn(p)) return openGmail("");
  if (canSignIn(p)) return signIn(p);
  open(p);
}

function open(p: EmailService, email = "") {
  selected.value = p;
  form.value = { ...emptyForm(), email_id: email };
  formEmail.value = email;
  invalid.value = undefined;
  error.value = "";
  screen.value = "form";
}

function openGmail(mailbox: string, wrong = false, wasBlocked = false) {
  selected.value = GMAIL;
  gmail.value = mailbox;
  if (!mailbox) accountName.value = "";
  nameMissing.value = false;
  address.value = normalizeEmail(mailbox);
  wrongMailbox.value = wrong;
  gmailInvalid.value = false;
  blocked.value = wasBlocked;
  error.value = "";
  screen.value = !wrong && gmailKind.value ? "guide" : "gmail";
}

function manual(address: string) {
  fromGmail.value = true;
  open(GMAIL, address);
  form.value.email_account_name = accountName.value.trim();
}

useEventListener(window, "pageshow", (event: PageTransitionEvent) => {
  if (event.persisted) connecting.value = null;
});

setStepBack({ canGoBack: () => screen.value !== "picker", back });
onUnmounted(() => setStepBack(null));

function back() {
  if (screen.value === "form" && fromGmail.value) {
    fromGmail.value = false;
    screen.value = "guide";
    return;
  }
  if (screen.value === "guide") {
    error.value = "";
    screen.value = "gmail";
    return;
  }
  screen.value = "picker";
  selected.value = null;
}

async function signIn(p: EmailService, email?: string) {
  connecting.value = p.service;
  error.value = "";
  try {
    if (await props.controller.connect(p.service, email || undefined)) return;
    open(p, email);
  } catch (e) {
    reportError("email_sign_in", e);
    error.value = errorText(e);
  }
  connecting.value = null;
}

function continueGmail() {
  const mailbox = normalizeEmail(gmail.value);
  nameMissing.value = !accountName.value.trim();
  gmailInvalid.value = !kindOf(mailbox);
  if (nameMissing.value || gmailInvalid.value) return;
  if (mailbox !== address.value) blocked.value = false;
  address.value = mailbox;
  error.value = "";
  screen.value = "guide";
}

function continueGuide() {
  if (gmailKind.value === "personal") return manual(address.value);
  signIn(GMAIL, address.value);
}

async function create() {
  const p = selected.value!;
  const address = normalizeEmail(form.value.email_id);
  const account = {
    ...form.value,
    email_account_name: form.value.email_account_name.trim(),
    email_id: address,
  };
  invalid.value = validate(p, account);
  if (invalid.value) return;
  creating.value = true;
  error.value = "";
  try {
    await props.controller.create(p, account);
    connectExisting(address, true);
  } catch (e) {
    if ((e as { exc_type?: string }).exc_type === "DuplicateEntryError") {
      await props.controller.load();
      if (connectExisting(address)) return;
    }
    reportError("email_create", e);
    invalid.value = wrongPasswordError(e, p);
    if (!invalid.value) error.value = errorText(e);
  } finally {
    creating.value = false;
  }
}

function connectExisting(address: string, created = false) {
  const account = props.controller.accounts.find(
    (a) => a.email_id.toLowerCase() === address
  );
  if (!account && !created) return false;
  emit("connected", { name: account?.name ?? address, address });
  return true;
}

/** Shows a one-click sign-in this page came back from that did not connect. */
function showSignInFailure(
  result: string,
  mailbox: string | null,
  provider: string | null
) {
  if (result === "wrong_mailbox" && mailbox) return openGmail(mailbox, true);
  const adminApproval = result === "admin_approval";
  failure.value = {
    mailbox,
    message: oauthMessage(result, provider),
    cancelled: result === "cancelled",
    adminApproval: adminApproval && !!mailbox && kindOf(mailbox) === "company",
  };
}

defineExpose({ showSignInFailure });

const swap = {
  mode: "out-in" as const,
  enterActiveClass:
    "transition duration-300 ease-out motion-reduce:transition-none",
  enterFromClass: "opacity-0 translate-y-1",
  leaveActiveClass:
    "transition duration-150 ease-in motion-reduce:transition-none",
  leaveToClass: "opacity-0",
};
const grow = {
  enterActiveClass:
    "overflow-hidden transition-all duration-200 ease-out motion-reduce:transition-none",
  enterFromClass: "!mt-0 max-h-0 opacity-0",
  enterToClass: "max-h-40",
  leaveActiveClass:
    "overflow-hidden transition-all duration-150 ease-in motion-reduce:transition-none",
  leaveFromClass: "max-h-40",
  leaveToClass: "!mt-0 max-h-0 opacity-0",
};
</script>
