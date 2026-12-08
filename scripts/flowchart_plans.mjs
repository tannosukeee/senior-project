// The planner's plan for each flowchart case, for src/prereq/evaluation/flowchart_check.py.
//
//   node scripts/flowchart_plans.mjs --cases <in.json> --out <out.json>
//
// <in.json>: [{ id, major, concentration, courses, standing, start }]. The cases come from the example
// flowcharts (data/raw/flowcharts/2026-28, see SOURCE.md): a 4-year chart is a freshman with no courses, a
// transfer chart a junior with the chart's "potential transfer credit" panel entered as completed (our assumption;
// the panel says "may have"). All with a 16-unit cap, no summers, the auto-fill toggle off.
// Loads web/index.html's planner functions in a Node sandbox with the data files in web/, as
// scripts/planner_cases.mjs does. For each case: the plan term by term, what is unscheduled, the planned and
// scheduled course sets, every requirement group with the option the planner holds, and each course's units as
// the planner counts them. Changes nothing in web/.

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.join(ROOT, "web");
const DATA = ["graph_data.js", "quarter_data.js", "requirements_data.js", "dominance_data.js", "programs_data.js"];
const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const CASES = JSON.parse(fs.readFileSync(arg("--cases"), "utf8"));
const OUT = arg("--out");

const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const planner = scripts.find(s => /\bfunction buildPlan\(/.test(s));
const pure = planner.slice(0, planner.search(/\bfunction planOpts\(/));
const majorBlock = scripts.find(s => /window\.MAJOR\s*=/.test(s) && /window\.REQUIREMENTS\s*=/.test(s));

const out = [];
for (const c of CASES) {
    const acct = JSON.stringify({ active: "x", accounts: { x: { me: c.concentration ? { major: c.major, concentration: c.concentration } : { major: c.major } } } });
    const doc = { getElementById: () => ({ set innerHTML(v) { }, value: "" }) };
    const ctx = { console, document: doc, localStorage: { getItem: () => acct, setItem() { } } };
    ctx.window = ctx;
    vm.createContext(ctx);
    for (const f of DATA) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
    vm.runInContext(majorBlock, ctx);
    const opts = { start: c.start, cap: 16, summer: false };
    vm.runInContext(pure + `
;me = { courses: ${JSON.stringify(c.courses)}, standing: ${JSON.stringify(c.standing)}, from: {}, major: ${JSON.stringify(c.major)},
        plan: { start: ${JSON.stringify(c.start)}, cap: 16, summer: false, failed: [] } };
computeBehind();
const r = buildPlan(${JSON.stringify(opts)});
const sched = scheduleSet(), planned = plannedCourses();
globalThis.__out = { major: MAJOR, majorName: MAJOR_NAME, concentration: CONCENTRATION || null,
    terms: r.terms.map(t => ({ label: t.label, season: t.season, courses: t.courses, units: t.units, cap: t.cap })),
    unscheduled: r.unscheduled, planned: [...planned].sort(), scheduled: [...sched].sort(),
    groups: REQUIREMENTS.groups.filter(g => g.kind !== "note").map(g => ({ id: g.id, label: g.label, kind: g.kind,
        elective: isElective(g), done: groupDone(g), options: g.options, chosen: isElective(g) ? [] : chosenOption(g) })),
    units: Object.fromEntries([...sched, ...me.courses].map(x => [x, planUnits(x)])) };
`, ctx);
    const o = JSON.parse(JSON.stringify(ctx.__out));
    if (o.major !== c.major || o.concentration !== (c.concentration || null)) throw new Error(`${c.id}: loaded ${o.major} ${o.concentration}`);
    out.push({ id: c.id, start: c.start, standing: c.standing, courses: c.courses, ...o });
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1) + "\n");
