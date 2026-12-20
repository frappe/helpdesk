import { footer } from '@app/composables/useKnowledgeBaseHeader'
import { useSession } from '@app/stores/session'

export default {
  setup() {
    const { brandLogo, brandName } = useSession()
    return { footer, brandLogo, brandName }
  },
}
