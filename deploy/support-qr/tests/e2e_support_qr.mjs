/* support-qr kit - the endpoints /help stands on, end to end against the local stack.
 *
 *   node deploy/support-qr/tests/e2e_support_qr.mjs
 *   RG_WEB=http://127.0.0.1:8080  the website (default), which proxies /api to the API
 *   RG_SQL_HELPER=local-dev/q.ps1 PowerShell + System.Data.SqlClient; sqlcmd cannot reach SQLEXPRESS
 *
 * The page adds no endpoint of its own, so this is a test of the claim the kit rests on:
 * everything /help needs is already there, anonymous where it must be and refused where it
 * must be. It makes its own customer and deletes every row it wrote.
 */
import { execFileSync } from "node:child_process";
import crypto from "node:crypto";

const Q = process.env.RG_SQL_HELPER ?? "local-dev/q.ps1";
const WEB = (process.env.RG_WEB ?? "http://127.0.0.1:8080") + "/api";

const sql = (s) => execFileSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", Q, "-Sql", s], { encoding: "utf8", maxBuffer: 1 << 24 }).trim();
const hash = (pwd) => {
  const salt = crypto.randomBytes(16);
  return `v1.210000.${salt.toString("base64")}.${crypto.pbkdf2Sync(pwd, salt, 210000, 32, "sha256").toString("base64")}`;
};
const api = async (method, path, { token, body } = {}) => {
  const r = await fetch(WEB + path, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await r.text();
  try {
    return { status: r.status, json: text ? JSON.parse(text) : null };
  } catch {
    return { status: r.status, json: { _raw: text.slice(0, 200) } };
  }
};

let pass = 0,
  fail = 0;
const check = (name, ok, detail = "") => {
  ok ? pass++ : fail++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail && !ok ? "  :: " + detail : ""}`);
};

const mkUser = (type, role, tag) => {
  const run = crypto.randomBytes(4).toString("hex");
  const email = `qa-${tag}-${run}@example.test`;
  const password = crypto.randomBytes(12).toString("base64url").replace(/[-_]/g, "a") + "Qa7#";
  const mobile = "9" + String(Math.floor(Math.random() * 1e9)).padStart(9, "0");
  const uid = sql(
    "SET NOCOUNT ON; INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified," +
      " IsMobileVerified, Status, FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, PayLaterAllowed," +
      ` DefaultLocationId) OUTPUT inserted.UserId VALUES (${type}, N'QA ${tag} ${run}', N'${email}', N'${mobile}',` +
      ` N'${hash(password)}', 1, 1, 1, 0, 0, SYSUTCDATETIME(), 1, 0, 0, 2)`
  )
    .split(/\s+/)
    .filter(Boolean)
    .pop();
  sql(`INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) SELECT ${uid}, RoleId, SYSUTCDATETIME() FROM MST_Role WHERE RoleCode = '${role}'`);
  return { uid: Number(uid), email, password, mobile, run };
};
const drop = (uid) => sql(`DELETE FROM MAP_UserRole WHERE UserId = ${uid}; UPDATE MST_User SET IsDeleted = 1, IsActive = 0 WHERE UserId = ${uid}`);

const cust = mkUser(1, "CUSTOMER", "sq");
const staff = mkUser(2, "ADMIN", "sqadm");
let ticketId = null;

try {
  /* 1 - the contact block the page shows before anyone signs in */
  let r = await api("GET", "/settings/public");
  const settings = r.json?.data ?? {};
  check("contact details answer without a token", r.status === 200, JSON.stringify(r.json).slice(0, 160));
  check("they carry a support number or email", !!(settings.supportContactNumber || settings.supportEmail || settings.companyEmail), JSON.stringify(settings));

  /* 2 - and nothing else does. The page cannot raise a ticket for a stranger. */
  r = await api("POST", "/tickets", { body: { ticketCategoryId: 1, ticketIssueTypeId: 1, subject: "anonymous", description: "anonymous", priority: 2 } });
  check("an anonymous ticket is refused", r.status === 401, "got " + r.status);
  r = await api("GET", "/ticket-categories");
  check("so is the category list", r.status === 401, "got " + r.status);

  /* 3 - sign in, exactly as the card does */
  r = await api("POST", "/auth/login", { body: { email: cust.email, password: cust.password, portal: "customer" } });
  const token = r.json?.data?.accessToken;
  check("the member signs in", r.status === 200 && !!token, JSON.stringify(r.json).slice(0, 160));
  check("the session carries the name the ticket will be filed under", r.json?.data?.user?.userType === 1 && !!r.json?.data?.user?.email, JSON.stringify(r.json?.data?.user ?? {}));

  /* A staff account cannot sign in at the customer portal, so /help never files a ticket
     under a staff id. The page sends them to the admin queue instead. */
  const wrong = await api("POST", "/auth/login", { body: { email: staff.email, password: staff.password, portal: "customer" } });
  check("a staff account is refused at the customer portal", wrong.status === 401, "got " + wrong.status);

  /* 4 - raise one, the way the form does */
  const cats = (await api("GET", "/ticket-categories", { token })).json?.data ?? [];
  check("categories load for a signed-in member", cats.length > 0, JSON.stringify(cats).slice(0, 120));
  const cat = cats[0];
  const issue = cat.issueTypes.find((t) => /\b(other|general|misc)/i.test(t.issueTypeName ?? "")) ?? cat.issueTypes[0] ?? null;
  check("the category offers an issue type to file under", !!issue, JSON.stringify(cat).slice(0, 160));

  const made = await api("POST", "/tickets", {
    token,
    body: { ticketCategoryId: cat.ticketCategoryId, ticketIssueTypeId: issue?.ticketIssueTypeId ?? 0, subject: "The AC in Cabin 2 is dripping", description: "Raised from the QR on My Workspace.", priority: 2 },
  });
  ticketId = made.json?.data?.ticketId ?? null;
  check("the ticket is raised", made.status === 201 && !!ticketId, JSON.stringify(made.json).slice(0, 200));
  check("it comes back with a number to show", /^TKT-\d+$/.test(made.json?.data?.ticketNumber ?? ""), made.json?.data?.ticketNumber);

  /* 5 - raised by whom: the row carries the signed-in member, not anything the page was given */
  const row = sql(`SET NOCOUNT ON; SELECT TicketId, TicketNumber, CustomerId, Status FROM TRN_Ticket WHERE TicketId = ${ticketId}`);
  console.log("\nticket row:\n" + row + "\n");
  check("the row is filed under the member who signed in", new RegExp(`\\s${cust.uid}\\s`).test(row), row.slice(0, 200));

  /* 6 - and the portal screen sees the same ticket: one list, two doors */
  const mine = (await api("GET", "/tickets/my?page=1&pageSize=10", { token })).json?.data?.items ?? [];
  check("it is in the member's own list", mine.some((t) => t.ticketId === ticketId), JSON.stringify(mine).slice(0, 200));

  /* 7 - the conversation */
  const replied = await api("POST", `/tickets/${ticketId}/messages`, { token, body: { message: "It is worse this morning.", isInternalNote: false } });
  check("the member can reply", replied.status === 200, JSON.stringify(replied.json).slice(0, 160));
  const detail = (await api("GET", `/tickets/${ticketId}`, { token })).json?.data ?? {};
  check("the reply is on the thread", (detail.messages ?? []).some((m) => m.message === "It is worse this morning." && m.senderType === 1), JSON.stringify(detail.messages ?? []).slice(0, 200));

  /* 8 - a photo from the phone */
  const png = Buffer.from("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a49444154789c6360000002000100ffff03000006000557bfabd40000000049454e44ae426082", "hex");
  const form = new FormData();
  form.append("file", new Blob([png], { type: "image/png" }), "cabin2.png");
  const upload = await fetch(`${WEB}/tickets/${ticketId}/attachments`, { method: "POST", headers: { Authorization: "Bearer " + token }, body: form });
  const uploaded = await upload.json().catch(() => ({}));
  check("a photo can be attached", upload.status === 200 && (uploaded?.data?.attachments ?? []).some((a) => a.fileName === "cabin2.png"), upload.status + " " + JSON.stringify(uploaded?.data?.attachments ?? []).slice(0, 160));

  /* 9 - another member cannot read it */
  const other = mkUser(1, "CUSTOMER", "sqb");
  try {
    const otherToken = (await api("POST", "/auth/login", { body: { email: other.email, password: other.password, portal: "customer" } })).json?.data?.accessToken;
    const peek = await api("GET", `/tickets/${ticketId}`, { token: otherToken });
    check("another member cannot open it", peek.status === 403 || peek.status === 404, "got " + peek.status);
    const theirList = (await api("GET", "/tickets/my?page=1&pageSize=10", { token: otherToken })).json?.data?.items ?? [];
    check("and does not see it in their list", theirList.every((t) => t.ticketId !== ticketId), JSON.stringify(theirList).slice(0, 160));
  } finally {
    drop(other.uid);
  }
} finally {
  if (ticketId) {
    sql(
      `DELETE FROM TRN_TicketAttachment WHERE TicketId = ${ticketId};` +
        ` DELETE FROM TRN_TicketMessage WHERE TicketId = ${ticketId};` +
        ` DELETE FROM TRN_Ticket WHERE TicketId = ${ticketId};`
    );
  }
  drop(cust.uid);
  drop(staff.uid);
  console.log(`\n${pass} passed, ${fail} failed`);
  console.log(
    "left behind: " +
      sql(
        `SET NOCOUNT ON; SELECT (SELECT COUNT(*) FROM TRN_Ticket WHERE CustomerId = ${cust.uid}) AS Tickets,` +
          ` (SELECT COUNT(*) FROM MST_User WHERE UserId IN (${cust.uid}, ${staff.uid}) AND IsDeleted = 0) AS LiveUsers`
      ).replace(/\s+/g, " ")
  );
  process.exit(fail ? 1 : 0);
}
