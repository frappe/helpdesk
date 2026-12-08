<template>
  <div class="flex min-h-0 flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="text-lg-medium text-ink-gray-9">
          {{ __("Suspended emails") }}
        </div>
      </template>
    </LayoutHeader>

    <div class="flex min-h-0 flex-1">
      <div class="relative flex min-w-0 flex-1 flex-col">
        <ListViewBuilder ref="listView" :options="options" />
      </div>

      <!-- grows beside the list on desktop and slides over it on a phone; the
        content keeps its width while growing, so its text does not rewrap -->
      <Transition
        enter-active-class="overflow-hidden lg:[&>*]:min-w-[26rem] motion-safe:transition-[width,min-width,transform] motion-safe:duration-200 motion-safe:ease-out"
        enter-from-class="max-lg:translate-x-full max-lg:rtl:-translate-x-full lg:!w-0 lg:!min-w-0"
        leave-active-class="overflow-hidden lg:[&>*]:min-w-[26rem] motion-safe:transition-[width,min-width,transform] motion-safe:duration-150 motion-safe:ease-in"
        leave-to-class="max-lg:translate-x-full max-lg:rtl:-translate-x-full lg:!w-0 lg:!min-w-0"
      >
        <SuspendedEmailPanel
          v-if="openName"
          class="fixed inset-0 z-20 lg:static lg:w-[44%] lg:min-w-[26rem] lg:max-w-[40rem] lg:shrink-0 lg:border-s"
          :name="openName"
          :index="openIndex"
          :total="rows.length"
          :recovering="recovery.loading"
          :blocked-at="blockedAt"
          @move="move"
          @remove="confirmDelete([openName], true)"
          @recover="recover"
          @block="block([openName])"
          @close="openName = ''"
        />
      </Transition>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import ListViewBuilder from "@/components/ListViewBuilder.vue";
import SuspendedEmailPanel from "@/components/suspended-email/SuspendedEmailPanel.vue";
import { __ } from "@/translation";
import { createResource, dialog, toast, usePageMeta } from "frappe-ui";
import { computed, h, ref, watch } from "vue";
import LucideMail from "~icons/lucide/mail";
import LucideMailCheck from "~icons/lucide/mail-check";

interface HeldEmailRow {
  name: string;
  sender: string;
  sender_full_name: string;
  subject: string;
}

const listView = ref();
const openName = ref("");

const rows = computed<HeldEmailRow[]>(
  () => listView.value?.list?.data?.data ?? []
);
const openIndex = computed(() =>
  rows.value.findIndex((row) => row.name === openName.value)
);
const filters = computed(() => listView.value?.list?.params?.filters);

const cell = (text: string, style: string) =>
  h("span", { class: ["truncate", style], dir: "auto", textContent: text });

const selectBannerActions = computed(() => [
  {
    label: __("Recover as tickets"),
    icon: "lucide-ticket-plus",
    inline: true,
    onClick: (names: Set<string>) => recoverMany([...names]),
  },
  {
    label: __("Block senders"),
    icon: "lucide-ban",
    inline: true,
    onClick: (names: Set<string>) => block([...names]),
  },
  // the same label replaces the list's own Delete, which only managers get
  {
    label: __("Delete"),
    icon: "lucide-trash-2",
    onClick: (names: Set<string>) => confirmDelete([...names], false),
  },
]);

const emptyState = computed(() =>
  filters.value?.length
    ? {
        icon: LucideMail,
        title: "No emails match these filters",
        description: "Change or clear the filters to see more emails.",
        actions: [
          {
            label: __("Clear filters"),
            // the list's own reset would bring back a saved view's filters
            onClick: () => listView.value.applyFilters([]),
          },
        ],
      }
    : {
        icon: LucideMailCheck,
        title: "No suspended emails",
        description:
          "Automated mail, delivery failures and mail from blocked senders show up here.",
      }
);

const options = computed(() => ({
  doctype: "HD Suspended Email",
  defaultOrderBy: "creation desc",
  selectable: true,
  showSelectBanner: true,
  selectBannerActions: selectBannerActions.value,
  hideColumnSetting: false,
  groupBy: true,
  // mail internals, and document fields that held mail never fills in
  groupByExclude: [
    "status",
    "reason",
    "email_account",
    "uid",
    "message_id",
    "raw_email",
    "owner",
    "modified_by",
    "docstatus",
    "_assign",
    "_user_tags",
  ],
  activeRow: openName.value,
  onRowClick: (name: string) => (openName.value = name),
  columnConfig: {
    sender: {
      custom: ({ row }: { row: HeldEmailRow }) =>
        cell(
          row.sender_full_name || row.sender || __("Unknown sender"),
          "text-base-medium text-ink-gray-9"
        ),
    },
    subject: {
      custom: ({ row }: { row: HeldEmailRow }) =>
        cell(row.subject || __("(No subject)"), "text-base text-ink-gray-8"),
    },
  },
  emptyState: emptyState.value,
}));

// selected rows may no longer be listed under new filters
watch(
  () => JSON.stringify(filters.value),
  () => listView.value?.unselectAll()
);

// the open mail may still match on a page not loaded yet
const openStillMatches = createResource({ url: "frappe.client.get_list" });

watch(
  () => listView.value?.list?.data,
  (data) => {
    const name = openName.value;
    if (!data || !name || openIndex.value >= 0) return;
    if (data.total_count <= rows.value.length) {
      openName.value = "";
      return;
    }
    openStillMatches.submit(
      {
        doctype: "HD Suspended Email",
        filters: [...filters.value, ["name", "=", name]],
        limit_page_length: 1,
      },
      {
        onSuccess(found: unknown[]) {
          if (!found.length && openName.value === name) openName.value = "";
        },
      }
    );
  }
);

function move(step: number) {
  const next = rows.value[openIndex.value + step];
  if (next) openName.value = next.name;
}

const deletion = createResource({
  url: "helpdesk.api.suspended_email.delete_suspended_emails",
});

function confirmDelete(names: string[], moveOn: boolean) {
  const count = names.length;
  dialog.danger({
    title: count === 1 ? __("Delete email") : __("Delete {0} emails", [count]),
    message:
      count === 1
        ? __("This email is deleted for good. You cannot get it back.")
        : __(
            "These {0} emails are deleted for good. You cannot get them back.",
            [count]
          ),
    confirmLabel: __("Delete permanently"),
    onConfirm: async () => {
      await deletion.submit({ names });
      dropRows(names, moveOn);
      toast.success(
        count === 1 ? __("Email deleted") : __("{0} emails deleted", [count])
      );
    },
  });
}

const recovery = createResource({
  url: "helpdesk.api.suspended_email.recover_suspended_email",
});

// a refusal is toasted by the app's fallback error handler (main.js)
function recover() {
  const name = openName.value;
  recovery.submit(
    { name },
    {
      onSuccess(ticket: string) {
        dropRows([name], true);
        toast.success(__("Recovered as ticket #{0}", [ticket]));
      },
    }
  );
}

const bulkRecovery = createResource({
  url: "helpdesk.api.suspended_email.recover_suspended_emails",
});

// refused mails stay listed; the server's reasons are toasted with the response
function recoverMany(names: string[]) {
  if (bulkRecovery.loading) return;
  bulkRecovery.submit(
    { names },
    {
      onSuccess(tickets: Record<string, string>) {
        const recovered = Object.keys(tickets);
        dropRows(recovered, false);
        if (!recovered.length) return;
        toast.success(
          recovered.length === 1
            ? __("1 ticket created")
            : __("{0} tickets created", [recovered.length])
        );
      },
    }
  );
}

const blocking = createResource({
  url: "helpdesk.api.suspended_email.block_senders",
});
const blockedAt = ref(0);

function block(names: string[]) {
  blocking.submit(
    { names },
    {
      onSuccess(senders: string[]) {
        listView.value.unselectAll();
        blockedAt.value++;
        toast.success(
          senders.length === 1
            ? __("{0} blocked", [senders[0]])
            : __("{0} senders blocked", [senders.length])
        );
      },
    }
  );
}

function dropRows(names: string[], moveOn: boolean) {
  if (names.includes(openName.value)) {
    const next = rows.value[openIndex.value + 1];
    openName.value = (moveOn && next?.name) || "";
  }
  listView.value.unselectAll();
  listView.value.reload();
}

usePageMeta(() => ({ title: __("Suspended emails") }));
</script>
