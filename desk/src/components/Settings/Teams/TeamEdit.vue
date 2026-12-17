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
        <div
          class="grid grid-cols-8 items-center gap-3 text-sm text-ink-gray-5"
        >
          <div class="col-span-6 text-p-sm">
            {{ __("Members ({0})", teamMembers.length) }}
          </div>
        </div>
        <hr class="mt-2" />
        <div v-for="(member, idx) in teamMembers" :key="member.name">
          <div class="grid grid-cols-8 items-center gap-4 group">
            <div class="w-full p-2 ps-0 col-span-8">
              <AgentCard :agent="member" class="!py-0">
                <template #right>
                  <div class="flex min-w-0 items-center gap-2">
                    <!-- the settings panel is too narrow for pills below lg -->
                    <WorkingHoursTags
                      v-if="hoursOf[member.name]"
                      class="hidden shrink-0 lg:flex"
                      :names="hoursOf[member.name]"
                      :records="workingHoursList?.data || []"
                    />
                    <Dropdown
                      v-if="teamMembers.length > 1"
                      :options="memberDropdownOptions(member)"
                      align="end"
                      @update:open="
                        (open) => open && (isConfirmingDelete = false)
                      "
                    >
                      <Button icon="lucide-more-horizontal" variant="ghost" />
                    </Dropdown>
                  </div>
                </template>
              </AgentCard>
            </div>
          </div>
          <hr v-if="member !== teamMembers.at(-1)" />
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
import AgentCard from "../AgentCard.vue";
import { setActiveSettingsTab } from "../settingsModal";
import {
  recordsOf,
  useAgentHours,
  useWorkingHoursList,
  whileAgentShifts,
} from "../WorkingHours/workingHours";
import WorkingHoursTags from "../WorkingHours/WorkingHoursTags.vue";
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

/** Working hours per active agent; a member missing here shows no pills. */
const hoursOf = computed(() =>
  Object.fromEntries(
    (agentHours.value?.data || []).map((agent) => [
      agent.name,
      recordsOf(agent),
    ])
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
