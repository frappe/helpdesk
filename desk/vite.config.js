import frameworkUI from "@framework/ui/vite";
import vue from "@vitejs/plugin-vue";
import vueJsx from "@vitejs/plugin-vue-jsx";
import path from "path";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";
import {
  getLocalFrappeUIDevConfig,
  importFrappeUIPlugin,
} from "./vite-helpers.ts";
import { whatsappUISource } from "./whatsapp-ui.js";

export default defineConfig(async ({ mode }) => {
  const { useLocalFrappeUI, localFrappeUIAliases } = getLocalFrappeUIDevConfig({
    mode,
    rootDir: import.meta.dirname,
  });

  const frappeui = await importFrappeUIPlugin({ useLocalFrappeUI });
  const config = {
    plugins: [
      frappeui({
        frappeProxy: true,
        lucideIcons: true,
        jinjaBootData: true,
        buildConfig: {
          outDir: `../helpdesk/public/desk`,
          emptyOutDir: true,
          indexHtmlPath: "../helpdesk/www/helpdesk/index.html",
        },
        frappeTypes: {
          input: {
            helpdesk: [
              "hd_ticket_status",
              "hd_ticket",
              "hd_service_holiday_list",
              "hd_service_level_agreement",
              "hd_agent",
              "hd_team",
              "hd_customer",
            ],
            frappe: ["assignment_rule", "contact"],
          },
        },
      }),
      frameworkUI(),

      vue(),
      vueJsx(),
      VitePWA({
        registerType: "autoUpdate",
        devOptions: {
          enabled: true,
        },
        workbox: {
          cleanupOutdatedCaches: true,
          maximumFileSizeToCacheInBytes: 5 * 1024 * 1024,
        },
        manifest: {
          display: "standalone",
          name: "Frappe Helpdesk",
          short_name: "Helpdesk",
          start_url: "/helpdesk",
          description:
            "Modern, Streamlined, Free and Open Source Customer Service Software",
          icons: [
            {
              src: "/assets/helpdesk/desk/manifest/manifest-icon-192.maskable.png",
              sizes: "192x192",
              type: "image/png",
              purpose: "any",
            },
            {
              src: "/assets/helpdesk/desk/manifest/manifest-icon-192.maskable.png",
              sizes: "192x192",
              type: "image/png",
              purpose: "maskable",
            },
            {
              src: "/assets/helpdesk/desk/manifest/manifest-icon-512.maskable.png",
              sizes: "512x512",
              type: "image/png",
              purpose: "any",
            },
            {
              src: "/assets/helpdesk/desk/manifest/manifest-icon-512.maskable.png",
              sizes: "512x512",
              type: "image/png",
              purpose: "maskable",
            },
          ],
        },
      }),
    ],
    server: {
      allowedHosts: true,
      fs: {
        // ".." = apps/helpdesk; "../.." = apps/, so the linked @framework/ui
        // (apps/frappe/ui) can be served from source in dev.
        allow: ["..", "../.."],
      },
    },
    resolve: {
      alias: {
        "@": path.resolve(import.meta.dirname, "src"),
        "tailwind.config.js": path.resolve(
          import.meta.dirname,
          "tailwind.config.js"
        ),
        "@whatsapp/ui": whatsappUISource(),
        // @whatsapp/ui imports @framework/ui source paths its exports map leaves out
        "@framework/ui/components": path.resolve(
          import.meta.dirname,
          "node_modules/@framework/ui/src/components"
        ),
        // @framework/ui still imports the `frappe-ui/editor-style.css` subpath,
        // dropped in frappe-ui 1.0.0-beta.63 (the editor entrypoint pulls its
        // own stylesheet now). Point it at the real file until frappe drops it.
        "frappe-ui/editor-style.css": path.resolve(
          import.meta.dirname,
          "node_modules/frappe-ui/src/molecules/editor/style.css"
        ),
        // ...localFrappeUIAliases,
      },
      // frappe-ui is served from source (excluded from optimizeDeps) and the
      // submodule ships its own node_modules with older tiptap/ProseMirror.
      // Force a single copy of each so the editor doesn't load two
      // prosemirror-state instances (RangeError: different instances of a keyed plugin).
      dedupe: [
        // @framework/ui imports from vue/frappe-ui; force a single instance of
        // each so its Combobox shares helpdesk's frappe-ui, not a second copy.
        // vue-router and dompurify are peers of @framework/ui, so they have
        // to come from helpdesk's copies
        "vue",
        "vue-router",
        "frappe-ui",
        // studio's NewTicketForm imports it from outside desk/
        "@framework/ui",
        "dompurify",
        "reka-ui",
        "@tiptap/core",
        "@tiptap/pm",
        // shared/ imports these from outside desk/
        "@tiptap/extension-table",
        "@tiptap/extension-text-align",
        "@tiptap/extension-text-style",
        "@tiptap/starter-kit",
        "prosemirror-state",
        "prosemirror-model",
        "prosemirror-transform",
        "prosemirror-view",
        "prosemirror-keymap",
        "prosemirror-commands",
        "prosemirror-history",
        "prosemirror-gapcursor",
        "prosemirror-tables",
        // shared/ imports it from outside desk/
        "vuedraggable",
        // @whatsapp/ui imports these from a whatsapp checkout, which has no node_modules
        "@vueuse/core",
        "@codemirror/autocomplete",
        "@codemirror/state",
        "@codemirror/view",
        // lang-python, lint and the lezer grammars nest their own copies: a second copy
        // drops the syntax colours and lint marks in the code editor
        "@codemirror/language",
        "@lezer/common",
      ],
    },
    optimizeDeps: {
      include: [
        "tailwind.config.js",
        "prosemirror-state",
        "prosemirror-view",
        "prosemirror-gapcursor",
        "prosemirror-tables",
        "lowlight",
        "interactjs",
        // frappe-ui's raw code editor and @framework/ui's languages must share one
        // @codemirror/state, so both take the pre-bundled copies
        "@codemirror/state",
        "@codemirror/view",
        "@codemirror/language",
        "@codemirror/commands",
        "@codemirror/autocomplete",
        "@codemirror/search",
        "@codemirror/lint",
        "@codemirror/lang-json",
        "@codemirror/lang-python",
        "@lezer/highlight",
      ],
      exclude: [
        "frappe-ui",
        "@framework/ui",
        "@helpdesk/shared",
        "@whatsapp/ui",
      ],
    },
  };
  return config;
});
