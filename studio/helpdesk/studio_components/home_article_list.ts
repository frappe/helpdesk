import ArticleIcon from '@helpdesk/shared/ArticleIcon.vue'
import { ROUTES } from '@helpdesk/shared/portalRoutes'
import { prefetchOnHover } from '@app/stores/knowledgeBase'

export default {
  props: {
    articles: Array,
  },
  setup() {
    return { ArticleIcon, routes: ROUTES, prefetchOnHover }
  },
}
