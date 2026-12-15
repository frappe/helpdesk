<template>
  <Combobox :multiple="true">
    <Popover bare side="bottom" align="end">
      <template #trigger>
        <Button
          variant="subtle"
          icon-left="lucide-plus"
          :label="__('Add Assignee')"
          class="rtl:flex-row-reverse"
        />
      </template>
      <template #default>
        <div
          class="mt-1 rounded-6 bg-surface-base py-1 text-base shadow-2xl w-60"
        >
          <div class="relative px-1.5 pt-0.5">
            <ComboboxInput
              ref="search"
              class="form-input w-full bg-transparent"
              type="text"
              @change="
                (e) => {
                  query = e.target.value;
                }
              "
              :value="query"
              autocomplete="off"
              :placeholder="__('Search')"
            />
            <button
              class="absolute end-1.5 inline-flex h-7 w-7 items-center justify-center"
              @click="query = ''"
            >
              <LucideX class="w-4" />
            </button>
          </div>
          <ComboboxOptions class="my-2 max-h-64 overflow-y-auto px-1.5" static>
            <ComboboxOption
              v-show="users.length > 0"
              v-for="user in users"
              :key="user.name"
              :value="user"
              as="template"
              v-slot="{ active }"
              @click="
                (e) => {
                  e.stopPropagation();
                  addAssignee(user);
                }
              "
            >
              <li
                class="flex items-center rounded-4 p-1.5 w-full text-base"
                :class="{ 'bg-surface-gray-2': active }"
              >
                <div class="flex gap-2 items-center w-full select-none">
                  <Avatar
                    :shape="'circle'"
                    :image="user.user_image"
                    :label="user.agent_name"
                    size="lg"
                  />
                  <div class="flex flex-col gap-1 truncate">
                    <div class="font-semibold text-ink-gray-7 truncate">
                      {{ user.agent_name }}
                    </div>
                    <div class="text-ink-gray-6 truncate">
                      {{ user.email }}
                    </div>
                  </div>
                </div>
              </li>
            </ComboboxOption>
            <li
              v-if="users.length == 0"
              class="mt-1.5 rounded-5 p-1.5 text-base text-ink-gray-5"
            >
              {{ __("No results found") }}
            </li>
          </ComboboxOptions>
          <div class="border-t p-1.5 pb-0.5">
            <Button
              variant="ghost"
              class="w-full rtl:flex-row-reverse"
              icon-left="lucide-plus"
              :label="__('Invite agent')"
              @click="inviteAgents"
            />
          </div>
        </div>
      </template>
    </Popover>
  </Combobox>
  <ConfirmDialog
    v-model="showConfirmDialog.show"
    :title="showConfirmDialog.title"
    :message="showConfirmDialog.message"
    :onConfirm="showConfirmDialog.onConfirm"
  />
</template>

<script setup lang="ts">
import LucideX from "~icons/lucide/x";
import { assignmentRuleData } from "@/stores/assignmentRules";
import {
  Combobox,
  ComboboxInput,
  ComboboxOption,
  ComboboxOptions,
} from "@headlessui/vue";
import { Avatar, Popover } from "frappe-ui";
import { computed, inject, Ref, ref } from "vue";
import {
  disableSettingModalOutsideClick,
  setActiveSettingsTab,
} from "../settingsModal";
import { useAgentStore } from "@/stores/agent";
import { onMounted } from "vue";
import { __ } from "@/translation";
import ConfirmDialog from "@/components/ConfirmDialog.vue";

const emit = defineEmits(["addAssignee"]);
const query = ref("");
const { agents } = useAgentStore();
const isAssignmentRuleFormDirty = inject<Ref<boolean>>(
  "isAssignmentRuleFormDirty"
);
const showConfirmDialog = ref({
  show: false,
  title: "",
  message: "",
  onConfirm: () => {},
});

const users = computed(() => {
  let filteredAgents =
    agents.data?.filter(
      (user) =>
        !assignmentRuleData.value.users.some((u) => u.user === user.user)
    ) || [];

  if (query.value) {
    const val = query.value.toLowerCase();
    const isEmail = val.includes("@") || val.includes(".");
    filteredAgents = filteredAgents.filter((user) => {
      if (isEmail) {
        return user.email?.toLowerCase().includes(val);
      } else {
        return user.agent_name?.toLowerCase().includes(val);
      }
    });
  }
  return filteredAgents;
});

const addAssignee = (user) => {
  assignmentRuleData.value.users.push({
    user: user.user,
  });
  emit("addAssignee", user);
};

const inviteAgents = () => {
  if (isAssignmentRuleFormDirty.value) {
    showConfirmDialog.value = {
      show: true,
      title: __("Unsaved changes"),
      message: __(
        "Are you sure you want to leave? Unsaved changes will be lost."
      ),
      onConfirm: () => {
        // The user already agreed to drop the edits, so the tab switch must not ask again.
        disableSettingModalOutsideClick.value = false;
        setActiveSettingsTab("Invite Agents");
      },
    };
  } else {
    setActiveSettingsTab("Invite Agents");
  }
};

onMounted(() => {
  if (agents.loading || agents.data?.length || agents.list.promise) {
    return;
  }
  agents.fetch();
});
</script>
