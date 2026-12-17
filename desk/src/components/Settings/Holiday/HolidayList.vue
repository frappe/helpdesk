<template>
  <div
    v-if="holidayList.list.loading && !holidayList.list.data"
    class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
  >
    <LoadingIndicator class="w-4" />
  </div>
  <div v-else class="-ms-2 grow">
    <EmptyState
      v-if="!holidayList.list.loading && !holidayList.list.data?.length"
      variant="badge"
      :icon="Briefcase"
      :title="__('No holiday lists found')"
      :on-create="goToNew"
      :on-clear-filters="
        holidaySearchRef ? () => (holidaySearchRef = '') : undefined
      "
    />
    <div v-else>
      <div class="flex text-sm text-ink-gray-5">
        <div class="ms-2">{{ __("Schedule name") }}</div>
      </div>
      <hr class="mx-2 mt-2" />
      <div>
        <div
          v-for="(holiday, index) in holidayList.list.data"
          :key="holiday.name"
        >
          <HolidayListItem :data="holiday" />
          <hr v-if="index !== holidayList.list.data.length - 1" class="mx-2" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import HolidayListItem from "./HolidayListItem.vue";
import { LoadingIndicator } from "frappe-ui";
import Briefcase from "~icons/lucide/briefcase";

import { inject, type Ref } from "vue";
import {
  holidayListActiveScreen,
  resetHolidayData,
} from "@/stores/holidayList";
import { HolidayListResourceSymbol } from "@/types";

const holidayList = inject(HolidayListResourceSymbol);
const holidaySearchRef = inject<Ref<string>>("holidaySearchRef");

const goToNew = () => {
  resetHolidayData();
  holidayListActiveScreen.value = {
    screen: "view",
    data: null,
  };
};
</script>
