import { inject } from 'vue'
import { useSettingsDialog } from '@app/stores/settings'

export default {
  setup() {
    return useSettingsDialog(inject('socket'))
  },
}
