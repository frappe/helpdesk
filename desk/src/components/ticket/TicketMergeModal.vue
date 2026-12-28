<template>
  <Dialog title="Merge with another ticket" v-model:open="showDialog">
    <template #default>
      <div class="flex flex-col gap-4">
        <p class="text-p-base text-ink-gray-8">
          <template v-for="(part, index) in summaryParts" :key="index">
            <span v-if="part.isTicket" class="font-semibold">{{
              part.text
            }}</span>
            <template v-else>{{ part.text }}</template>
          </template>
          <span class="whitespace-nowrap">
            <HoverCard :hoverDelay="250" :side="isRtl ? 'left' : 'right'">
              <template #trigger>
                <LucideInfo
                  class="size-4 cursor-pointer !inline-flex align-middle ms-1 -mt-1"
                />
              </template>

              <template #default>
                <div
                  class="text-sm text-ink-gray-6 p-2.5 bg-surface-base rounded-5 max-w-[30rem] whitespace-pre-wrap leading-5"
                >
                  <span class="text-p-base">
                    {{
                      __("Tickets must meet the following conditions:")
                    }}</span
                  >
                  <ul class="list-disc pl-4 mt-1 space-y-1">
                    <li
                      v-for="(condition, index) in mergeConditions"
                      :key="index"
                    >
                      {{ __(condition.text) }}
                      <code
                        v-if="condition.code"
                        class="bg-surface-gray-2 rounded-5 px-1 py-0.5"
                      >
                        {{ __(condition.code) }}
                      </code>
                    </li>
                  </ul>
                </div>
              </template>
            </HoverCard>
          </span>
        </p>

        <Link
          class="form-control"
          doctype="HD Ticket"
          :placeholder="__('Select Ticket')"
          :filters="getDefaultFilters()"
          :label="__('Move into ticket')"
          :page-length="10"
          :value="targetTicket"
          :show-description="true"
          @change="targetTicket = String($event)"
        />
        <FormControl
          v-if="targetTicket"
          :label="__('Ticket Subject')"
          type="text"
          v-model="subject"
          :disabled="true"
        />
        <Alert
          v-if="targetHasSummary"
          theme="blue"
          :title="__('Ticket summary')"
          :description="
            __('The summary on #{0} will be updated.', [targetTicket])
          "
        />
        <!-- banner -->
        <div
          class="flex items-center gap-2 rounded-5 p-2 ring-1 ring-outline-elevation-2"
        >
          <TriangleAlert
            class="h-6 w-5 w-min-5 w-max-5 min-h-5 max-w-5 text-ink-yellow-5"
          />

          <div class="text-wrap text-sm text-ink-gray-7">
            <template v-for="(part, index) in warningParts" :key="index">
              <span v-if="part.isTicket" class="font-semibold">{{
                part.text
              }}</span>
              <template v-else>{{ part.text }}</template>
            </template>
          </div>
        </div>
      </div>
    </template>
    <template #actions>
      <Button
        class="w-full"
        variant="solid"
        :label="
          targetTicket
            ? __('Merge into #{0}', [targetTicket])
            : __('Pick a ticket')
        "
        :loading="mergeTicket.loading"
        :icon-left="targetTicket && LucideMerge"
        @click="handleTicketMerge"
      />
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import LucideInfo from "~icons/lucide/info";
import { Link } from "@/components";
import { __ } from "@/translation";
import { HDTicket } from "@/types/doctypes";
import { getErrorMessage } from "@/utils";
import {
  Alert,
  createListResource,
  createResource,
  Dialog,
  HoverCard,
  toast,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideMerge from "~icons/lucide/merge";
import TriangleAlert from "~icons/lucide/triangle-alert";
// interface P
interface Props {
  ticket: HDTicket;
}

interface E {
  (event: "update"): void;
  //   (event: "rowClick", row: any): void;
}

const props = defineProps<Props>();
const emit = defineEmits<E>();
const showDialog = defineModel<boolean>();

const isRtl = document.documentElement.dir === "rtl";

const mergeConditions = [
  {
    text: "Ticket must be Open or Paused.",
    code: "status_category in ['Open', 'Paused']",
  },
  {
    text: "Ticket must not already be merged.",
    code: "is_merged === 0",
  },
  {
    text: "Ticket must not be a WhatsApp ticket.",
    code: "source !== 'WhatsApp'",
  },
  {
    text: "Source and target tickets which are to be merged cannot be the same.",
  },
  {
    text: "If source ticket has a customer, target must belong to the same customer.",
    code: "customer === source.customer",
  },
  {
    text: "If source ticket has a raised_by, target must share the same raised_by.",
    code: "raised_by === source.raised_by",
  },
];

interface Filter {
  status_category: [string, string[] | string];
  is_merged: number;
  source: string[];
  name: string[];
  customer?: any;
  raised_by?: [string, string[] | string];
}

function getDefaultFilters() {
  const filters: Filter = {
    status_category: ["in", ["Open", "Paused"]],
    is_merged: 0,
    source: ["!=", "WhatsApp"],
    name: ["!=", props.ticket.name],
  };
  // if part of an organization show all tickets of the organization
  if (props.ticket.customer) {
    filters.customer = props.ticket.customer;
  }
  //  show all tickets of the person who raised the ticket
  if (props.ticket.raised_by) {
    filters.raised_by = ["like", `%${props.ticket.raised_by}%`];
  }
  return filters;
}

function boldTicketNumbers(message: string) {
  return message
    .split(/(#\d+)/)
    .map((text, index) => ({ text, isTicket: index % 2 === 1 }));
}

const targetTicket = ref(null);
const subject = ref(null);

const summaryParts = computed(() =>
  boldTicketNumbers(
    targetTicket.value
      ? __(
          "Everything in #{0} (messages, comments and files) will move into #{1}.",
          [props.ticket.name, targetTicket.value]
        )
      : __("Pick a ticket below. Everything in #{0} will move into it.", [
          props.ticket.name,
        ])
  )
);

const warningParts = computed(() =>
  boldTicketNumbers(
    __(
      "#{0} will be closed, and the customer will get an email saying so. You can't undo this.",
      [props.ticket.name]
    )
  )
);

const mergeTicket = createResource({
  url: "helpdesk.helpdesk.doctype.hd_ticket.api.merge_ticket",
  makeParams({ source, target }) {
    return {
      source,
      target,
    };
  },
  validate({ source, target }) {
    if (!source) throw { message: __("Category is required") };
    if (!target) throw { message: __("Ticket to merged with is required") };
  },
  onSuccess: () => {
    toast.success(__("Ticket merged successfully."));
    emit("update");

    showDialog.value = false;
    // open the target Ticket
    window.open(
      window.location.origin + "/helpdesk/tickets/" + targetTicket.value,
      "_blank"
    );
    targetTicket.value = null;
  },
  onError: (error: any) => {
    // A lost response (e.g. a proxy timeout) has no exc_type, yet the merge may have landed.
    toast.error(
      error.exc_type
        ? getErrorMessage(error)
        : __("Could not confirm the merge. Reloading the ticket.")
    );
    emit("update");
  },
});

const getTicketSubject = createListResource({
  doctype: "HD Ticket",
  filters: {
    name: ["=", targetTicket],
  },
  fields: ["subject"],
  onSuccess: (data: any) => {
    if (data.length > 0) {
      subject.value = data[0].subject;
    }
  },
});

// get_summary returns no summary while the feature is off
const targetSummary = createResource({
  url: "helpdesk.ai.summary.api.get_summary",
  onError() {},
});

const targetHasSummary = computed(
  () =>
    targetSummary.params?.ticket === targetTicket.value &&
    Boolean(targetSummary.data?.summary?.summary)
);

function handleTicketMerge() {
  mergeTicket.submit({
    source: props.ticket.name,
    target: targetTicket.value,
  });
}

watch(
  () => targetTicket.value,
  (newValue) => {
    if (newValue) {
      getTicketSubject.update({
        filters: {
          name: ["=", newValue],
        },
      });
      getTicketSubject.reload();
      // stop and drop the last target's read: a late reply would land under this params
      targetSummary.abort();
      targetSummary.reset();
      targetSummary.submit({ ticket: newValue });
    }
  }
);

watch(
  () => props.ticket.is_merged,
  (isMerged) => {
    if (isMerged) showDialog.value = false;
  }
);
</script>

<style scoped></style>
