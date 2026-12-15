import { computed } from "vue";
import { defineStore } from "pinia";
import { createListResource } from "frappe-ui";

export const useAgentStore = defineStore("agent", () => {
  const agents = createListResource({
    doctype: "HD Agent",
    fields: ["name", "agent_name", "user", "user.user_image", "user.email"],
    filters: { is_active: 1 },
    pageLength: 99999,
  });

  const dropdown = computed(() =>
    agents.data?.map((o) => ({
      label: o.agent_name,
      value: o.name,
      image: o.user_image,
    }))
  );

  function searchAgents(query: string) {
    return agents.data.filter((a) =>
      a.user?.toLowerCase().includes(query.toLowerCase())
    );
  }

  // Readers of the list share one fetch; a fetch already in flight counts.
  function loadOnce() {
    if (!agents.data && !agents.loading) agents.fetch();
  }

  return {
    dropdown,
    agents,
    searchAgents,
    loadOnce,
  };
});
