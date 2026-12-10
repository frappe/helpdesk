import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import type { Api } from "./api";

export const PASSWORD = "E2e-Helpdesk-2026!";
export const CUSTOMER_ORG = "E2E Customer Org";

export type PersonaKey =
  | "admin"
  | "manager"
  | "agent"
  | "agent2"
  | "customer"
  | "customerManager";

export interface Persona {
  email: string;
  firstName: string;
  roles: string[];
  kind: "agent" | "customer";
}

export const personas: Record<Exclude<PersonaKey, "admin">, Persona> = {
  manager: agent("manager", "Mona", ["Agent", "Agent Manager"]),
  agent: agent("agent", "Arjun", ["Agent"]),
  agent2: agent("agent2", "Bela", ["Agent"]),
  customer: customer("customer", "Cora", ["HD Customer"]),
  customerManager: customer("customer-manager", "Dev", [
    "HD Customer",
    "HD Customer Manager",
  ]),
};

export function emailOf(key: PersonaKey) {
  return key === "admin" ? "Administrator" : personas[key].email;
}

// Written by the setup project, read by every spec worker after it.
const USER_IDS = "e2e/.auth/users.json";
let userIds: Record<string, string> | undefined;

/** A persona's User ID: Frappe names users by a random ID, not their email. */
export function userOf(key: PersonaKey): string {
  if (key === "admin") return "Administrator";
  userIds ??= JSON.parse(readFileSync(USER_IDS, "utf8"));
  return userIds![key];
}

export function storageStateOf(key: PersonaKey) {
  return `e2e/.auth/${key}.json`;
}

/** Idempotently create every persona with its roles, HD Agent or Contact. */
export async function seedPersonas(api: Api) {
  const ids: Record<string, string> = {};
  for (const [key, persona] of Object.entries(personas)) {
    const user = await ensureUser(api, persona);
    ids[key] = user;
    if (persona.kind === "agent") await ensureAgent(api, persona, user);
    else await ensureContact(api, persona, user);
  }
  await ensureCustomerOrg(api);
  mkdirSync(dirname(USER_IDS), { recursive: true });
  writeFileSync(USER_IDS, JSON.stringify(ids));
  userIds = ids;
}

function agent(slug: string, firstName: string, roles: string[]): Persona {
  return { email: `e2e-${slug}@example.com`, firstName, roles, kind: "agent" };
}

function customer(slug: string, firstName: string, roles: string[]): Persona {
  return { email: `e2e-${slug}@example.com`, firstName, roles, kind: "customer" };
}

async function ensureUser(api: Api, persona: Persona): Promise<string> {
  const roles = persona.roles.map((role) => ({ role }));
  const name = await api.exists("User", { email: persona.email });
  if (name) {
    await api.update("User", name, { roles, enabled: 1 });
    return name;
  }
  const user = await api.insert("User", {
    email: persona.email,
    first_name: persona.firstName,
    last_name: "E2E",
    send_welcome_email: 0,
    user_type: persona.kind === "agent" ? "System User" : "Website User",
    new_password: PASSWORD,
    roles,
  });
  return user.name;
}

async function ensureAgent(api: Api, persona: Persona, user: string) {
  const name = await api.exists("HD Agent", { user });
  if (name) return api.update("HD Agent", name, { is_active: 1 });
  await api.insert("HD Agent", {
    user,
    agent_name: `${persona.firstName} E2E`,
    is_active: 1,
  });
}

async function ensureContact(api: Api, persona: Persona, user: string) {
  if (await api.exists("Contact", { email_id: persona.email })) return;
  await api.insert("Contact", {
    first_name: persona.firstName,
    last_name: "E2E",
    email_id: persona.email,
    user,
    email_ids: [{ email_id: persona.email, is_primary: 1 }],
  });
}

async function ensureCustomerOrg(api: Api) {
  const contacts = await Promise.all(
    [personas.customer, personas.customerManager].map((persona) =>
      api.exists("Contact", { email_id: persona.email })
    )
  );
  const rows = contacts.map((contact_name, index) => ({
    contact_name,
    is_manager: index === 1 ? 1 : 0,
  }));
  if (await api.exists("HD Customer", { name: CUSTOMER_ORG })) {
    return api.update("HD Customer", CUSTOMER_ORG, { contacts: rows });
  }
  await api.insert("HD Customer", { customer_name: CUSTOMER_ORG, contacts: rows });
}
