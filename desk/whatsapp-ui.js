import { execFileSync } from "child_process";
import fs from "fs";
import path from "path";

// The oldest whatsapp Helpdesk works with, from pyproject.toml's optional-frappe-dependencies;
// Frappe Cloud checks an installed whatsapp against it. A -dev minimum means whatsapp develop.
const WHATSAPP_REF = minimumWhatsAppRef();
const ON_BRANCH = !WHATSAPP_REF.startsWith("v");

const sibling = path.resolve(import.meta.dirname, "../../whatsapp");
const pinned = path.resolve(
  import.meta.dirname,
  ".cache/whatsapp",
  WHATSAPP_REF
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
  // A branch moves, so its clone is fetched again on every build.
  if (ON_BRANCH || !fs.existsSync(path.join(pinned, "ui/src"))) {
    fs.rmSync(pinned, { recursive: true, force: true });
    execFileSync(
      "git",
      [
        "clone",
        "--quiet",
        "--depth",
        "1",
        "--branch",
        WHATSAPP_REF,
        "https://github.com/frappe/whatsapp",
        pinned,
      ],
      { stdio: "inherit" }
    );
  }
  return pinned;
}

function minimumWhatsAppRef() {
  const pyproject = fs.readFileSync(
    path.resolve(import.meta.dirname, "../pyproject.toml"),
    "utf8"
  );
  const minimum = pyproject.match(
    /^\[tool\.bench\.optional-frappe-dependencies\][^[]*?^whatsapp\s*=\s*"[^"]*>=\s*([\d.]+(-dev)?)/ms
  );
  if (!minimum) {
    throw new Error("pyproject.toml names no minimum whatsapp version");
  }
  return minimum[2] ? "develop" : `v${minimum[1]}`;
}
