import { ROUTES } from '@helpdesk/shared/portalRoutes'
import { __ } from '@helpdesk/shared/translation'
import { articleCountLabel } from '@app/stores/knowledgeBase'

export default {
  props: {
    categories: Array,
    columns: Number,
  },
  setup() {
    return { t: __, routes: ROUTES, articleCountLabel }
  },
}
