import frappeUIPreset, { content as frappeUIContent } from "frappe-ui/tailwind";

export default {
  presets: [frappeUIPreset],
  content: [
    "./index.html",
    "./src/**/*.{vue,js,ts,jsx,tsx}",
    ...(Array.isArray(frappeUIContent) ? frappeUIContent : typeof frappeUIContent === 'string' ? [frappeUIContent] : []),
    // frappe-ui's own content list leaves experimental/ListView out; helpdesk
    // still renders it, so its classes have to be scanned here.
    "./node_modules/frappe-ui/experimental/ListView/**/*.{vue,js,ts,jsx,tsx}",
    "../../frappe/ui/src/**/*.{vue,js,ts,jsx,tsx}",
    "../shared/src/**/*.{vue,js,ts}",
    // @whatsapp/ui's icons are lucide-* classes, generated only when scanned;
    // it comes from the app beside Helpdesk, else from the release whatsapp-ui.js pins
    "../../whatsapp/ui/src/**/*.{vue,js,ts}",
    "./.cache/whatsapp/*/ui/src/**/*.{vue,js,ts}",
    // studio's NewTicketForm, rendered by the desk
    "../studio/helpdesk/components/**/*.vue",
  ],
  plugins: [
    require("@tailwindcss/typography"),
    require("tailwindcss-rtl"),
    function ({ addUtilities }) {
      addUtilities({
        ".hide-scrollbar": {
          "scrollbar-width": "none",
          "-ms-overflow-style": "none",
          "&::-webkit-scrollbar": {
            display: "none",
          },
        },
      });
    },
  ],
};
