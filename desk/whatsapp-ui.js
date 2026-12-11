import { execFileSync } from "child_process";
import fs from "fs";
import path from "path";

// The oldest whatsapp release Helpdesk works with, from pyproject.toml's
// optional-frappe-dependencies; Frappe Cloud checks an installed whatsapp against it.
const WHATSAPP_TAG = minimumWhatsAppTag();

const sibling = path.resolve(import.meta.dirname, "../../whatsapp");
const pinned = path.resolve(
  import.meta.dirname,
  ".cache/whatsapp",
  WHATSAPP_TAG
);

// The whatsapp app is optional on a site, so Helpdesk always builds its WhatsApp screens and
// shows them only where the app is installed.
export function whatsappUISource() {
  const checkout = fs.existsSync(path.join(sibling, "ui/src"))
    ? sibling
    : clonePinnedRelease();
  return path.join(checkout, "ui/src");
}

function clonePinnedRelease() {
  if (!fs.existsSync(path.join(pinned, "ui/src"))) {
    fs.rmSync(pinned, { recursive: true, force: true });
    execFileSync(
      "git",
      [
        "clone",
        "--quiet",
        "--depth",
        "1",
        "--branch",
        WHATSAPP_TAG,
        "https://github.com/frappe/whatsapp",
        pinned,
      ],
      { stdio: "inherit" }
    );
  }
  return pinned;
}

function minimumWhatsAppTag() {
  const pyproject = fs.readFileSync(
    path.resolve(import.meta.dirname, "../pyproject.toml"),
    "utf8"
  );
  const minimum = pyproject.match(
    /^\[tool\.bench\.optional-frappe-dependencies\][^[]*?^whatsapp\s*=\s*"[^"]*>=\s*([\d.]+)/ms
  )?.[1];
  if (!minimum) {
    throw new Error("pyproject.toml names no minimum whatsapp version");
  }
  return `v${minimum}`;
}
