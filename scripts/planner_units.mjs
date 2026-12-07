// Units the web planner schedules for a new student, against the degree total the catalog states.
//
//   node scripts/planner_units.mjs
//
// Loads web/index.html's planner functions (found by name, never by line number) in a Node sandbox with
// the same data files the planner loads, as scripts/export_about_whatif.mjs does, and runs buildPlan for
// a freshman with no courses in every major, starting Fall 2027 with a 16-unit cap and no summers.
// The catalog total is the first "Total Units" row of the degree's course list on the saved catalog page,
// data/raw/programs/bs-<major>.html, as prereq.graph.programs records it (catalog_total in programs.json and
// web/programs_data.js, with its page and line); the planner's own summary shows the same number.
// Writes data/processed/planner_units.json. Changes nothing in web/.

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.join(ROOT, "web");
const OUT = path.join(ROOT, "data", "processed", "planner_units.json");
const DATA = ["graph_data.js", "quarter_data.js", "requirements_data.js", "dominance_data.js", "programs_data.js"];
const OPTS = { start: "F 2027", cap: 16, summer: false };
const STANDING = "freshman";

function fail(msg) {
    console.error("planner_units: " + msg);
    process.exit(1);
}

const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const planner = scripts.find(s => /\bfunction buildPlan\(/.test(s));
if (!planner) fail("no inline <script> in web/index.html declares function buildPlan");
const cut = planner.search(/\bfunction planOpts\(/);
if (cut < 0) fail("function planOpts not found: cannot tell where the planner's pure code ends");
const pure = planner.slice(0, cut);
for (const n of ["buildPlan", "plannedCourses", "planUnits"])
    if (!new RegExp(`\\bfunction ${n}\\(`).test(pure)) fail(`function ${n} not found in the planner's pure code`);
const majorBlock = scripts.find(s => /window\.MAJOR\s*=/.test(s) && /window\.REQUIREMENTS\s*=/.test(s));
if (!majorBlock) fail("no script sets window.MAJOR and window.REQUIREMENTS");

// The majors the planner offers: the keys of programs_data.js.
const probe = { window: {} };
vm.createContext(probe);
vm.runInContext(fs.readFileSync(path.join(WEB, "programs_data.js"), "utf8"), probe);
const programs = Object.values(probe.window).find(v => v && typeof v === "object" && v.CS && v.CS.groups);
if (!programs) fail("programs_data.js does not define the programs");

const catalogTotal = major => programs[major].catalog_total || null;

const out = { settings: { standing: STANDING, courses: [], ...OPTS }, majors: {} };
for (const major of Object.keys(programs)) {
    const acct = JSON.stringify({ active: "x", accounts: { x: { me: { major } } } });
    const ctx = { console, localStorage: { getItem: () => acct, setItem() { } } };
    ctx.window = ctx;
    vm.createContext(ctx);
    for (const f of DATA) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
    vm.runInContext(majorBlock, ctx, { filename: "index.html (major)" });
    vm.runInContext(pure + `
;me = { courses: [], standing: ${JSON.stringify(STANDING)}, from: {}, major: ${JSON.stringify(major)}, plan: ${JSON.stringify({ ...OPTS, failed: [] })} };
globalThis.__planner = { buildPlan, plannedCourses, planUnits, chosenOption, REQUIREMENTS, isElective, groupDone };
`, ctx, { filename: "index.html (planner)" });
    if (ctx.MAJOR !== major) fail(`the planner loaded major ${ctx.MAJOR}, wanted ${major}`);
    const P = ctx.__planner;
    const r = P.buildPlan({ ...OPTS });
    if (r.unscheduled.length) fail(`${major}: courses left unscheduled: ${r.unscheduled.join(", ")}`);
    const units = r.terms.reduce((s, t) => s + t.units, 0);
    const total = catalogTotal(major);
    const share = v => Math.round(1000 * units / v) / 1000;
    out.majors[major] = {
        name: programs[major].name, terms: r.terms.length, courses: r.terms.reduce((s, t) => s + t.courses.length, 0),
        units_scheduled: units, catalog_total: total,
        per_term: r.terms.map(t => ({ term: t.label, units: t.units, room: t.cap - t.units, courses: t.courses })),
        choices: Object.fromEntries(P.REQUIREMENTS.groups.filter(g => g.kind === "choose" && !P.isElective(g) && !P.groupDone(g))
            .map(g => [g.id, P.chosenOption(g).join("+")])),
        share: total ? { of_min: share(total.min), of_max: share(total.max) } : null,
    };
    console.log(`${major.padEnd(5)} ${String(units).padStart(3)} units in ${r.terms.length} terms; catalog ${total ? total.text : "no total"}`);
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 2) + "\n");
console.log("-> " + path.relative(ROOT, OUT));
