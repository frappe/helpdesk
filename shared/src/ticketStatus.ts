// Spelt out so Tailwind's scanner sees every class.
const STATUS_DOT_CLASSES: Record<string, string> = {
  black: "!text-ink-gray-9",
  gray: "!text-gray-500",
  blue: "!text-blue-500",
  green: "!text-green-500",
  red: "!text-red-500",
  pink: "!text-pink-500",
  orange: "!text-orange-500",
  amber: "!text-amber-500",
  yellow: "!text-yellow-500",
  cyan: "!text-cyan-500",
  teal: "!text-teal-500",
  violet: "!text-violet-500",
  purple: "!text-purple-500",
};

export function statusDotClass(color?: string | null): string {
  return (
    STATUS_DOT_CLASSES[color?.toLowerCase() ?? ""] ?? STATUS_DOT_CLASSES.gray
  );
}
