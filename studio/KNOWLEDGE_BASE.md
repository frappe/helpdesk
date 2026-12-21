# Knowledge base

Agents write articles in the desk at `/helpdesk/kb`. Customers and guests read them in the portal at `/help`. This file follows an article from the database to both apps. For how the portal itself is built, read [`README.md`](README.md).

## Data

| DocType | Folder under `helpdesk/helpdesk/doctype/` | Holds |
|---|---|---|
| `HD Article` | `hd_article` | title, category, content, excerpt, author, `status`, `visibility`, `title_slug`, views, `weight`, `pinned`, `pinned_order` |
| `HD Article Category` | `hd_article_category` | name, description, icon, `pinned`, `pinned_order` |
| `HD Article Feedback` | `hd_article_feedback` | one vote per user or guest visitor: 0 none, 1 like, 2 dislike |

`HD Settings` holds the site-wide switches on its knowledge base tab:

- `public_knowledge_base`: guests can read the KB. If it is off, guests must sign in.
- `prefer_knowledge_base`: the customer home is the KB (`/help`), not the ticket list (`/help/my-tickets`).
- `allow_anonymous_article_voting`: guests can vote.
- `banner_image`, `banner_preset`: the banner on the KB home. The presets (Soft Grain, the default, Aurora Mist, Aurora Mint, Aurora Dusk and Mesh Blue) live in `shared/src/knowledgeBaseBanner.ts`; dark mode derives its colours from them.
- `banner_title`, `banner_subtitle`: the KB home heading and the text under it. Empty uses the default text.
- `show_footer`, `footer_tagline`, `footer_copyright`, `footer_items`, `social_links`: the KB footer. `footer_items` is a `Top Bar Item` table, as in Website Settings: a row without `parent_label` is a column; link rows name their column in `parent_label`. `social_links` is a `Top Bar Item` table too. `validate_footer` allows at most four columns with different titles and only web, email and `/` links in both tables.

A category `icon` is a lucide name (`lucide-rocket`) or an image URL. `shared/src/CategoryIcon.vue` draws either, and every place that shows a category icon uses it. The desk category dialog uploads images through `upload_category_icon`, which accepts only PNG, JPG and SVG, strips scripts and event handlers from SVGs, and saves them as public, unattached files in `Home/Category Icons` under a random name. Saving a category with an uploaded icon attaches that file to the category (`attached_to_field` `icon`). When the dialog closes, `discard_category_icon_uploads` deletes the caller's uploads from that dialog that no category took on. Deleting a category first hands its icon files to another category using the same URL, because Frappe deletes a deleted doc's attachments; with none left, the file goes with it. `get_category_icons` lists icon files attached to categories, newest first, and the image icons categories already use, each with the names of the categories that use it. The list filters on `attached_to_doctype`, which File indexes; File has no index on `folder`. The picker shows them, and this dialog's uploads, under Custom; its search matches them by those category names and lucide icons by name. Hovering or focusing an uploaded icon shows a delete button. Clicking it calls `delete_category_icon` straight away, with no confirm, which sets the categories using the icon back to the default icon and deletes its files in `Home/Category Icons`. The category dialog owns this call; `IconPicker` only emits `delete` and shows the button loading. The desk category list reloads, so those categories show the default icon at once, and a toast confirms the delete. It refuses lucide names, and leaves files outside that folder alone.

Within a category, every article list (`get_articles` with a `category`, `get_subcategory_articles`, `get_kb_sidebar`) sorts by `weight` first, heaviest on top. Pins never touch the weight; Featured reads them by `pinned_order`.

## Who can read what

Only `Published` articles are readable outside the desk. `visibility` then decides who sees an article:

| Visibility | Guest | Customer | Agent |
|---|---|---|---|
| `Public` | yes, if `public_knowledge_base` is on | yes | yes |
| `Customers` | no | yes | yes |
| `Private` | no | no | yes |

Agents see every article, in every status. A signed-in user without a customer role sees only `Public`.

The rules live in `hd_article/hd_article.py`:

- `make_article_filters()` builds the filters that every list query uses.
- `can_view_article()` checks one article.
- `permission_query` and `has_permission` apply the same rules to Frappe permissions. `helpdesk/hooks.py` registers them.

A category has no visibility field. `get_category_visibility()` in `hd_article_category.py` reads it from the category's articles. An article that joins a category can only get stricter visibility, never wider (`get_stricter_visibility()`).

The `General` category is reserved. It cannot be renamed or deleted.

## APIs

`helpdesk/api/knowledge_base.py` has the KB endpoints.

- **Reads** (guests allowed, `GET`): `get_categories`, `get_articles`, `get_featured_articles`, `get_subcategory_articles`, `get_kb_sidebar`, `get_article`, `search_articles`. `/help/articles/<name>-<title slug>.md` serves an article as plain Markdown (`ArticleMarkdownPage`; the slug is optional), the link Copy for LLM and Open in Claude/ChatGPT use.
- **Crawler and LLM routes** (`helpdesk/api/knowledge_base_sitemap.py`, page renderers): `/llms.txt` lists the public articles as Markdown links grouped by category, and the site's `/sitemap.xml` gains their portal URLs with `lastmod`, after the links it already had. Both show what a guest may read whoever asks, from one list cached for 5 minutes (`get_public_articles`) and cleared whenever an article or HD Settings is saved; the three responses also allow browsers and CDNs to reuse them for 5 minutes (`Cache-Control: public, max-age=300`), and list no articles while the knowledge base needs sign-in. The `.md` article response names the portal page in a `Link: rel="canonical"` header. `/robots.txt` serves Frappe's value (Website Settings, then `conf.robots_txt`) unchanged, and only when that is empty a default that blocks the desk (`/helpdesk/`) but not the old `/helpdesk/kb-public` URLs, which redirect to `/help`, and names `/sitemap.xml` and `/llms.txt`.
- **Guest writes** (`POST`, rate limited): `vote_on_article`, `increment_views`. A guest voter is known by the `hd_visitor` cookie.
- **Agent only**:
  - Categories: `create_category`, `merge_category`, `delete_category`, `get_category_delete_summary`, `get_category_options`, `get_category_visibility`, `set_category_visibility`, `get_category_access`, `get_general_category`.
  - Articles: `move_to_category` (also restores an archived article as a draft), `archive_articles`, `delete_articles`, `bulk_delete` (the list's Delete, in one request), `get_cited_articles`, `set_pinned_articles`.
  - `search_categories` is the link search for HD Article Category, registered in `standard_queries`. It labels a subcategory `Parent › Sub`.

Every guest endpoint calls `validate_public_access()` first. Keep that call in any new guest endpoint.

Other files:

- `helpdesk/api/article.py`: `get_related` (articles for a ticket), `get_article_stats` and search helpers.
- `helpdesk/search.py`: the RediSearch index for articles. `after_migrate` and a scheduled job build it.
- `helpdesk/api/config.py`: `get_config` gives the portal its KB flags, banner and KB form scripts.

## Desk: authoring

| What | Where |
|---|---|
| Article and category list | `desk/src/pages/knowledge-base/KnowledgeBaseAgent.vue` (`/helpdesk/kb`) |
| Read and edit an article | `desk/src/pages/knowledge-base/Article.vue` (`/helpdesk/kb/articles/:articleId`) |
| New article | `desk/src/pages/knowledge-base/NewArticle.vue` |
| Category, access, move, merge and weight dialogs | `desk/src/components/knowledge-base/` |
| Desk KB state | `desk/src/stores/knowledgeBase.ts` |
| KB settings tab | `desk/src/components/Settings/KnowledgeBase/KnowledgeBase.vue` |

The desk links to the portal copy of an article with `CUSTOMER_PORTAL_ROOT + ROUTES.article(...)` from `@helpdesk/shared`.

## Portal: reading

| Page | URL | Data |
|---|---|---|
| `public_kb` | `/help` | `get_categories`, `get_articles` (popular or recent), `get_featured_articles` |
| `categories` | `/help/categories` | `get_categories` |
| `category` | `/help/category/:category` | `get_articles` for one category, 20 at a time as the reader scrolls |
| `article` | `/help/articles/:name-slug` | `get_article`, `increment_views`, `vote_on_article`, `/help/articles/<name>.md` |

All four pages allow guests and use `useKnowledgeBaseHeader` and the `kb_settings` and `footer` Studio Components. The sidebar, the article cache and hover prefetch are in `studio/helpdesk/stores/knowledgeBase.ts`. The article parts (body, contents, feedback, sidebar, "copy for LLM") are in `studio/helpdesk/components/knowledge_base/`.

Search (`PortalArticleSearch`) and the article suggestions on the new ticket form both use `useArticleSearch`, which calls `search_articles`.

## Settings shared by both apps

The KB look and feel (banner, pinned categories and articles, header links, footer) has one form, `shared/src/settings/KnowledgeBaseForm.vue`, in four tabs: Home page, Header, Footer and Access. The desk Settings tab and the portal Settings dialog both render it.

`shared/src/settings/knowledgeBaseDraft.ts` holds the unsaved draft. It writes `HD Settings`, the category and article pins and the header links. Header links are stored in an `HD Form Script` with `apply_to_knowledge_base` set.

`?preview=1` on the KB home shows the unsaved draft (`shared/src/knowledgeBasePreview.ts`). Preview is always available; without edits it shows the saved look.

## Old URLs

`website_redirects` in `helpdesk/hooks.py` keeps the URLs of the old portal working:

| Old | New |
|---|---|
| `/helpdesk/kb-public` | `/help` |
| `/helpdesk/kb-public/articles/<name>` | `/help/articles/<name>` |
| `/helpdesk/kb-public/<category>` | `/help/category/<category>` |

## Tests

- Backend: `helpdesk/tests/api/test_knowledge_base.py` (public reads, customer-only articles, permissions, category access, search), `helpdesk/tests/api/test_knowledge_base_sitemap.py` (`/llms.txt`, KB sitemap, robots.txt), `helpdesk/tests/api/test_article.py`, `helpdesk/tests/test_search.py`, and the DocType tests in `hd_article` and `hd_article_category`.
- End to end: `e2e/tests/knowledge-base/` has the portal walkthrough and the agent spec. `e2e/helpers/portal.ts` makes categories and articles over REST.

When you add a guest endpoint, add a test that a guest is refused while `public_knowledge_base` is off.
