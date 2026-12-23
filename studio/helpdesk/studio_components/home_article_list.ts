import { ROUTES } from '@helpdesk/shared/portalRoutes'
import { prefetchOnHover } from '@app/stores/knowledgeBase'

export default {
  props: {
    articles: Array,
  },
  setup() {
    return { routes: ROUTES, prefetchOnHover }
  },
}
