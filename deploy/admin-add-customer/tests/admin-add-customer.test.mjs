/* admin-add-customer kit: unit tests for the "Add New Customer" form rules and request body.
 *
 *   node --test deploy/admin-add-customer/tests/admin-add-customer.test.mjs
 *
 * The chunks import the whole SPA, so the helpers are lifted out of the published files' text and evaluated on
 * their own: the test runs the shipped code (frontend/assets/AdminAddCustomer-AAC1.js and PhoneField-PH1.js).
 * Also checks that the Customers page imports the dialog and gates the button on CUSTOMER.CREATE.
 */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const assets = new URL("../../../frontend/assets/", import.meta.url);
const read = (f) => readFileSync(new URL(f, assets), "utf8");

// PhoneField without React: its validation helpers only.
const phoneSrc = read("PhoneField-PH1.js").replace(/import \{[^}]*\} from "\.\/index-DI5X4c9f\.js";/, "const React = {}, X = {};");
const phone = await import("data:text/javascript;base64," + Buffer.from(phoneSrc).toString("base64"));

const chunk = read("AdminAddCustomer-AAC1.js");
const lift = (name) => {
  const start = chunk.indexOf(`export function ${name}(`);
  assert.ok(start >= 0, `${name} not found`);
  let depth = 0;
  for (let k = chunk.indexOf("{", start); k < chunk.length; k++) {
    if (chunk[k] === "{") depth++;
    else if (chunk[k] === "}" && --depth === 0) return chunk.slice(start + "export ".length, k + 1);
  }
  throw new Error(`${name} is not balanced`);
};
const constLine = (name) => chunk.match(new RegExp(`const ${name} = [^\\n]*;`))[0];
const { validateCustomer, toRequest } = new Function(
  "emailError",
  "phoneError",
  `${constLine("GSTIN_RE")}\n${constLine("PIN_RE")}\n${lift("validateCustomer")}\n${lift("toRequest")}\nreturn { validateCustomer, toRequest };`
)(phone.emailError, phone.phoneError);

const good = {
  fullName: " Asha Rao ",
  email: "asha@example.test",
  mobileNumber: "+919876543210",
  companyName: "",
  dateOfBirth: "1990-05-17",
  gender: "2",
  addressLine1: "12 Test Street",
  addressLine2: "Test Layout",
  postalCode: "560001",
  city: "Bengaluru",
  state: "Karnataka",
  country: "India",
  gstin: "29abcde1234f1z5",
  defaultLocationId: ""
};

test("a complete form has no errors", () => {
  assert.deepEqual(validateCustomer(good), {});
});

test("only name, email and mobile are required (16 Dec 2026: profile fields optional)", () => {
  const empty = Object.fromEntries(Object.keys(good).map((k) => [k, ""]));
  const e = validateCustomer(empty);
  assert.deepEqual(Object.keys(e).sort(), ["email", "fullName", "mobileNumber"]);
  const minimal = { ...empty, fullName: "Asha Rao", email: "asha@example.test", mobileNumber: "+919876543210" };
  assert.deepEqual(validateCustomer(minimal), {});
  const r = toRequest(minimal);
  for (const k of ["addressLine1", "addressLine2", "postalCode", "city", "state", "country", "dateOfBirth", "gender"]) {
    assert.equal(r[k], null, `${k} is sent as null when blank`);
  }
});

test("PIN, date of birth, GSTIN, mobile and email rules", () => {
  const future = new Date(Date.now() + 3 * 864e5).toISOString().slice(0, 10);
  const e = validateCustomer({ ...good, postalCode: "012345", dateOfBirth: future, gstin: "22AAAAA0000A1Z", mobileNumber: "+91123", email: "x@y" });
  assert.equal(e.postalCode, "Enter a valid 6-digit PIN code.");
  assert.equal(e.dateOfBirth, "Date of birth must be in the past.");
  assert.equal(e.gstin, "Enter a valid 15-character GSTIN.");
  assert.ok(e.mobileNumber && e.email);
  assert.ok(validateCustomer({ ...good, mobileNumber: "+915876543210" }).mobileNumber, "Indian numbers start 6-9");
});

test("request body: trimmed, GSTIN upper-cased, optional fields null, gender and location numbers, no password / type / role", () => {
  const r = toRequest({ ...good, defaultLocationId: "2" });
  assert.equal(r.fullName, "Asha Rao");
  assert.equal(r.gstin, "29ABCDE1234F1Z5");
  assert.equal(r.companyName, null);
  assert.equal(r.gender, 2);
  assert.equal(r.defaultLocationId, 2);
  assert.equal(toRequest({ ...good, gstin: " " }).gstin, null);
  assert.equal(toRequest(good).defaultLocationId, null);
  for (const k of ["password", "userType", "roleIds"]) assert.equal(k in r, false);
});

test("Customers page imports the dialog and shows the button only with CUSTOMER.CREATE", () => {
  const page = read("AdminCustomersPages-IA5T7i_C.js");
  assert.ok(page.includes('import { AddCustomerDialog } from "./AdminAddCustomer-AAC1.js";'));
  assert.ok(page.includes('const canCreate = usePermission("CUSTOMER.CREATE");'));
  assert.ok(/actions: canCreate\s*\?\s*el\(Button/.test(page));
  assert.ok(/canCreate && adding/.test(page));
  const sw = readFileSync(new URL("../sw.js", assets), "utf8");
  assert.ok(sw.includes('{url:"assets/AdminAddCustomer-AAC1.js",revision:"admin-add-customer-2"}'));
});
