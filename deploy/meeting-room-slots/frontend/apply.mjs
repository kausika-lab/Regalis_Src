// meeting-room-slots kit (30 Nov 2026): frontend part.
//   node apply.mjs <frontend dir>
// Needs the earlier kits' BookWorkspacePage-MB2.js (customer-ux, past-dates, admin-booking, quotation-payment):
// their text is the anchors. String edits that must each match exactly once; an edit already present is
// skipped (idempotent). Anchors are matched with LF or CRLF line ends, whichever the chunk uses. Any anchor
// not found stops the script before that file is written.
//
//   BookWorkspacePage-MB2.js   Meeting Room only (workspace type code MEETING_ROOM), in the customer portal
//                              and in Admin > Bookings > New booking (same page, props.admin):
//                              - one "Date" field, no "To date" (one date per booking, no whole-day ranges);
//                              - Duration 1 to 8 hours (30 min and 1.5 hours left out; the shared list in
//                                bookings-CeZsOhV5.js is not changed);
//                              - start times from GET /availability/slots with durationMinutes, i.e. the
//                                server's meeting-room grid (opening time, then every hour + gap) with the gap
//                                kept free; the slots reload when the duration changes, and a chosen start
//                                that is no longer free is cleared.
//                              Desk, Cabin, Virtual Office, Customisation: unchanged.
//   sw.js                      precache revisions for the changed chunk and index.html
import fs from "fs";
import path from "path";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "meeting-room-slots-1";
const A = (f) => path.join(front, "assets", f);

function patch(file, edits) {
  const p = A(file);
  if (!fs.existsSync(p)) throw new Error(`${file} not found in ${front}/assets`);
  let t = fs.readFileSync(p, "utf8");
  const eol = (s) => (t.includes("\r\n") ? s.replace(/\r?\n/g, "\r\n") : s);
  for (const [name, rawFrom, rawTo] of edits) {
    const from = eol(rawFrom);
    const to = eol(rawTo);
    if (t.split(to).length - 1 === 1) {
      console.log(`OK  - ${file}: ${name} (already done)`);
      continue;
    }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`${file}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = t.split(from).join(to);
    console.log(`OK  - ${file}: ${name}`);
  }
  fs.writeFileSync(p, t, "utf8");
}

const EDITS = {
  "BookWorkspacePage-MB2.js": [
    [
      "meeting room: flag, one date, whole hours",
      `  const isDeskType = /^DESK$/i.test(T.find((t) => String(t.workspaceTypeId) === v)?.typeCode ?? "");
`,
      `  const isDeskType = /^DESK$/i.test(T.find((t) => String(t.workspaceTypeId) === v)?.typeCode ?? "");
  /* meeting-room-slots kit: a Meeting Room (type code MEETING_ROOM) is booked on one date, by the whole
     hour, at the start times the server's meeting-room grid offers (opening time, then every hour plus
     the gap kept free between bookings). Every other type is unchanged. */
  const isMR = /^MEETING_ROOM$/i.test(T.find((t) => String(t.workspaceTypeId) === v)?.typeCode ?? "");
  a.useEffect(() => {
    isMR && A !== b && q(b);
  }, [isMR, b, A]);
  a.useEffect(() => {
    isMR && m % 60 !== 0 && ce(60);
  }, [isMR, m]);
`,
    ],
    [
      "meeting room: slots for the chosen duration",
      `    G(!0);
    H(null);
    try {
      re(await ae.slots(Number(j), Number(v), b));
    } catch (t) {
      o.error(t instanceof y ? t.message : "Failed to load slots.");
    } finally {
      G(!1);
    }
  }, [j, v, b, W, isVO, isM, isCustom]);`,
      `    G(!0);
    isMR || H(null);
    try {
      /* meeting-room-slots kit: a Meeting Room's start times depend on the duration (a start is offered
         only if the booking and the gap after it fit), so the duration goes with the request. The chosen
         start is kept while it is still free. */
      const list = isMR
        ? await fe(je.get("/availability/slots", { params: { locationId: Number(j), workspaceTypeId: Number(v), date: b, durationMinutes: m } }))
        : await ae.slots(Number(j), Number(v), b);
      re(list);
      isMR && H((cur) => (cur && (list || []).some((s) => s.startUtc === cur && s.isAvailable) ? cur : null));
    } catch (t) {
      o.error(t instanceof y ? t.message : "Failed to load slots.");
    } finally {
      G(!1);
    }
  }, [j, v, b, W, isVO, isM, isCustom, isMR, isMR ? m : 0]);`,
    ],
    [
      "meeting room: the gap, read from the server's grid",
      `  const canContinue = !pastStart && (!RGadm || !!RGcid) && (isVO`,
      `  /* meeting-room-slots kit: the gap between meeting-room bookings, as the server's grid spaces the starts. */
  const mrGap = isMR && D && D.length > 1 ? Math.round((parseUtc(D[1].startUtc).getTime() - parseUtc(D[0].startUtc).getTime()) / 6e4) - 60 : 0;
  const canContinue = !pastStart && (!RGadm || !!RGcid) && (isVO`,
    ],
    [
      "meeting room: Date label, the To date follows",
      `                    label: isVO || isM ? "Starts on" : "From date",
                    type: "date",
                    value: b,
                    onChange: (t) => {
                      const s = t.target.value;
                      pastPick.current = !0;
                      ie(s);
                      s > A && q(s);
                    },`,
      `                    label: isVO || isM ? "Starts on" : isMR ? "Date" : "From date",
                    type: "date",
                    value: b,
                    onChange: (t) => {
                      const s = t.target.value;
                      pastPick.current = !0;
                      ie(s);
                      (isMR || s > A) && q(s);
                    },`,
    ],
    [
      "meeting room: no To date",
      `                  !isVO &&
                    !isM &&
                    e.jsx(ee, {
                      label: "To date",`,
      `                  !isVO &&
                    !isM &&
                    !isMR &&
                    e.jsx(ee, {
                      label: "To date",`,
    ],
    [
      "meeting room: whole-hour durations",
      `                      options: Ce.map((t) => ({`,
      `                      options: (isMR ? Ce.filter((t) => t % 60 === 0) : Ce).map((t) => ({`,
    ],
    [
      "meeting room: hint",
      `                    : nDays > 0
                    ? \`\${nDays} day\${nDays === 1 ? "" : "s"}\${W ? " · pick a start time below" : " · booked as a whole day on each date"}\``,
      `                    : isMR
                    ? \`Booked by the whole hour on one date · pick a start time below\${mrGap > 0 ? \` · start times leave a \${mrGap}-minute gap between bookings\` : ""}\`
                    : nDays > 0
                    ? \`\${nDays} day\${nDays === 1 ? "" : "s"}\${W ? " · pick a start time below" : " · booked as a whole day on each date"}\``,
    ],
  ],
};

for (const [file, edits] of Object.entries(EDITS)) patch(file, edits);

// ---- sw.js ------------------------------------------------------------------------------------------------
const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
const before = sw;
for (const f of Object.keys(EDITS)) {
  const url = `assets/${f}`;
  const re = new RegExp(`\\{url:"${url.replace(/[.\-]/g, (c) => "\\" + c)}",revision:(null|"[^"]*")\\}`);
  if (re.test(sw)) sw = sw.replace(re, `{url:"${url}",revision:"${REV}"}`);
  else {
    const anchor = '{url:"index.html"';
    if (!sw.includes(anchor)) throw new Error("sw.js: no index.html entry to insert before");
    sw = sw.replace(anchor, `{url:"${url}",revision:"${REV}"},${anchor}`);
  }
}
sw = sw.replace(/\{url:"index\.html",revision:(null|"[^"]*")\}/, `{url:"index.html",revision:"${REV}"}`);
if (sw !== before) fs.writeFileSync(swf, sw, "utf8");
console.log(`OK  - sw.js revisions ${REV}${sw === before ? " (already done)" : ""}`);
