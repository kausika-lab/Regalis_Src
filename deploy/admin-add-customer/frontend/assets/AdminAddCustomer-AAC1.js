/**
 * Admin -> Customers -> "Add New Customer" (admin-add-customer kit, 30 Nov 2026).
 *
 * The fields a customer gives on the Register page, with the same rules, minus the password:
 * POST /api/customers (CUSTOMER.CREATE) always makes a customer account with a random password
 * nobody is told, and sends no email. The customer signs in with "Forgot password" or Google.
 *
 * Required: full name, email, mobile (country code + number), address line 1 and 2, PIN code,
 * city, state, country, date of birth, gender. Optional: company, GSTIN, home location.
 * The server's field errors (duplicate email / mobile, validation) are shown under the fields.
 *
 * Hand-maintained chunk, imported by AdminCustomersPages-IA5T7i_C.js; bump its revision in sw.js
 * when it changes.
 */
import {
  r as React,
  j as X,
  a as useToast,
  A as ApiError,
  p as Button,
  I as Input,
  F as Select,
  z as locationsApi,
  E as http,
  D as unwrap
} from "./index-DI5X4c9f.js";
import { M as Modal } from "./Modal-BtdVDo1B.js";
import { PhoneField, phoneError, emailError } from "./PhoneField-PH1.js";

function el(type, props, ...kids) {
  const p = props ? { ...props } : {};
  let key;
  if (p.key !== void 0) {
    key = p.key;
    delete p.key;
  }
  if (kids.length === 1) p.children = kids[0];
  else if (kids.length > 1) p.children = kids;
  return kids.length > 1 ? X.jsxs(type, p, key) : X.jsx(type, p, key);
}

export const customerCreateApi = {
  create: (body) => unwrap(http.post("/customers", body))
};

/** As on the Register page: Male, Female, Prefer not to say. */
export const GENDERS = [
  { value: "1", label: "Male" },
  { value: "2", label: "Female" },
  { value: "4", label: "Prefer not to say" }
];

const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$/;
const PIN_RE = /^[1-9][0-9]{5}$/;

const EMPTY = {
  fullName: "",
  email: "",
  mobileNumber: "",
  companyName: "",
  dateOfBirth: "",
  gender: "",
  addressLine1: "",
  addressLine2: "",
  postalCode: "",
  city: "",
  state: "",
  country: "",
  gstin: "",
  defaultLocationId: ""
};

const todayLocal = () => {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

/** The Register page's rules (RegisterPage schema), field by field. */
export function validateCustomer(v) {
  const e = {};
  const req = (k, msg) => {
    if (!String(v[k] ?? "").trim()) e[k] = msg;
  };
  const max = (k, n) => {
    if (!e[k] && String(v[k] ?? "").trim().length > n) e[k] = `Keep this under ${n} characters.`;
  };
  req("fullName", "Name is required.");
  max("fullName", 150);
  const em = emailError(v.email);
  if (em) e.email = em;
  const ph = phoneError(v.mobileNumber);
  if (ph) e.mobileNumber = ph;
  max("companyName", 200);
  req("addressLine1", "Address line 1 is required.");
  max("addressLine1", 200);
  req("addressLine2", "Address line 2 is required.");
  max("addressLine2", 200);
  req("city", "City is required.");
  max("city", 100);
  req("state", "State is required.");
  max("state", 100);
  req("country", "Country is required.");
  max("country", 100);
  if (!String(v.postalCode ?? "").trim()) e.postalCode = "Postal code is required.";
  else if (!PIN_RE.test(v.postalCode.trim())) e.postalCode = "Enter a valid 6-digit PIN code.";
  if (!v.dateOfBirth) e.dateOfBirth = "Date of birth is required.";
  else if (!(new Date(v.dateOfBirth) < new Date())) e.dateOfBirth = "Date of birth must be in the past.";
  if (!v.gender) e.gender = "Select a gender.";
  const g = String(v.gstin ?? "").trim().toUpperCase();
  if (g && !GSTIN_RE.test(g)) e.gstin = "Enter a valid 15-character GSTIN.";
  return e;
}

/** Form values -> POST /api/customers body (optional fields as null). */
export function toRequest(v) {
  const t = (s) => String(s ?? "").trim();
  return {
    fullName: t(v.fullName),
    email: t(v.email),
    mobileNumber: t(v.mobileNumber),
    companyName: t(v.companyName) || null,
    addressLine1: t(v.addressLine1),
    addressLine2: t(v.addressLine2),
    city: t(v.city),
    state: t(v.state),
    country: t(v.country),
    postalCode: t(v.postalCode),
    dateOfBirth: v.dateOfBirth || null,
    gender: v.gender ? Number(v.gender) : null,
    gstin: t(v.gstin).toUpperCase() || null,
    defaultLocationId: v.defaultLocationId ? Number(v.defaultLocationId) : null
  };
}

/** ApiError -> { field: message } from the envelope's errors[]; "" for errors without a field. */
export function serverFieldErrors(error) {
  const out = {};
  const list = error instanceof ApiError ? error.errors : [];
  for (const item of list) {
    const k = item && item.field ? item.field : "";
    if (!out[k]) out[k] = item.message;
  }
  return out;
}

const sectionStyle = {
  gridColumn: "1 / -1",
  fontSize: "var(--font-size-xs)",
  fontWeight: 700,
  letterSpacing: "0.04em",
  textTransform: "uppercase",
  color: "var(--text-muted)",
  marginTop: "var(--space-2)"
};

export function AddCustomerDialog({ onClose, onCreated }) {
  const toast = useToast();
  const [values, setValues] = React.useState(EMPTY);
  const [errors, setErrors] = React.useState({});
  const [problem, setProblem] = React.useState(null);
  const [busy, setBusy] = React.useState(false);
  const [locations, setLocations] = React.useState([]);
  const tried = React.useRef(false);

  React.useEffect(() => {
    let live = true;
    locationsApi
      .list({ page: 1, pageSize: 100 })
      .then((r) => live && setLocations((r?.items ?? []).filter((l) => l.isActive !== false)))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);

  // After the first submit, a field's message follows what is typed in it.
  const set = (k, v) => {
    const next = { ...values, [k]: v };
    setValues(next);
    if (tried.current) {
      const again = validateCustomer(next);
      setErrors((old) => {
        const merged = { ...old };
        if (again[k]) merged[k] = again[k];
        else delete merged[k];
        return merged;
      });
    }
  };
  const bind = (k) => ({ value: values[k], onChange: (ev) => set(k, ev.target.value), error: errors[k] });

  const focusFirstError = () =>
    setTimeout(() => {
      const bad = document.querySelector('[data-testid="add-customer-form"] [aria-invalid="true"]');
      if (bad) {
        bad.scrollIntoView({ block: "center" });
        bad.focus();
      }
    }, 0);

  const submit = async (ev) => {
    ev && ev.preventDefault && ev.preventDefault();
    tried.current = true;
    setProblem(null);
    const local = validateCustomer(values);
    setErrors(local);
    if (Object.keys(local).length > 0) {
      focusFirstError();
      return;
    }
    setBusy(true);
    try {
      const created = await customerCreateApi.create(toRequest(values));
      toast.success(`Customer ${created.fullName} added. No email was sent: they sign in with Forgot password or Google.`);
      onCreated(created);
    } catch (error) {
      const byField = serverFieldErrors(error);
      const { [""]: general, ...fields } = byField;
      if (Object.keys(fields).length > 0) {
        setErrors(fields);
        focusFirstError();
      }
      if (general || Object.keys(fields).length === 0) {
        setProblem(general || (error instanceof ApiError ? error.message : "Could not add the customer."));
      }
    } finally {
      setBusy(false);
    }
  };

  return el(
    Modal,
    {
      open: true,
      title: "Add New Customer",
      onClose: busy ? () => {} : onClose,
      footer: el(
        X.Fragment,
        null,
        el(Button, { variant: "ghost", onClick: onClose, disabled: busy }, "Cancel"),
        el(Button, { onClick: submit, loading: busy, "data-testid": "add-customer-submit" }, "Add customer")
      )
    },
    el(
      "form",
      { className: "form-stack", noValidate: true, onSubmit: submit, "data-testid": "add-customer-form" },
      el(
        "p",
        { style: { color: "var(--text-muted)", fontSize: "var(--font-size-sm)", margin: 0 } },
        "Creates a customer account with the details the customer gives when they register. No email is sent and no password is set: the customer signs in with “Forgot password” or Google, using this email address."
      ),
      el(
        "div",
        { className: "form-grid" },
        el("div", { style: sectionStyle }, "Customer"),
        el(Input, { label: "Full name", required: true, autoComplete: "off", maxLength: 150, name: "fullName", ...bind("fullName") }),
        el(Input, { label: "Email", type: "email", required: true, autoComplete: "off", name: "email", ...bind("email") }),
        el(PhoneField, {
          label: "Mobile",
          value: values.mobileNumber,
          error: errors.mobileNumber,
          onChange: (v) => set("mobileNumber", v)
        }),
        el(Input, { label: "Company (optional)", maxLength: 200, name: "companyName", ...bind("companyName") }),
        el(Input, { label: "Date of birth", type: "date", required: true, max: todayLocal(), name: "dateOfBirth", ...bind("dateOfBirth") }),
        el(Select, { label: "Gender", required: true, placeholder: "Select gender", options: GENDERS, name: "gender", ...bind("gender") }),
        el("div", { style: sectionStyle }, "Address"),
        el(Input, { label: "Address line 1", required: true, maxLength: 200, placeholder: "Flat / building / street", name: "addressLine1", ...bind("addressLine1") }),
        el(Input, { label: "Address line 2", required: true, maxLength: 200, placeholder: "Area / landmark", name: "addressLine2", ...bind("addressLine2") }),
        el(Input, {
          label: "Postal code",
          required: true,
          inputMode: "numeric",
          maxLength: 6,
          placeholder: "6-digit PIN code",
          name: "postalCode",
          ...bind("postalCode"),
          onChange: (ev) => set("postalCode", ev.target.value.replace(/\D/g, "").slice(0, 6))
        }),
        el(Input, { label: "City", required: true, maxLength: 100, name: "city", ...bind("city") }),
        el(Input, { label: "State", required: true, maxLength: 100, name: "state", ...bind("state") }),
        el(Input, { label: "Country", required: true, maxLength: 100, name: "country", ...bind("country") }),
        el("div", { style: sectionStyle }, "Billing and location"),
        el(Input, {
          label: "GST number (optional)",
          maxLength: 15,
          placeholder: "15-character GSTIN",
          name: "gstin",
          ...bind("gstin"),
          onChange: (ev) => set("gstin", ev.target.value.toUpperCase())
        }),
        el(Select, {
          label: "Home location (optional)",
          placeholder: "No home location",
          options: locations.map((l) => ({ value: String(l.locationId), label: l.locationName })),
          name: "defaultLocationId",
          ...bind("defaultLocationId")
        })
      ),
      problem ? el("p", { role: "alert", className: "field__error", style: { margin: 0 } }, problem) : null,
      // Enter in a field submits.
      el("button", { type: "submit", hidden: true, tabIndex: -1, "aria-hidden": true })
    )
  );
}
