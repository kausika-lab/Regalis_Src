// block-date-range kit (16 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// Idempotent string edits; each must match exactly once or the file is not written.
// The chunk has CRLF line ends: edits are made on an LF copy and written back as CRLF.
//
//   AdminCalendarPage-Cw-YZzwr.js  Admin > Calendar > Block workspace gets From date and To date
//                                  fields. The block is ONE continuous window from From date + From
//                                  time to To date + To time (user choice, 16 Dec 2026). The API
//                                  already takes any startUtc/endUtc, so no backend change.
//                                  The day timeline now measures every item from the viewed day's
//                                  07:00, so a block that started on an earlier day fills the day
//                                  instead of being drawn from its first day's start time.
//   sw.js                          precache revision for the changed chunk
import fs from "fs";
import path from "path";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "block-date-range-1";

function patch(rel, edits) {
  const p = path.join(front, rel);
  if (!fs.existsSync(p)) throw new Error(`${rel} not found in ${front}`);
  const raw = fs.readFileSync(p, "utf8");
  const crlf = raw.includes("\r\n");
  let t = crlf ? raw.replace(/\r\n/g, "\n") : raw;
  for (const [name, from, to] of edits) {
    if (typeof from === "string" && t.split(to).length - 1 === 1) {
      console.log(`OK  - ${rel}: ${name} (already done)`);
      continue;
    }
    const n = typeof from === "string" ? t.split(from).length - 1 : (t.match(from) || []).length;
    if (n !== 1) throw new Error(`${rel}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = typeof from === "string" ? t.split(from).join(to) : t.replace(from, to);
    console.log(`OK  - ${rel}: ${name}`);
  }
  fs.writeFileSync(p, crlf ? t.replace(/\n/g, "\r\n") : t, "utf8");
}

patch("assets/AdminCalendarPage-Cw-YZzwr.js", [
  [
    "timeline measures from the viewed day",
    `/** Where a booking or block sits on the 07:00–22:00 IST track. */
function itemStyle(item) {
  const start = istClock(item.startUtc);
  const end = istClock(item.endUtc);
  const dayStart = Date.UTC(
    start.getUTCFullYear(),
    start.getUTCMonth(),
    start.getUTCDate(),
    DAY_START_HOUR
  );`,
    `/** Where a booking or block sits on the 07:00–22:00 IST track of the viewed day. */
function itemStyle(item, viewDate) {
  const start = istClock(item.startUtc);
  const end = istClock(item.endUtc);
  /* block-date-range kit: measure from the viewed day, so a block that began on an earlier day fills it */
  const dayStart = viewDate
    ? Date.parse(\`\${viewDate}T\${String(DAY_START_HOUR).padStart(2, "0")}:00:00Z\`)
    : Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), start.getUTCDate(), DAY_START_HOUR);`,
  ],
  ["timeline passes the viewed day", `style: itemStyle(item),`, `style: itemStyle(item, date),`],
  [
    "dialog state: from and to dates",
    `  const [workspaceId, setWorkspaceId] = React.useState("");
  const [from, setFrom] = React.useState("09:00");`,
    `  const [workspaceId, setWorkspaceId] = React.useState("");
  /* block-date-range kit: one continuous block from fromDate+from to toDate+to */
  const [fromDate, setFromDate] = React.useState(date);
  const [toDate, setToDate] = React.useState(date);
  const [from, setFrom] = React.useState("09:00");`,
  ],
  [
    "dialog: range check",
    `  const [saving, setSaving] = React.useState(false);

  const save = async () => {
    setSaving(true);`,
    `  const [saving, setSaving] = React.useState(false);
  const rangeError =
    !fromDate || !toDate || !from || !to
      ? "Enter the From and To dates and times."
      : \`\${toDate}T\${to}\` <= \`\${fromDate}T\${from}\`
        ? "To date and time must be after From date and time."
        : null;

  const save = async () => {
    if (rangeError) return;
    setSaving(true);`,
  ],
  [
    "dialog: send the range",
    `        startUtc: istToUtcIso(date, from),
        endUtc: istToUtcIso(date, to),`,
    `        startUtc: istToUtcIso(fromDate, from),
        endUtc: istToUtcIso(toDate, to),`,
  ],
  [
    "dialog: title",
    "      title: `Block workspace · ${date}`,",
    "      title: fromDate === toDate ? `Block workspace · ${fromDate}` : `Block workspace · ${fromDate} to ${toDate}`,",
  ],
  [
    "dialog: Block disabled on a bad range",
    `el(Button, { onClick: save, loading: saving, disabled: !workspaceId }, "Block")`,
    `el(Button, { onClick: save, loading: saving, disabled: !workspaceId || !!rangeError }, "Block")`,
  ],
  [
    "dialog: date fields",
    `        el(Input, {
          label: "From (IST)",
          type: "time",
          value: from,
          onChange: (event) => setFrom(event.target.value)
        }),
        el(Input, {
          label: "To (IST)",
          type: "time",
          value: to,
          onChange: (event) => setTo(event.target.value)
        }),`,
    `        el(Input, {
          label: "From Date",
          type: "date",
          required: true,
          value: fromDate,
          onChange: (event) => {
            const value = event.target.value;
            setFromDate(value);
            if (value && toDate && toDate < value) setToDate(value);
          }
        }),
        el(Input, {
          label: "From (IST)",
          type: "time",
          value: from,
          onChange: (event) => setFrom(event.target.value)
        }),
        el(Input, {
          label: "To Date",
          type: "date",
          required: true,
          min: fromDate || void 0,
          value: toDate,
          onChange: (event) => setToDate(event.target.value)
        }),
        el(Input, {
          label: "To (IST)",
          type: "time",
          value: to,
          onChange: (event) => setTo(event.target.value)
        }),`,
  ],
  [
    "dialog: range error + hint",
    `        "A window with confirmed bookings cannot be blocked — cancel or reschedule them first."
      )`,
    `        "The workspace is blocked without a break from the From date and time to the To date and time. A window with confirmed bookings cannot be blocked — cancel or reschedule them first."
      ),
      rangeError && workspaceId
        ? el(
            "p",
            { role: "alert", style: { fontSize: "var(--font-size-xs)", color: "var(--danger, #b42318)" } },
            rangeError
          )
        : null`,
  ],
]);

patch("sw.js", [
  [
    "precache revision",
    /\{url:"assets\/AdminCalendarPage-Cw-YZzwr\.js",revision:"[^"]*"\}/,
    `{url:"assets/AdminCalendarPage-Cw-YZzwr.js",revision:"${REV}"}`,
  ],
]);
