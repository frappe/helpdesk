import { inject } from 'vue'
import AvatarRow from '@helpdesk/shared/AvatarRow.vue'
import KnowledgeBaseForm from '@helpdesk/shared/settings/KnowledgeBaseForm.vue'
import PortalPermissionsForm from '@helpdesk/shared/settings/PortalPermissionsForm.vue'
import SettingsBackButton from '@helpdesk/shared/settings/SettingsBackButton.vue'
import { useSettingsDialog } from '@app/stores/settings'

export default {
  setup() {
    return {
      AvatarRow,
      KnowledgeBaseForm,
      PortalPermissionsForm,
      SettingsBackButton,
      ...useSettingsDialog(inject('socket')),
    }
  },
}
