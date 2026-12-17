<template>
  <SettingsLayoutBase
    :back-label="teamName"
    :on-back="() => emit('update:step', 'team-list')"
  >
    <template #header-actions>
      <div class="flex items-center gap-4">
        <div class="flex items-center justify-between gap-2 cursor-pointer">
          <Switch v-model="teamEnabled" v-if="!team.loading" />
          <span class="text-sm-medium text-ink-gray-7">
            {{ __("Enabled") }}
          </span>
        </div>
        <Dropdown
          align="end"
          :options="options"
          @update:open="(open) => open && (isConfirmingTeamDelete = false)"
        >
          <Button variant="ghost">
            <template #icon>
              <LucideMoreHorizontal class="h-4 w-4" />
            </template>
          </Button>
        </Dropdown>
      </div>
    </template>
    <template #header-bottom>
      <!-- Add member -->
      <div class="flex gap-2 items-center">
        <!-- Form control for search -->
        <div class="flex flex-col gap-1.5 w-full">
          <div class="flex gap-2">
            <div class="flex flex-1">
              <AgentSelector
                v-model="invitees"
                :existing-agents="teamMembers.map((m) => m.name)"
              />
            </div>
            <Button
              label="Add Member"
              variant="solid"
              :disabled="!invitees.length"
              @click="addMember(invitees)"
              class="h-8"
            >
              <template #prefix>
                <LucidePlus class="h-4 w-4 stroke-1.5" />
              </template>
            </Button>
          </div>
        </div>
      </div>
    </template>
    <template #content>
      <div class="w-full h-full" v-if="teamMembers?.length > 0">
        <!-- the same tracks as Settings › Agents, so the header and rows line up -->
        <div
          class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 text-p-sm text-ink-gray-5"
          :class="columns"
        >
          <div>{{ __("Members ({0})", teamMembers.length) }}</div>
          <div v-if="workingHoursList" class="hidden md:block">
            {{ __("Working hours") }}
          </div>
        </div>
        <hr class="mt-2" />
        <div role="list" :aria-label="__('Members')">
          <div
            v-for="member in teamMembers"
            :key="member.name"
            role="listitem"
            :aria-label="member.agent_name"
          >
            <div
              class="grid min-h-14 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 py-2.5"
              :class="columns"
            >
              <div class="flex min-w-0 items-center gap-x-2.5">
                <Avatar
                  :image="member.user_image"
                  :label="member.agent_name"
                  size="xl"
                />
                <div class="min-w-0">
                  <p class="truncate text-base-medium text-ink-gray-8">
                    {{ member.agent_name }}
                  </p>
                  <p class="mt-0.5 truncate text-sm text-ink-gray-5">
                    {{ member.email }}
                  </p>
                </div>
              </div>
              <!-- narrow: the pills go on a row under the name -->
              <div
                v-if="workingHoursList"
                class="col-span-2 min-w-0 md:col-span-1 md:col-start-2 md:row-start-1"
              >
                <AgentWorkingHours
                  v-if="agentOf[member.name]"
                  :model-value="recordsOf(agentOf[member.name])"
                  :records="workingHoursList.data || []"
                  :label="__('Working hours of {0}', [member.agent_name])"
                  @update:model-value="
                    setAgentWorkingHours(agentOf[member.name], $event)
                  "
                />
              </div>
              <div
                class="col-start-2 row-start-1 flex justify-end"
                :class="{ 'md:col-start-3': workingHoursList }"
              >
                <Dropdown
                  v-if="teamMembers.length > 1"
                  :options="memberDropdownOptions(member)"
                  align="end"
                  @update:open="(open) => open && (isConfirmingDelete = false)"
                >
                  <Button
                    icon="lucide-more-horizontal"
                    variant="ghost"
                    :aria-label="__('More for {0}', [member.agent_name])"
                  />
                </Dropdown>
              </div>
            </div>
            <hr v-if="member !== teamMembers.at(-1)" />
          </div>
        </div>
      </div>
      <div
        v-else
        class="flex flex-col items-center justify-center gap-4 h-full"
      >
        <div
          class="p-4 size-14.5 rounded-full bg-surface-gray-1 flex justify-center items-center"
        >
          <UserIcon class="size-6 text-ink-gray-6" />
        </div>
        <div class="flex flex-col items-center gap-1">
          <div class="text-base-medium text-ink-gray-6">
            {{ __("No members found") }}
          </div>
          <div class="text-p-sm text-ink-gray-5 max-w-60 text-center">
            {{ __("Add members to this team to get started.") }}
          </div>
        </div>
      </div>
    </template>
  </SettingsLayoutBase>
  <RenameTeamModal
    v-model="showRename"
    @onRename="
      () => {
        teamsList.reload();
        emit('update:step', 'team-list');
      }
    "
  />
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { useAgentStore } from "@/stores/agent";
import { assignmentRulesActiveScreen } from "@/stores/assignmentRules";
import { useConfigStore } from "@/stores/config";
import { useUserStore } from "@/stores/user";
import { __ } from "@/translation";
import { TeamListResourceSymbol } from "@/types";
import { ConfirmDelete } from "@/utils";
import {
  Avatar,
  Button,
  createDocumentResource,
  Dropdown,
  Switch,
  toast,
} from "frappe-ui";
import { computed, h, inject, markRaw, onMounted, ref } from "vue";
import RenameTeamModal from "./RenameTeamModal.vue";
import LucideLock from "~icons/lucide/lock";
import Settings from "~icons/lucide/settings-2";
import LucideUnlock from "~icons/lucide/unlock";
import UserIcon from "~icons/lucide/user";
import { setActiveSettingsTab } from "../settingsModal";
import {
  recordsOf,
  setAgentWorkingHours,
  useAgentHours,
  useWorkingHoursList,
  whileAgentShifts,
} from "../WorkingHours/workingHours";
import AgentWorkingHours from "../WorkingHours/AgentWorkingHours.vue";
import AgentSelector from "./components/AgentSelector.vue";

const props = defineProps<{
  teamName: string;
}>();

interface E {
  (event: "update:step", step: string, team?: string): void;
}
const emit = defineEmits<E>();

const { getUser } = useUserStore();
const { agents } = useAgentStore();
const teamsList = inject(TeamListResourceSymbol);

const { teamRestrictionApplied } = useConfigStore();
const invitees = ref<string[]>([]);

const team = createDocumentResource({
  doctype: "HD Team",
  name: props.teamName,
  auto: true,
  delete: {
    onSuccess() {
      toast.success(__("Team deleted successfully."));
      emit("update:step", "team-list");
    },
  },
});

const teamEnabled = computed({
  get() {
    return !team.doc?.disabled;
  },
  set(value: boolean) {
    if (!team.doc) return;
    team.doc.disabled = !value;
    team.setValue.submit(
      {
        disabled: !value,
      },
      {
        onSuccess: () => {
          toast.success(
            value
              ? __("Team enabled successfully.")
              : __("Team disabled successfully.")
          );
          team.reload();
        },
      }
    );
  },
});

const ignoreRestrictions = computed({
  get() {
    return !!team.doc?.ignore_restrictions;
  },
  set(value: boolean) {
    if (!team.doc) return;
    team.setValue.submit({
      ignore_restrictions: value,
    });
  },
});

const teamMembers = computed(() => {
  let users = team.doc?.users || [];
  return users.map((user) => {
    let _user = getUser(user.user);
    return {
      name: user.user,
      user_image: _user.user_image,
      agent_name: _user.full_name,
      email: _user.email,
    };
  });
});

const agentHours = whileAgentShifts(useAgentHours);
const workingHoursList = whileAgentShifts(useWorkingHoursList);

// Fixed tracks, as in Settings › Agents: member, working hours, menu.
const columns = computed(() =>
  workingHoursList.value ? "md:grid-cols-[minmax(0,1fr)_15rem_1.75rem]" : ""
);

/** Active agents by name; a member missing here shows no pills. */
const agentOf = computed(() =>
  Object.fromEntries(
    (agentHours.value?.data || []).map((agent) => [agent.name, agent])
  )
);

function removeMemberFromTeam(member: string) {
  const users = team.doc?.users?.filter((u) => u.user !== member);
  team.setValue.submit({
    users,
  });
}

function addMember(users: string[]) {
  const _users = team.doc.users.concat(users.map((user) => ({ user })));
  team.setValue.submit({
    users: _users,
  });
  invitees.value = [];
}

const showRename = ref({
  show: false,
  teamName: props.teamName,
});

const isConfirmingTeamDelete = ref(false);

const options = computed(() => [
  {
    label: __("View Assignment rule"),
    icon: markRaw(h(Settings, { class: "rotate-90" })),
    onClick: () => {
      assignmentRulesActiveScreen.value = {
        data: { name: team.doc?.assignment_rule },
        screen: "view",
      };
      setActiveSettingsTab("Assignment Rules");
    },
  },
  {
    label: __("Rename"),
    icon: "lucide-edit-3",
    onClick: () => {
      showRename.value = { show: true, teamName: props.teamName };
    },
  },
  ...(teamRestrictionApplied
    ? [
        {
          label: ignoreRestrictions.value
            ? __("Access only this team's tickets")
            : __("Access all team tickets"),
          icon: markRaw(ignoreRestrictions.value ? LucideLock : LucideUnlock),
          onClick: () => {
            ignoreRestrictions.value = !ignoreRestrictions.value;
            toast.success(
              ignoreRestrictions.value
                ? __("Team can now access all tickets.")
                : __("Team will only see their own tickets.")
            );
          },
        },
      ]
    : []),
  ...ConfirmDelete({
    isConfirmingDelete: isConfirmingTeamDelete,
    onConfirmDelete: () => team.delete.submit(),
  }),
]);

const isConfirmingDelete = ref(false);

const memberDropdownOptions = (member) => {
  return ConfirmDelete({
    onConfirmDelete: () => removeMemberFromTeam(member.name),
    isConfirmingDelete,
  });
};

onMounted(() => {
  if (agents.loading || agents.data?.length || agents.list.promise) {
    return;
  }
  agents.fetch();
});
</script>
