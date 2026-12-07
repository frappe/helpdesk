<template>
  <div class="relative h-full w-full bg-surface-gray-1">
    <div class="absolute start-20 top-0 flex h-20 items-center">
      <Transition v-bind="fade">
        <span :key="String(isPortal)" class="text-base text-ink-gray-6">
          {{
            isPortal ? __("What your customers see") : __("What your team sees")
          }}
        </span>
      </Transition>
    </div>

    <SetupPreviewFrame
      ref="frame"
      :url="url"
      :tabs="tabs"
      :user="{ name: authStore.userName, image: authStore.userImage }"
      :cursor="cursor"
      :expanded="expanded"
      @expanded="openDesk()"
    >
      <template #tab-icon>
        <img
          v-if="setup.brandLogo"
          :src="setup.brandLogo"
          alt=""
          class="size-full object-cover dark:bg-white"
        />
        <HDLogo v-else class="size-full" />
      </template>
      <Transition v-bind="slide">
        <SetupPreviewLogin
          v-if="page === 'login'"
          key="login"
          :email="authStore.userEmail"
          :password-length="setup.passwordLength"
          :ready="setup.passwordReady"
          :email-link="false"
          :labels="loginLabels"
        >
          <template #logo>
            <img
              v-if="setup.brandLogo"
              :src="setup.brandLogo"
              alt=""
              class="rounded-[7px] object-cover dark:bg-white"
            />
            <HDLogo v-else />
          </template>
        </SetupPreviewLogin>

        <SetupPreviewDesk v-else-if="isDesk" key="desk" :page="page" />

        <div
          v-else
          key="portal"
          class="relative flex h-full w-[var(--setup-preview-visible,100%)] flex-col"
        >
          <header
            class="flex h-[43px] shrink-0 items-center justify-between gap-3 border-b border-outline-gray-2 px-5"
          >
            <div class="-ms-2 flex h-8 items-center gap-2 px-2">
              <span
                class="flex size-6 items-center justify-center overflow-hidden rounded-[6px]"
                :class="setup.brandLogo ? 'dark:bg-white' : ''"
              >
                <img
                  v-if="setup.brandLogo"
                  :src="setup.brandLogo"
                  alt=""
                  class="size-full object-cover"
                />
                <HDLogo v-else class="size-full" />
              </span>
              <span class="text-base-medium text-ink-gray-9">{{ brand }}</span>
              <span class="lucide-chevron-down size-4 text-ink-gray-5" />
            </div>
            <div class="flex items-center gap-3">
              <Button variant="ghost" icon="lucide-moon-star" tabindex="-1" />
              <Button
                variant="solid"
                theme="gray"
                icon-left="lucide-plus"
                :label="__('Raise a ticket')"
                tabindex="-1"
              />
            </div>
          </header>
          <Transition
            enter-active-class="transition duration-500 ease-[cubic-bezier(.22,1,.36,1)] motion-reduce:transition-none"
            enter-from-class="opacity-0 translate-y-3"
            leave-active-class="absolute inset-x-0 transition duration-200 motion-reduce:transition-none"
            leave-to-class="opacity-0"
          >
            <div v-if="page === 'home'" key="home">
              <div
                class="relative flex w-full flex-col items-center px-4 pb-20 pt-24"
              >
                <div
                  class="pointer-events-none absolute inset-0 [mask-image:linear-gradient(to_bottom,black_55%,transparent)]"
                  :style="{ background: bannerBackground }"
                />
                <div class="relative flex w-full max-w-2xl flex-col">
                  <div class="flex max-w-[531px] flex-col self-center">
                    <p
                      class="text-center font-newsreader text-[44px] font-medium leading-[1.1] text-ink-gray-9"
                    >
                      {{ defaultBannerTitle() }}
                    </p>
                    <p
                      class="mt-3 max-w-md self-center text-center text-p-lg text-ink-gray-6"
                    >
                      {{ defaultBannerSubtitle(brand) }}
                    </p>
                  </div>
                  <div
                    data-slot="setup-preview-portal-search"
                    class="mt-8 flex min-h-[42px] items-center gap-1.5 rounded-6 border border-outline-gray-2 bg-surface-base px-3.5 text-base text-ink-gray-4 shadow-lg"
                  >
                    <span class="lucide-search size-4 text-ink-gray-5" />
                    <span class="flex-1">{{
                      __(
                        "Search articles (e.g. billing, integration, or general)"
                      )
                    }}</span>
                    <span
                      class="rounded-1 border border-outline-gray-2 px-1.5 text-sm text-ink-gray-5"
                    >
                      /
                    </span>
                  </div>
                </div>
              </div>
              <div
                class="mx-auto flex w-full max-w-5xl flex-col gap-5 px-6 pt-[41px]"
              >
                <p class="text-lg font-semibold text-ink-gray-9">
                  {{ __("Categories") }}
                </p>
                <div class="grid grid-cols-3 gap-4">
                  <div
                    v-for="c in CATEGORIES"
                    :key="c.title"
                    class="flex flex-col items-start gap-8 rounded-7 border border-outline-gray-2 p-5"
                  >
                    <span :class="[c.icon, 'my-1 size-6 text-ink-gray-5']" />
                    <div class="flex w-full min-w-0 flex-col gap-1.5">
                      <p class="text-base font-medium text-ink-gray-8">
                        {{ c.title }}
                      </p>
                      <p class="line-clamp-2 text-p-sm text-ink-gray-6">
                        {{ c.description }}
                      </p>
                      <p class="mt-1.5 text-sm text-ink-gray-5">
                        {{ __("{0} articles", [c.articles]) }}
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div v-else key="ticket" class="flex min-h-0 flex-1">
              <div class="flex min-w-0 flex-1 flex-col px-10 pt-6">
                <div class="flex items-center gap-1.5 text-lg">
                  <span class="text-ink-gray-5">{{ __("My tickets") }}</span>
                  <span class="text-ink-gray-4">/</span>
                  <span class="truncate text-ink-gray-9">{{
                    SAMPLE_TICKET.subject
                  }}</span>
                </div>
                <div
                  class="mx-auto mt-10 flex w-full max-w-[600px] flex-col gap-6"
                >
                  <div
                    class="flex max-w-[80%] flex-col items-end gap-1 self-end"
                  >
                    <div
                      class="rounded-6 bg-surface-gray-2 px-3.5 py-2.5 text-p-base text-ink-gray-9"
                    >
                      {{ SAMPLE_TICKET.message[1] }}
                    </div>
                    <span class="px-1 text-sm text-ink-gray-5">
                      {{ __("You · {0}", ["10:42"]) }}
                    </span>
                  </div>
                  <Transition
                    enter-active-class="transition duration-700 ease-out"
                    enter-from-class="opacity-0 translate-y-2"
                  >
                    <div
                      v-if="replied && agent"
                      class="flex max-w-[80%] flex-col items-start gap-1"
                    >
                      <div
                        class="rounded-6 border border-outline-gray-2 px-3.5 py-2.5 text-p-base text-ink-gray-9"
                      >
                        {{ SAMPLE_TICKET.reply.join(" ") }}
                      </div>
                      <span class="px-1 text-sm text-ink-gray-5">
                        {{ nameOf(agent.email) }} · 10:44
                      </span>
                    </div>
                  </Transition>
                  <div
                    class="mt-6 flex items-center gap-2 rounded-6 border border-outline-gray-2 p-2 ps-3.5"
                  >
                    <span class="flex-1 text-base text-ink-gray-4">
                      {{ __("Write a reply") }}
                    </span>
                    <span class="lucide-paperclip size-4 text-ink-gray-5" />
                    <Button
                      variant="solid"
                      theme="gray"
                      :label="__('Send')"
                      tabindex="-1"
                    />
                  </div>
                </div>
              </div>
              <aside
                class="w-[280px] shrink-0 space-y-4 border-l border-outline-gray-1 p-5"
              >
                <p class="text-base-semibold text-ink-gray-9">
                  {{ __("Ticket details") }}
                </p>
                <div class="space-y-3 text-base">
                  <div class="flex items-center justify-between">
                    <span class="text-ink-gray-6">{{ __("Status") }}</span>
                    <span class="flex items-center gap-1.5 text-ink-gray-8">
                      <svg
                        :class="[
                          replied ? 'text-ink-blue-6' : 'text-ink-red-6',
                          'size-4',
                        ]"
                        viewBox="0 0 16 16"
                      >
                        <circle cx="8" cy="8" r="3.5" fill="currentColor" />
                      </svg>
                      {{ replied ? __("Awaiting Response") : __("Open") }}
                    </span>
                  </div>
                  <div class="flex items-center justify-between">
                    <span class="text-ink-gray-6">{{ __("Ticket") }}</span>
                    <span class="tabular-nums text-ink-gray-8">
                      #{{ SAMPLE_TICKET.id }}
                    </span>
                  </div>
                  <div class="flex items-center justify-between">
                    <span class="text-ink-gray-6">{{ __("Priority") }}</span>
                    <span class="text-ink-gray-8">{{ __("Medium") }}</span>
                  </div>
                  <div class="flex items-center justify-between">
                    <span class="text-ink-gray-6">{{ __("Opened") }}</span>
                    <span class="text-ink-gray-8">{{
                      __("Today, 10:42")
                    }}</span>
                  </div>
                </div>
              </aside>
            </div>
          </Transition>
        </div>
      </Transition>
    </SetupPreviewFrame>
  </div>
</template>

<script setup lang="ts">
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { SetupPreviewFrame, SetupPreviewLogin } from "@framework/ui";
import { usePreferredReducedMotion } from "@vueuse/core";
import HDLogo from "@/assets/logos/HDLogo.vue";
import { dataTheme } from "@/utils";
import {
  bannerPresetBackground,
  defaultBannerSubtitle,
  defaultBannerTitle,
} from "@helpdesk/shared/knowledgeBaseBanner";
import "../../../../studio/helpdesk/styles/newsreader.css";
import { Button, call, createListResource, dayjsLocal } from "frappe-ui";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import SetupPreviewDesk from "./SetupPreviewDesk.vue";
import { SAMPLE_TICKET, nameOf } from "./preview";
import { type TicketRow, useSetupFlow } from "./setup";

const { brand, invitees, openDesk, setup, setupEnded } = useSetupFlow();

type Page = "login" | "home" | "desk-list" | "desk-ticket" | "portal-ticket";
type Point = { x: number; y: number };

const SITE = window.location.host;
// The portal's default banner, as sites get it until they pick their own.
const bannerBackground = computed(() =>
  bannerPresetBackground("Soft Grain", dataTheme.value === "dark")
);
const authStore = useAuthStore();

const agent = computed(() => invitees.value[0]);
const replied = computed(() => !!agent.value?.sent);
const arrived = computed(() => setup.ticketArrived);

const target = computed<Page>(() => {
  if (setup.handingOver) return "desk-list";
  if (setup.step === "password") return "login";
  if (setup.step === "workspace") return "home";
  if (setup.step === "email") return "desk-list";
  return arrived.value ? "desk-ticket" : "desk-list";
});
const isPortalPage = (p: Page) => p === "home" || p === "portal-ticket";

const motion = usePreferredReducedMotion();
const reducedMotion = computed(() => motion.value === "reduce");
const page = ref<Page>(target.value);
// Where the pointer rests on each page and where it clicks to move on, in the app's pixels
// below the browser bar; the tabs sit in the bar, above the app.
const TAB_POINTS: Record<"desk" | "portal", Point> = {
  desk: { x: 204, y: -62 },
  portal: { x: 448, y: -62 },
};
const REST: Record<Page, Point | string> = {
  login: '[data-slot="setup-preview-login-submit"]',
  home: '[data-slot="setup-preview-portal-search"]',
  "desk-list": { x: 780, y: 342 },
  "desk-ticket": { x: 300, y: 382 },
  "portal-ticket": { x: 640, y: 512 },
};
const rest = (p: Page) =>
  p === "desk-ticket" && agent.value && !replied.value
    ? { x: 448, y: 602 }
    : REST[p];

function clickPoint(from: Page, to: Page): Point | null {
  if (from === "desk-list" && to === "desk-ticket") return { x: 420, y: 162 };
  if (from === "desk-ticket" && to === "desk-list") return { x: 96, y: 21 };
  if (isPortalPage(from) !== isPortalPage(to))
    return isPortalPage(to) ? TAB_POINTS.portal : TAB_POINTS.desk;
  return null;
}

const frame = ref<InstanceType<typeof SetupPreviewFrame> | null>(null);
const cursor = ref<Point | string>(rest(page.value));
const click = () => frame.value?.click();

let timers: number[] = [];
const later = (ms: number, fn: () => void) =>
  timers.push(window.setTimeout(fn, ms));
watch(target, (to) => {
  timers.forEach(clearTimeout);
  timers = [];
  const point = clickPoint(page.value, to);
  if (reducedMotion.value || !point) {
    page.value = to;
    cursor.value = rest(to);
    return;
  }
  cursor.value = point;
  later(800, () => {
    click();
    page.value = to;
    later(650, () => (cursor.value = rest(to)));
  });
});
watch(replied, (r) => {
  if (!r || page.value !== "desk-ticket") return;
  click();
  later(700, () => (cursor.value = REST["desk-ticket"]));
});
watch(agent, () => {
  if (page.value === "desk-ticket") cursor.value = rest("desk-ticket");
});
onBeforeUnmount(() => timers.forEach(clearTimeout));

// When setup ends the desk opens the welcome ticket: the preview moves to the ticket list,
// shows the site's own tickets in place of the samples, clicks the welcome ticket, then grows.
const expanded = ref(false);
let growLater: number | undefined;
watch(
  () => setup.handingOver,
  async (handingOver) => {
    if (!handingOver) return;
    const started = performance.now();
    // The server makes the welcome ticket as setup ends, so the list waits for it.
    const welcome = await setupEnded();
    setup.landing = await siteTickets().catch(() => null);
    setup.landingTicket = welcome;
    const grow = () => {
      cursor.value = null;
      expanded.value = true;
    };
    setup.landingOpen ||= reducedMotion.value;
    if (reducedMotion.value) return grow();
    if (!welcome) return grow();
    // Long enough for a page move and the rows to settle before the cursor goes to the ticket.
    const settle = Math.max(0, 1600 - (performance.now() - started));
    growLater = window.setTimeout(() => {
      cursor.value = `[data-preview-row="${welcome}"]`;
      // The frame places the cursor on a selector after it settles, so the click waits for it.
      growLater = window.setTimeout(() => {
        frame.value?.click();
        setup.landingOpen = true;
        growLater = window.setTimeout(grow, 900);
      }, 1500);
    }, settle);
  }
);
onBeforeUnmount(() => clearTimeout(growLater));

type SiteTicket = {
  name: string;
  subject: string;
  status: string;
  priority: string;
  agreement_status: string | null;
  _assign: string | null;
  creation: string;
};
const siteTicketList = createListResource({
  doctype: "HD Ticket",
  fields: [
    "name",
    "subject",
    "status",
    "priority",
    "agreement_status",
    "_assign",
    "creation",
  ],
  orderBy: "creation desc",
  pageLength: 20,
});

async function siteTickets(): Promise<TicketRow[]> {
  await siteTicketList.reload();
  const tickets: SiteTicket[] = siteTicketList.data ?? [];
  const assignees = tickets.map((t) => JSON.parse(t._assign || "[]")[0] ?? "");
  const names = await assigneeNames([
    ...new Set(assignees.filter(Boolean)),
  ]).catch(() => ({}));
  return tickets.map((t, i) => ({
    id: t.name,
    subject: t.subject,
    status: t.status,
    response:
      t.agreement_status === "Fulfilled" || t.agreement_status === "Failed"
        ? t.agreement_status
        : "",
    assigned: assignees[i],
    assignedName: names[assignees[i]],
    priority: t.priority,
    created: dayjsLocal(t.creation).fromNow(),
  }));
}

async function assigneeNames(users: string[]): Promise<Record<string, string>> {
  if (!users.length) return {};
  const rows: { name: string; full_name: string }[] = await call(
    "frappe.client.get_list",
    {
      doctype: "User",
      filters: { name: ["in", users] },
      fields: ["name", "full_name"],
      limit_page_length: 0,
    }
  );
  return Object.fromEntries(rows.map((u) => [u.name, u.full_name]));
}

const isPortal = computed(() => isPortalPage(page.value));
const isDesk = computed(
  () => page.value === "desk-list" || page.value === "desk-ticket"
);
const slide = computed(() => ({
  enterActiveClass:
    "transition duration-500 delay-100 ease-[cubic-bezier(.22,1,.36,1)] motion-reduce:transition-none",
  enterFromClass: isPortal.value
    ? "opacity-0 translate-x-8"
    : "opacity-0 -translate-x-8",
  leaveActiveClass:
    "absolute inset-0 transition duration-150 ease-in motion-reduce:transition-none",
  leaveToClass: "opacity-0",
}));

const PATHS: Record<Page, string> = {
  login: "/login",
  home: "/help",
  "portal-ticket": `/help/tickets/${SAMPLE_TICKET.id}`,
  "desk-list": "/helpdesk/tickets",
  "desk-ticket": `/helpdesk/tickets/${SAMPLE_TICKET.id}`,
};
const url = computed(() => SITE + PATHS[page.value]);
const tabs = computed(() => [
  {
    active: !isPortal.value,
    title:
      page.value === "login"
        ? __("Login")
        : page.value === "desk-ticket"
        ? SAMPLE_TICKET.subject
        : __("Tickets"),
  },
  // Keyed, so the company name changes in place as the owner types it.
  { key: "portal", active: isPortal.value, title: brand.value },
]);

const loginLabels = {
  title: __("Sign In"),
  subtitle: __("Welcome! Please sign in to continue."),
  email: __("Email"),
  password: __("Password"),
  forgot: __("Forgot password?"),
  submit: __("Continue"),
};

const CATEGORIES = [
  {
    icon: "lucide-user-round",
    title: __("Account and login"),
    description: __("Passwords, two-factor and profile settings."),
    articles: 6,
  },
  {
    icon: "lucide-receipt",
    title: __("Billing"),
    description: __("Invoices, payment methods and refunds."),
    articles: 4,
  },
  {
    icon: "lucide-rocket",
    title: __("Getting started"),
    description: __("Set up your workspace in a few minutes."),
    articles: 9,
  },
];

const fade = {
  mode: "out-in" as const,
  enterActiveClass:
    "transition duration-300 ease-out motion-reduce:transition-none",
  enterFromClass: "opacity-0",
  leaveActiveClass: "transition duration-150 motion-reduce:transition-none",
  leaveToClass: "opacity-0",
};
</script>
