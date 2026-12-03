import CategoryIcon from '@helpdesk/shared/CategoryIcon.vue'
import { ROUTES } from '@helpdesk/shared/portalRoutes'
import { __ } from '@helpdesk/shared/translation'
import { articleCountLabel } from '@app/stores/knowledgeBase'

export default {
  props: {
    categories: Array,
    columns: Number,
  },
  setup() {
    return { CategoryIcon, t: __, routes: ROUTES, articleCountLabel }
  },
}
