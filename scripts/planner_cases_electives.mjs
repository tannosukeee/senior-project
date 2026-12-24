// The planner with "Auto-fill electives" on, for seven freshmen from Fall 2027 with a 16-unit cap and no summers:
// CS General Curriculum, CS Artificial Intelligence and Machine Learning, EE, MATH and STAT (STAT sources the GE
// that does not fit, cited in docs/report/limitations.md), and EE's two concentrations (fix c).
//
//   node scripts/planner_cases_electives.mjs                writes data/processed/planner_cases_electives.json
//   node scripts/planner_cases_electives.mjs --out <file>   writes elsewhere
//
// Loads web/index.html's planner functions in a Node sandbox with the data files in web/, as
// scripts/planner_cases.mjs does. For each case: the GE units of the degree, the plan with the toggle off (off: term by term) and with it on (the
// same required plan, the suggestions in each term, each term's units and cap), every constraint row of
// elective_fill.json that applies, with its count and any shortfall, the notes shown, and per elective group the
// suggested courses. tests/test_elective_fill.py checks the result. Changes nothing in web/.

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.join(ROOT, "web");
const DATA = ["graph_data.js", "quarter_data.js", "requirements_data.js", "dominance_data.js", "programs_data.js",
    "elective_fill_data.js"];
const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const OUT = arg("--out") || path.join(ROOT, "data", "processed", "planner_cases_electives.json");

const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const planner = scripts.find(s => /\bfunction buildPlan\(/.test(s));
const pure = planner.slice(0, planner.search(/\bfunction planOpts\(/));
const majorBlock = scripts.find(s => /window\.MAJOR\s*=/.test(s) && /window\.REQUIREMENTS\s*=/.test(s));

const CASES = [
    ["CS freshman", "CS", null],
    ["CS AI & ML freshman", "CS", "artificial-intelligence-and-machine-learning"],
    ["EE freshman", "EE", null],
    ["MATH freshman", "MATH", null],
    ["STAT freshman", "STAT", null],
    ["EE Electronics, Controls, and Communications freshman", "EE", "electronics-controls-and-communications"],
    ["EE Power freshman", "EE", "power"],
];
const START = "F 2027";

const out = [];
for (const [label, major, concentration] of CASES) {
    const acct = JSON.stringify({ active: "x", accounts: { x: { me: concentration ? { major, concentration } : { major } } } });
    const doc = { getElementById: () => ({ set innerHTML(v) { }, value: "" }) };
    const ctx = { console, document: doc, localStorage: { getItem: () => acct, setItem() { } } };
    ctx.window = ctx;
    vm.createContext(ctx);
    for (const f of DATA) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
    vm.runInContext(majorBlock, ctx);
    vm.runInContext(pure + `
;me = { courses: [], standing: "freshman", from: {}, major: ${JSON.stringify(major)},
        plan: { start: ${JSON.stringify(START)}, cap: 16, summer: false, failed: [], fillElectives: true } };
computeBehind();
const off = buildPlan({ start: ${JSON.stringify(START)}, cap: 16, summer: false }).terms.map(t => ({ label: t.label, courses: t.courses }));
const r0 = buildPlan({ start: ${JSON.stringify(START)}, cap: 16, summer: false });
const f = fillElectives(r0);
const r = buildPlan({ start: ${JSON.stringify(START)}, cap: 16, summer: false });   // after the fill: unchanged
if (JSON.stringify(r.terms) !== JSON.stringify(r0.terms)) throw new Error("the fill changed the required plan");
globalThis.__out = { major: MAJOR,
    ge: REQUIREMENTS.groups.filter(g => g.kind === "note" && /general education/i.test(g.section || "")).reduce((s, g) => s + ((g.units && g.units[0]) || 0), 0), ...(CONCENTRATION ? { concentration: CONCENTRATION } : {}),
    terms: r.terms.map((t, i) => ({ label: t.label, season: t.season, cap: t.cap, required: t.courses, requiredUnits: t.units,
        suggested: f.terms[i], units: t.units + f.terms[i].reduce((s, x) => s + x.units, 0) })),
    off, groups: f.groups, rows: f.rows, notes: f.notes.map(n => n.id),
    planned: [...scheduleSet()].sort(),
    claimed: REQUIREMENTS.groups.filter(g => g.kind !== "note" && !isElective(g) && !groupDone(g))
        .map(g => ({ id: g.id, courses: chosenOption(g) })) };
`, ctx);
    const o = JSON.parse(JSON.stringify(ctx.__out));
    if (o.major !== major || (o.concentration || null) !== concentration) throw new Error(`loaded ${o.major} ${o.concentration}`);
    out.push({ label: `${label}, ${START}`, ...o });
}

fs.writeFileSync(OUT, JSON.stringify({ source: "web/index.html", cases: out }, null, 1) + "\n");
for (const o of out) {
    const left = o.terms.reduce((s, t) => s + Math.max(0, t.cap - t.units), 0);
    console.log(`${o.label}: ${o.terms.length} terms; GE ${o.ge}, room left ${left}, GE that does not fit ${Math.max(0, o.ge - left)}`);
    o.terms.forEach(t => console.log(`  ${t.label.padEnd(8)} ${String(t.units).padStart(2)}/${t.cap}  `
        + t.suggested.map(x => `${x.courses.join(" & ")} [${x.group}]`).join(", ")));
    o.rows.forEach(r => console.log(`  ${r.id} ${r.groups.join("+").slice(0, 40)} ${r.count} ${r.value} (min ${r.min}, max ${r.max})${r.short ? " SHORT " + r.short : ""}`));
}
console.log("-> " + path.relative(ROOT, OUT));
