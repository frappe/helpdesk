import { ROUTES } from '@helpdesk/shared/portalRoutes'
import { __ } from '@helpdesk/shared/translation'
import { useSession } from '@app/stores/session'

// What every page's blocks and tab title bind.
export function usePage() {
  return { t: __, routes: ROUTES, brandName: useSession().brandName }
}
