/* Local dev stand-in for the pass/desk API — TEST SCAFFOLDING, NOT PRODUCT CODE.
 *
 * WHAT THIS IS FOR
 * The deploy/pass-desk kit gives a day pass a real desk: the buyer picks one, and the
 * purchase writes a TRN_Booking row with BookingSource = 3 (Pass) and CustomerPassId
 * set, so every screen that already understands bookings understands the pass. That is
 * C# and needs the API rebuilt. This machine has the .NET 8 runtime but no SDK, so
 * nobody here can build it, and the Book Pass screen hides its desk picker because
 * GET /api/passes/desk-options answers 404.
 *
 * This file answers that one endpoint, and hooks two more, straight from SQL, so the
 * whole flow can be used and tested on the Dev stack before the API exists.
 *
 *   GET  /api/passes/desk-options   answered here, never reaches the API
 *   POST /api/passes/purchase       forwarded to the API; on success, if the body
 *                                   carried workspaceId, the holding booking is written
 *   POST /api/passes/{id}/cancel    forwarded to the API; on success, the holding
 *                                   booking is cancelled and the desk goes back on sale
 *
 * WHAT IT IS NOT
 * It is not the kit. It re-implements the kit's rules in SQL, and the two can drift.
 * A test that passes here proves the screen, the payload and the data design; it does
 * NOT prove the API that will ship. Re-run the kit's checks after the real build.
 *
 * It also does NOT check the caller's token on desk-options, where the real endpoint
 * demands PASS.CREATE: anyone who can reach this port sees which desks are free. That
 * is a localhost dev server, so it is a gap worth knowing about rather than fixing here
 * - but it is one more reason this file never goes near a shared machine.
 *
 * One difference is deliberate and cannot be fixed here: the real PurchaseAsync writes
 * the pass and its booking in ONE transaction, so a desk lost to another buyer rolls
 * the purchase back and nobody is charged. A shim sitting outside the API can only act
 * after the purchase has committed, so a lost race leaves a paid pass with no desk. It
 * shouts about it in the server window. Rare in a one-tester Dev stack, impossible to
 * paper over, and gone the moment the real endpoint lands.
 *
 * OFF BY DEFAULT. Set REGALIS_PASS_DESK_SHIM=1 to enable.
 * Env: REGALIS_SQL_SERVER (localhost\SQLEXPRESS), REGALIS_SQL_DB (RegalisWorkSpace_Dev)
 */
import { execFile } from "node:child_process";
import { request as upstreamRequest } from "node:http";

const SQL_SERVER = process.env.REGALIS_SQL_SERVER ?? "localhost\\SQLEXPRESS";
const SQL_DB = process.env.REGALIS_SQL_DB ?? "RegalisWorkSpace_Dev";

if (!SQL_DB.endsWith("_Dev")) {
  throw new Error(`pass-desk-shim refuses to run against ${SQL_DB}: local Dev only.`);
}

const CONN = `Server=${SQL_SERVER};Database=${SQL_DB};Integrated Security=True;TrustServerCertificate=True;Connect Timeout=15`;

/* sqlcmd cannot reach this instance (SQL Browser off, no fixed TCP port), so SQL goes
 * through PowerShell + System.Data.SqlClient, which connects over shared memory. The
 * query travels in an environment variable, not on the command line, so quoting in the
 * SQL can never break the shell. */
const PS_SCRIPT = `
$ErrorActionPreference = 'Stop'
$c = New-Object System.Data.SqlClient.SqlConnection $env:RG_CONN
$c.Open()
try {
  $cmd = $c.CreateCommand(); $cmd.CommandText = $env:RG_SQL; $cmd.CommandTimeout = 60
  $t = New-Object System.Data.DataTable
  $null = $t.Load($cmd.ExecuteReader())
  $rows = @()
  foreach ($r in $t.Rows) {
    $o = [ordered]@{}
    foreach ($col in $t.Columns) { $v = $r[$col]; if ($v -is [DBNull]) { $v = $null }; $o[$col.ColumnName] = $v }
    $rows += [pscustomobject]$o
  }
  ConvertTo-Json -InputObject @($rows) -Depth 3 -Compress
} finally { $c.Dispose() }
`;

function sql(text) {
  return new Promise((resolve, reject) => {
    execFile(
      "powershell",
      ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", PS_SCRIPT],
      { env: { ...process.env, RG_CONN: CONN, RG_SQL: text }, maxBuffer: 1 << 24 },
      (err, stdout, stderr) => {
        if (err) return reject(new Error((stderr || err.message).trim().split("\n")[0]));
        const out = (stdout ?? "").trim();
        if (!out) return resolve([]);
        try {
          const parsed = JSON.parse(out);
          resolve(Array.isArray(parsed) ? parsed : [parsed]);
        } catch {
          reject(new Error("SQL returned something that is not JSON: " + out.slice(0, 200)));
        }
      },
    );
  });
}

const int = (v) => {
  const n = Number(v);
  return Number.isInteger(n) ? n : null;
};
/* Dates only ever arrive as yyyy-mm-dd from the page; anything else is refused rather
   than concatenated into a statement. */
const isDate = (v) => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);

const envelope = (data, message = "Operation completed successfully.") =>
  JSON.stringify({ data, success: true, message, errors: [], correlationId: null });

const failure = (message, code) =>
  JSON.stringify({ data: null, success: false, message, errors: [{ code, message, field: null }], correlationId: null });

function sendJson(res, status, body) {
  res.writeHead(status, { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" });
  res.end(body);
}

/* ------------------------------------------------------------------ desk options */

/** Midnight IST on `date`, as UTC, in T-SQL. IST is UTC+5:30 with no daylight saving. */
const IST_MIDNIGHT = (expr) => `DATEADD(minute, -330, CAST(${expr} AS datetime2))`;

async function deskOptions(res, params) {
  const locationId = int(params.get("locationId"));
  const passPlanId = int(params.get("passPlanId"));
  const date = params.get("date");

  if (locationId === null || passPlanId === null || !isDate(date)) {
    return sendJson(res, 400, failure("locationId, passPlanId and a yyyy-mm-dd date are required.", "VALIDATION_ERROR"));
  }

  /* A plan that is not a day pass gets an empty list, and the picker stays hidden -
     a membership or a Virtual Office buys an address or a term, not a seat. The window
     is the pass's whole run, so a 20-Day Pack only offers desks free for all 20 days. */
  const rows = await sql(`
SET NOCOUNT ON;
DECLARE @loc int = ${locationId}, @plan int = ${passPlanId}, @d date = '${date}';
DECLARE @days int = (SELECT TOP 1 CASE WHEN ValidityDays < 1 THEN 1 ELSE ValidityDays END FROM MST_PassPlan WHERE PassPlanId = @plan);
DECLARE @ptype tinyint = (SELECT TOP 1 PassType FROM MST_PassPlan WHERE PassPlanId = @plan);
DECLARE @start datetime2 = ${IST_MIDNIGHT("@d")};
DECLARE @end datetime2 = DATEADD(day, ISNULL(@days, 1), @start);
DECLARE @desk int = (SELECT TOP 1 WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode = 'DESK' AND IsDeleted = 0);
SELECT w.WorkspaceId, w.WorkspaceCode, w.WorkspaceName, w.FloorNumber,
       CAST(CASE WHEN w.PricePerMonth IS NULL OR busy.Reason IS NOT NULL THEN 0 ELSE 1 END AS bit) AS IsAvailable,
       CASE WHEN w.PricePerMonth IS NULL THEN 'WalkIn' ELSE busy.Reason END AS UnavailableReason
FROM MST_Workspace w
OUTER APPLY (
  SELECT TOP 1 q.Reason FROM (
    SELECT 'Booked' AS Reason FROM TRN_Booking b
      WHERE b.WorkspaceId = w.WorkspaceId AND b.IsDeleted = 0 AND b.Status IN (1,2,3)
        AND b.StartUtc < @end AND @start < b.EndUtc
    UNION ALL
    SELECT 'Blocked' FROM TRN_WorkspaceBlock x
      WHERE x.WorkspaceId = w.WorkspaceId AND x.IsDeleted = 0 AND x.IsActive = 1
        AND x.StartUtc < @end AND @start < x.EndUtc
  ) q
) busy
WHERE w.LocationId = @loc AND w.WorkspaceTypeId = @desk AND w.IsDeleted = 0
  AND w.IsActive = 1 AND w.IsBookable = 1 AND w.Status NOT IN (3,4)
  AND @ptype = 1
ORDER BY w.WorkspaceCode;`);

  return sendJson(
    res,
    200,
    envelope(
      rows.map((r) => ({
        workspaceId: r.WorkspaceId,
        workspaceCode: r.WorkspaceCode,
        workspaceName: r.WorkspaceName,
        floorNumber: r.FloorNumber ?? null,
        isAvailable: r.IsAvailable === true || r.IsAvailable === 1,
        unavailableReason: r.UnavailableReason ?? null,
      })),
    ),
  );
}

/* --------------------------------------------------------------- holding booking */

/** Writes the booking that holds the desk. Returns {result, bookingNumber}. */
async function holdDesk(customerPassId, workspaceId) {
  const rows = await sql(`
SET NOCOUNT ON;
DECLARE @pass bigint = ${customerPassId}, @ws int = ${workspaceId};
DECLARE @cust bigint, @loc int, @vf date, @vt date, @paid bit, @pnum nvarchar(50), @ptype tinyint;
SELECT @cust = CustomerId, @loc = LocationId, @vf = CAST(ValidFrom AS date), @vt = CAST(ValidTo AS date),
       @paid = CASE WHEN ISNULL(AmountPaid, 0) >= TotalAmount THEN 1 ELSE 0 END,
       @pnum = PassNumber, @ptype = PassType
FROM TRN_CustomerPass WHERE CustomerPassId = @pass AND IsDeleted = 0;

DECLARE @wloc int = (SELECT LocationId FROM MST_Workspace WHERE WorkspaceId = @ws AND IsDeleted = 0);
/* A hot desk has no monthly price because it is not anybody's desk: walk-in seating
   is first come, first served, so a pass cannot hold one. Same rule as the monthly view. */
DECLARE @monthly decimal(18,2) = (SELECT PricePerMonth FROM MST_Workspace WHERE WorkspaceId = @ws AND IsDeleted = 0);
IF @cust IS NULL OR @wloc IS NULL OR @ptype <> 1 OR @wloc <> @loc OR @monthly IS NULL
BEGIN
  SELECT 'REJECTED' AS Result, CAST(NULL AS nvarchar(50)) AS BookingNumber;
END
ELSE
BEGIN
  DECLARE @start datetime2 = ${IST_MIDNIGHT("@vf")};
  DECLARE @end datetime2 = DATEADD(day, 1, ${IST_MIDNIGHT("@vt")});
  DECLARE @wtype int = (SELECT WorkspaceTypeId FROM MST_Workspace WHERE WorkspaceId = @ws);

  BEGIN TRAN;
  /* The booking engine's own conflict rule, under its own range locks. */
  DECLARE @conf int =
    (SELECT COUNT(*) FROM TRN_Booking WITH (UPDLOCK, HOLDLOCK)
       WHERE WorkspaceId = @ws AND IsDeleted = 0 AND Status IN (1,2,3)
         AND StartUtc < @end AND @start < EndUtc)
  + (SELECT COUNT(*) FROM TRN_WorkspaceBlock WITH (UPDLOCK, HOLDLOCK)
       WHERE WorkspaceId = @ws AND IsDeleted = 0 AND IsActive = 1
         AND StartUtc < @end AND @start < EndUtc);

  IF @conf > 0
  BEGIN
    ROLLBACK;
    SELECT 'CONFLICT' AS Result, CAST(NULL AS nvarchar(50)) AS BookingNumber;
  END
  ELSE
  BEGIN
    /* Allocate from MST_NumberSequence, exactly as the API's generator does. Taking
       MAX(BookingNumber)+1 here instead - as this shim used to - leaves the counter BEHIND
       the data, and the next real booking then dies on UX_Booking_Number. That is what
       REG-000033 did to Dev on 17 Dec, blocking every booking until 25 Dec.
       The counter is nudged up to the data first, so a database already drifted heals. */
    DECLARE @maxData int = ISNULL((SELECT MAX(TRY_CAST(RIGHT(BookingNumber, 6) AS int)) FROM TRN_Booking WHERE BookingNumber LIKE 'REG-%'), 0);
    UPDATE dbo.MST_NumberSequence
    SET    CurrentValue = CASE WHEN CurrentValue < @maxData THEN @maxData ELSE CurrentValue END + 1
    WHERE  SequenceKey = N'Booking';
    DECLARE @seq int = (SELECT CurrentValue FROM dbo.MST_NumberSequence WHERE SequenceKey = N'Booking');
    DECLARE @bn nvarchar(50) = 'REG-' + RIGHT('000000' + CAST(@seq AS varchar(10)), 6);
    INSERT INTO TRN_Booking
      (BookingNumber, CustomerId, LocationId, WorkspaceId, WorkspaceTypeId, BookingDate, StartUtc, EndUtc,
       DurationMinutes, BaseAmount, DiscountAmount, TaxAmount, TotalAmount, AmountPaid,
       Status, PaymentStatus, BookingSource, CustomerPassId, IsPayLater,
       CreatedByUserId, CreatedDate, IsActive, IsDeleted, Notes)
    VALUES
      (@bn, @cust, @loc, @ws, @wtype, @vf, @start, @end,
       DATEDIFF(minute, @start, @end), 0, 0, 0, 0, 0,
       2, CASE WHEN @paid = 1 THEN 2 ELSE 1 END, 3, @pass, CASE WHEN @paid = 1 THEN 0 ELSE 1 END,
       @cust, SYSUTCDATETIME(), 1, 0, N'Desk held by pass ' + @pnum + N' (local dev shim).');
    COMMIT;
    SELECT 'OK' AS Result, @bn AS BookingNumber;
  END
END`);

  const row = rows[0] ?? {};
  return { result: row.Result ?? "UNKNOWN", bookingNumber: row.BookingNumber ?? null };
}

async function releaseDesk(customerPassId, reason) {
  const rows = await sql(`
SET NOCOUNT ON;
UPDATE TRN_Booking
   SET Status = 5, CancelledUtc = SYSUTCDATETIME(), CancellationReason = N'${reason.replace(/'/g, "''")}',
       ModifiedDate = SYSUTCDATETIME()
 WHERE CustomerPassId = ${customerPassId} AND IsDeleted = 0 AND Status IN (1,2,3);
SELECT @@ROWCOUNT AS Released;`);
  return rows[0]?.Released ?? 0;
}

/* ---------------------------------------------------------------- forward + hook */

/** Sends the request to the real API and buffers the whole answer. */
function forward(req, res, pathWithQuery, body, apiHost, apiPort) {
  return new Promise((resolve, reject) => {
    const headers = { ...req.headers, host: `${apiHost}:${apiPort}` };
    delete headers["accept-encoding"];
    delete headers["content-length"];
    if (body !== undefined) headers["content-length"] = Buffer.byteLength(body);

    const up = upstreamRequest({ host: apiHost, port: apiPort, method: req.method, path: pathWithQuery, headers }, (apiRes) => {
      const chunks = [];
      apiRes.on("data", (c) => chunks.push(c));
      apiRes.on("end", () => resolve({ status: apiRes.statusCode ?? 502, headers: apiRes.headers, body: Buffer.concat(chunks) }));
    });
    up.on("error", reject);
    if (body !== undefined) up.write(body);
    up.end();
  });
}

const readBody = (req) =>
  new Promise((resolve) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
  });

const PURCHASE = /^\/api\/passes\/purchase$/i;
const CANCEL = /^\/api\/passes\/(\d+)\/cancel$/i;
const DESK_OPTIONS = /^\/api\/passes\/desk-options$/i;

export const SHIM_ON = process.env.REGALIS_PASS_DESK_SHIM === "1";

export function claims(method, pathname) {
  if (!SHIM_ON) return false;
  if (method === "GET" && DESK_OPTIONS.test(pathname)) return true;
  if (method === "POST" && (PURCHASE.test(pathname) || CANCEL.test(pathname))) return true;
  return false;
}

export async function handle(req, res, pathname, search, { apiHost, apiPort, log }) {
  if (DESK_OPTIONS.test(pathname)) {
    await deskOptions(res, new URL(req.url ?? "/", "http://localhost").searchParams);
    return log(req, 200, "shim: desk-options");
  }

  const body = await readBody(req);
  const answer = await forward(req, res, pathname + (search ?? ""), body, apiHost, apiPort);

  /* The API has spoken; the shim only adds what the kit's C# would have added. */
  let note = "-> api";
  if (answer.status === 200) {
    try {
      if (PURCHASE.test(pathname)) {
        const sent = JSON.parse(body || "{}");
        const workspaceId = int(sent.workspaceId);
        if (workspaceId !== null) {
          const passId = int(JSON.parse(answer.body.toString("utf8"))?.data?.pass?.customerPassId);
          if (passId === null) {
            note = "shim: purchase ok but no pass id in the answer - NO DESK HELD";
            console.error("  !! pass-desk-shim: could not find data.pass.customerPassId; the desk was NOT held.");
          } else {
            const held = await holdDesk(passId, workspaceId);
            note = `shim: pass ${passId} -> ${held.result}${held.bookingNumber ? " " + held.bookingNumber : ""}`;
            if (held.result !== "OK") {
              console.error(
                `  !! pass-desk-shim: pass ${passId} was PAID FOR but holds no desk (${held.result}). ` +
                  "The real API does both in one transaction and would have rolled the purchase back. " +
                  "Cancel the pass, or hold a desk by hand.",
              );
            }
          }
        }
      } else {
        const match = CANCEL.exec(pathname);
        if (match) {
          const released = await releaseDesk(Number(match[1]), "Pass cancelled (local dev shim).");
          note = `shim: pass ${match[1]} cancelled, ${released} holding booking(s) released`;
        }
      }
    } catch (err) {
      note = "shim FAILED: " + err.message;
      console.error("  !! pass-desk-shim: " + err.message);
    }
  }

  /* The answer was buffered, so it is no longer chunked. Leaving the API's
     transfer-encoding beside a content-length makes a reply the browser rejects
     outright - the call fails even though the API said 200. */
  const headers = { ...answer.headers };
  delete headers["transfer-encoding"];
  delete headers["content-encoding"];
  delete headers["content-length"];
  res.writeHead(answer.status, { ...headers, "content-length": answer.body.length });
  res.end(answer.body);
  log(req, answer.status, note);
}
