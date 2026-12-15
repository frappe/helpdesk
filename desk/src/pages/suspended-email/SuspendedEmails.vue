<template>
  <div class="flex min-h-0 flex-col">
    <LayoutHeader>
      <template #left-header>
        <ViewBreadcrumbs
          :label="__('Tickets')"
          route-name="TicketsAgent"
          :current-view="{
            label: __('Suspended emails'),
            icon: LucideMailWarning,
          }"
        />
      </template>
    </LayoutHeader>

    <div class="flex min-h-0 flex-1">
      <!-- on a phone the open email covers the list, so focus must not reach it -->
      <div
        class="relative flex min-w-0 flex-1 flex-col"
        :inert="Boolean(openName) && !isBesideList"
      >
        <div class="flex items-center gap-2 px-5 py-5">
          <QuickFilter
            v-model:filters="view.filters.conditions.value"
            v-model:fields="view.quickFilter.fields.value"
            doctype="Communication"
          />
          <Reload
            class="ms-auto"
            :loading="emails.loading"
            @click="emails.reload()"
          />
        </div>

        <!-- the header as on the other agent lists (ListViewBuilder); the open row
             marks itself from its cell and takes the list's active surface -->
        <List
          class="[&_[data-slot=list-row]:has([data-open])]:bg-surface-gray-3 [&_[data-slot=list-header-border]]:hidden [&_[data-slot=list-header]]:mb-2 [&_[data-slot=list-header]]:rounded-4 [&_[data-slot=list-header]]:bg-surface-gray-2 [&_[data-slot=list-header]]:h-[33.5px] [&_[data-slot=list-header]_button]:text-sm"
          v-model:selection="selection"
          v-model:sort="view.sort.by.value"
          :columns="view.columns.shown.value"
          :rows="rows"
          :loading="emails.loading && !rows.length"
          :row-height="41"
          :row-link="(row) => ({ query: { ...route.query, email: row.name } })"
          :gutter="gutter"
          @column-resize="view.columns.setWidth($event.fieldname, $event.width)"
          @column-reset="view.columns.resetWidth($event.fieldname)"
        >
          <template #cell="{ row, column }">
            <span
              class="truncate text-base text-ink-gray-7"
              :title="
                column.fieldname === 'creation'
                  ? dateFormat(row.creation)
                  : undefined
              "
              dir="auto"
              :data-open="row.name === openName || undefined"
            >
              {{ getCellText(row as HeldEmailRow, column.fieldname) }}
            </span>
          </template>
          <template #empty>
            <EmptyState v-bind="emptyState" />
          </template>
        </List>
        <ListBulkBar
          v-if="canManage"
          v-model:selection="selection"
          :actions="bulkActions"
        />
        <ListFooter
          v-if="rows.length"
          v-model:page-size="pageLength"
          :style="{ paddingInline: gutter }"
          :row-count="rows.length"
          :total-count="totalCount"
          :has-counts="Boolean(emails.data)"
          :page-size-options="[20, 50, 100]"
          @load-more="limit += pageLength"
        />
      </div>

      <aside
        v-if="openName"
        class="fixed inset-0 z-20 flex min-h-0 flex-col bg-surface-base lg:static lg:w-[28rem] lg:shrink-0 lg:border-s"
        :aria-label="__('Email')"
      >
        <!-- the outer buttons pull out so their icons line up with the text below -->
        <div class="flex h-12 shrink-0 items-center gap-1 border-b px-7">
          <Button
            class="-ms-2"
            variant="ghost"
            icon="lucide-chevron-up"
            :label="__('Previous email')"
            :tooltip="__('Previous email')"
            :disabled="openIndex <= 0"
            @click="move(-1)"
          />
          <Button
            variant="ghost"
            icon="lucide-chevron-down"
            :label="__('Next email')"
            :tooltip="__('Next email')"
            :disabled="openIndex < 0 || openIndex >= rows.length - 1"
            @click="move(1)"
          />
          <span
            v-if="openIndex >= 0"
            class="ms-1 text-sm tabular-nums text-ink-gray-5"
          >
            {{ __("{0} of {1}", [openIndex + 1, totalCount]) }}
          </span>
          <template v-if="canManage">
            <Button
              class="ms-auto"
              variant="ghost"
              icon="lucide-ticket-plus"
              :label="__('Recover as ticket')"
              :tooltip="__('Recover as ticket')"
              :loading="recovery.loading"
              :disabled="!shownEmail"
              @click="recover([openName])"
            />
            <Button
              v-if="senderAction"
              v-bind="senderAction"
              variant="ghost"
              :icon="shownEmail?.blocked ? 'lucide-user-check' : 'lucide-ban'"
              :tooltip="senderAction.label"
            />
            <Button
              class="lg:-me-2"
              variant="ghost"
              theme="red"
              icon="lucide-trash-2"
              :label="__('Delete')"
              :tooltip="__('Delete')"
              :disabled="!shownEmail"
              @click="confirmDelete([openName])"
            />
          </template>
          <!-- beside the list an email is always open, so only a phone closes it -->
          <Button
            class="-me-2 lg:hidden"
            :class="{ 'ms-auto': !canManage }"
            variant="ghost"
            icon="lucide-x"
            :label="__('Close')"
            :tooltip="__('Close')"
            @click="open('')"
          />
        </div>
        <SuspendedEmailContent ref="content" :name="openName">
          <template v-if="canManage" #actions>
            <Button
              size="sm"
              variant="outline"
              :label="__('Recover as ticket')"
              :loading="recovery.loading"
              :disabled="!shownEmail"
              @click="recover([openName])"
            />
            <Button
              v-if="senderAction"
              v-bind="senderAction"
              size="sm"
              variant="ghost"
            />
          </template>
        </SuspendedEmailContent>
      </aside>
      <!-- the column keeps its place even with no email to show -->
      <div v-else class="relative hidden w-[28rem] shrink-0 border-s lg:block">
        <EmptyState
          v-if="emails.data"
          :icon="LucideMailOpen"
          :title="__('No email open')"
          :description="
            rows.length
              ? __('Pick an email in the list to read it here.')
              : __('Emails open here when there are some to read.')
          "
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import EmptyState from "@/components/EmptyState.vue";
import LayoutHeader from "@/components/LayoutHeader.vue";
import ViewBreadcrumbs from "@/components/ViewBreadcrumbs.vue";
import { Reload } from "@/components/view-controls";
import SuspendedEmailContent from "@/components/suspended-email/SuspendedEmailContent.vue";
import { __ } from "@/translation";
import { dateFormat, hasPermission } from "@/utils";
import { List, ListBulkBar, ListFooter } from "@framework/ui/experimental/List";
import { useListView } from "@framework/ui/ListView";
import { QuickFilter } from "@framework/ui/QuickFilter";
import { useMediaQuery } from "@vueuse/core";
import {
  Button,
  createResource,
  dayjsLocal,
  dialog,
  toast,
  usePageMeta,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideMail from "~icons/lucide/mail";
import LucideMailCheck from "~icons/lucide/mail-check";
import LucideMailOpen from "~icons/lucide/mail-open";
import LucideMailWarning from "~icons/lucide/mail-warning";

// agents read held mail; only managers act on it
const canManage = hasPermission();
// where the list insets its checkboxes and row text; the footer lines up with it
const gutter = "calc(1.75rem - 1px)";

const content = ref<InstanceType<typeof SuspendedEmailContent>>();
// the bar acts on the email the panel shows, once it is the one asked for
const shownEmail = computed(() =>
  content.value?.isShown ? content.value.email.data : null
);

interface HeldEmailRow {
  name: string;
  sender: string;
  sender_full_name: string;
  subject: string;
  creation: string;
}

const columns = [
  { fieldname: "sender", label: __("Sender"), width: "12rem" },
  { fieldname: "subject", label: __("Subject") },
  {
    fieldname: "creation",
    label: __("Received"),
    width: "8rem",
    align: "right" as const,
  },
];

// the server filters held mail only by these, and sorts it only by the columns
const view = useListView("Communication");
view.restore({
  columns,
  sort: [{ fieldname: "creation", direction: "desc" }],
  quickFilterFields: [
    ...["sender", "subject"].map((fieldname) => ({
      fieldname,
      value: fieldname,
      label: columns.find((column) => column.fieldname === fieldname)!.label,
      fieldtype: "Data",
    })),
    // the options are the values the server matches, so they stay untranslated
    {
      fieldname: "held_as",
      value: "held_as",
      label: __("Held as"),
      fieldtype: "Select",
      options: "Blocked sender\nMarked as spam\nAutomated mail",
    },
  ],
});

const selection = ref<string[]>([]);
const pageLength = ref(20);
const limit = ref(20);

// a growing page, so reloading after a change keeps what was shown
const emails = createResource({
  url: "helpdesk.api.suspended_email.get_suspended_emails",
  makeParams: () => ({
    filters: view.filters.wire.value,
    order_by: view.sort.orderBy.value,
    page_length: limit.value,
  }),
  auto: true,
});

const rows = computed<HeldEmailRow[]>(() => emails.data?.data ?? []);
const totalCount = computed<number>(() => emails.data?.total_count ?? 0);
const hasMore = computed(() => rows.value.length < totalCount.value);

// a new query starts again from one page
const query = computed(() => [
  view.filters.wire.value,
  view.sort.orderBy.value,
  pageLength.value,
]);
watch(query, () => {
  limit.value = pageLength.value;
  selection.value = [];
});
watch([query, limit], () => {
  // a slower answer for the filters before must not replace this one
  emails.abort();
  emails.reload();
});

function getCellText(row: HeldEmailRow, key: string) {
  if (key === "sender") {
    return row.sender_full_name || row.sender || __("Unknown sender");
  }
  if (key === "subject") return row.subject || __("(No subject)");
  return dayjsLocal(row.creation).fromNow();
}

const emptyState = computed(() =>
  view.filters.wire.value.length
    ? {
        icon: LucideMail,
        title: __("No emails match these filters"),
        description: __("Change or clear the filters to see more emails."),
        actions: [
          {
            label: __("Clear filters"),
            onClick: () => (view.filters.conditions.value = []),
          },
        ],
      }
    : {
        icon: LucideMailCheck,
        title: __("No suspended emails"),
        description: __(
          "Automated mail, mail from blocked senders and mail marked as spam show up here."
        ),
      }
);

// the open mail lives in the URL, so a held mail can be linked to
const route = useRoute();
const router = useRouter();
const openName = computed(() => (route.query.email as string) || "");
const openIndex = computed(() =>
  rows.value.findIndex((row) => row.name === openName.value)
);

function open(name: string) {
  router.replace({ query: { ...route.query, email: name || undefined } });
}

function move(step: number) {
  const next = rows.value[openIndex.value + step];
  if (next) open(next.name);
}

// the open mail leaves when it no longer matches what is listed
watch(rows, () => {
  if (openName.value && openIndex.value < 0 && !hasMore.value) open("");
});

// beside the list an email is always open, the first one to start with
const isBesideList = useMediaQuery("(min-width: 1024px)");
watch(
  [rows, openName, isBesideList],
  () => {
    if (isBesideList.value && !openName.value && rows.value.length) {
      open(rows.value[0].name);
    }
  },
  { immediate: true }
);

const bulkActions = [
  { label: __("Recover"), onClick: (names: string[]) => recover(names) },
  {
    label: __("Delete"),
    theme: "red" as const,
    onClick: (names: string[]) => confirmDelete(names),
  },
];

const deletion = createResource({
  url: "helpdesk.api.suspended_email.delete_suspended_emails",
});

function confirmDelete(names: string[]) {
  const count = names.length;
  dialog.danger({
    title: count === 1 ? __("Delete email") : __("Delete {0} emails", [count]),
    message:
      count === 1
        ? __("This email moves to the trash and no ticket is made from it.")
        : __("These {0} emails move to the trash and no tickets are made.", [
            count,
          ]),
    confirmLabel: __("Delete"),
    onConfirm: async () => {
      await deletion.submit({ names });
      dropRows(names);
      toast.success(
        count === 1 ? __("Email deleted") : __("{0} emails deleted", [count])
      );
    },
  });
}

const recovery = createResource({
  url: "helpdesk.api.suspended_email.recover_suspended_emails",
});

// refused mails stay listed; the server's reasons are toasted with the response
function recover(names: string[]) {
  recovery.submit(
    { names },
    {
      onSuccess(tickets: Record<string, string>) {
        const recovered = Object.keys(tickets);
        dropRows(recovered);
        if (recovered.length === 1) {
          toast.success(
            __("Recovered as ticket #{0}", [tickets[recovered[0]]])
          );
        } else if (recovered.length) {
          toast.success(__("{0} tickets created", [recovered.length]));
        }
      },
    }
  );
}

const blocking = createResource({
  url: "helpdesk.api.suspended_email.block",
});

function block(address: string) {
  blocking.submit(
    { address },
    {
      onSuccess() {
        content.value?.email.reload();
        toast.success(__("{0} blocked", [address]));
      },
    }
  );
}

const unblocking = createResource({
  url: "helpdesk.api.suspended_email.unblock",
});

function unblock(address: string) {
  unblocking.submit(
    { address },
    {
      onSuccess() {
        content.value?.email.reload();
        toast.success(__("{0} unblocked", [address]));
      },
    }
  );
}

// automated mail has no Block: it is held with or without one
const senderAction = computed(() => {
  const email = shownEmail.value;
  if (email?.blocked) {
    return {
      label: __("Unblock sender"),
      loading: unblocking.loading,
      onClick: () => unblock(email.sender),
    };
  }
  if (email?.marked_as_spam) {
    return {
      label: __("Block sender"),
      loading: blocking.loading,
      disabled: !email.sender,
      onClick: () => block(email.sender),
    };
  }
  return null;
});

function dropRows(names: string[]) {
  const isKept = (row: HeldEmailRow) => !names.includes(row.name);
  const next = rows.value.slice(openIndex.value + 1).find(isKept);
  // gone before the reload, so the panel cannot open one; the total waits for it,
  // or the open mail would close before the next one opens
  emails.setData({ ...emails.data, data: rows.value.filter(isKept) });
  if (names.includes(openName.value)) open(next?.name ?? "");
  selection.value = [];
  emails.reload();
}

usePageMeta(() => ({ title: __("Suspended emails") }));
</script>
