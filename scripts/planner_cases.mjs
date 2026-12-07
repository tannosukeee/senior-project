// The planner on 12 fixed cases, for checking that a planner change does only what it should.
//
//   node scripts/planner_cases.mjs                       writes data/processed/planner_cases.json
//   node scripts/planner_cases.mjs --out <file>          writes elsewhere (tests/test_planner_cases.py)
//   node scripts/planner_cases.mjs --index <index.html>  runs another version of the page, e.g.
//                                                        git show HEAD:web/index.html > /tmp/old.html
//
// Loads web/index.html's planner functions (found by name, never by line number) in a Node sandbox with the
// data files in web/, as scripts/planner_units.mjs does. The cases: the page's sample student (a CS
// sophomore, SAMPLE_COURSES, from Spring 2027), a CS freshman from Fall 2027 and from Spring 2027, and a
// freshman from Fall 2027 in each other major, then two concentration freshmen from Fall 2027 (CS Artificial
// Intelligence and Machine Learning, CPE Embedded Systems; these two cases also record "concentration"); all
// with a 16-unit cap and no summers. For each: the plan
// term by term, units, the chain bound (floatTable total), the smallest float, the choice in every open
// choose-one group, courses pulled in from outside the degree, and whether the overview panel shows
// "undefined" or "NaN". Prints a one-block summary per case. Changes nothing in web/.

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.join(ROOT, "web");
const DATA = ["graph_data.js", "quarter_data.js", "requirements_data.js", "dominance_data.js", "programs_data.js"];
const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const INDEX = arg("--index") || path.join(WEB, "index.html");
const OUT = arg("--out") || path.join(ROOT, "data", "processed", "planner_cases.json");

const html = fs.readFileSync(INDEX, "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const planner = scripts.find(s => /\bfunction buildPlan\(/.test(s));
if (!planner) throw new Error("no script with function buildPlan in " + INDEX);
const pure = planner.slice(0, planner.search(/\bfunction planOpts\(/));
const grab = name => {
    const i = planner.search(new RegExp(`\\bfunction ${name}\\(`));
    if (i < 0) throw new Error("no function " + name);
    let d = 0;
    for (let k = planner.indexOf("{", i); k < planner.length; k++) {
        if (planner[k] === "{") d++;
        else if (planner[k] === "}" && --d === 0) return planner.slice(i, k + 1);
    }
};
const linkSrc = planner.match(/const link = id => [^\n]*/)[0];
const majorBlock = scripts.find(s => /window\.MAJOR\s*=/.test(s) && /window\.REQUIREMENTS\s*=/.test(s));
const SAMPLE = JSON.parse(planner.match(/const SAMPLE_COURSES = (\[[^\]]*\])/)[1]);

const CASES = [
    ["sample (CS sophomore)", "CS", SAMPLE, "sophomore", "SP 2027"],
    ["CS freshman", "CS", [], "freshman", "F 2027"],
    ["CS freshman", "CS", [], "freshman", "SP 2027"],
    ...["SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"].map(m => [`${m} freshman`, m, [], "freshman", "F 2027"]),
    ["CS AI & ML freshman", "CS", [], "freshman", "F 2027", "artificial-intelligence-and-machine-learning"],
    ["CPE Embedded Systems freshman", "CPE", [], "freshman", "F 2027", "embedded-systems"],
];

const out = [];
for (const [label, major, courses, standing, start, concentration] of CASES) {
    const panel = {};
    const acct = JSON.stringify({ active: "x", accounts: { x: { me: concentration ? { major, concentration } : { major } } } });
    const doc = { getElementById: id => id === "major" ? { value: "Degree" } : { set innerHTML(v) { panel[id] = v; }, value: "" } };
    const ctx = { console, document: doc, localStorage: { getItem: () => acct, setItem() { } } };
    ctx.window = ctx;
    vm.createContext(ctx);
    for (const f of DATA) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
    vm.runInContext(majorBlock, ctx);
    vm.runInContext(pure + `
;me = { courses: ${JSON.stringify(courses)}, standing: ${JSON.stringify(standing)}, from: {}, major: ${JSON.stringify(major)},
        plan: { start: ${JSON.stringify(start)}, cap: 16, summer: false, failed: [] } };
computeBehind();
const planHtml = () => "";
${linkSrc}
${grab("showOverview")}
const r = buildPlan({ start: ${JSON.stringify(start)}, cap: 16, summer: false });
const ft = floatTable();
const choices = REQUIREMENTS.groups.filter(g => g.kind !== "note" && g.kind !== "required" && !groupDone(g) && !isElective(g))
    .map(g => ({ id: g.id, label: g.label, chosen: chosenOption(g).join("+") }));
const planned = plannedCourses(), sched = scheduleSet();
const outside = [...sched].filter(c => !planned.has(c));
showOverview();
globalThis.__out = { major: MAJOR, ...(CONCENTRATION ? { concentration: CONCENTRATION } : {}), terms: r.terms.length, units: r.terms.reduce((s, t) => s + t.units, 0),
    unitsPerTerm: r.terms.map(t => t.units), termsList: r.terms.map(t => t.label + ": " + t.courses.join(", ")),
    unscheduled: r.unscheduled, chainBound: ft.total, minFloat: Math.min(...ft.floats.values()),
    choices, outside, outsideUnits: outside.reduce((s, c) => s + planUnits(c), 0) };
`, ctx);
    const o = ctx.__out;
    if (o.major !== major) throw new Error(`loaded ${o.major}, wanted ${major}`);
    if ((o.concentration || undefined) !== concentration) throw new Error(`loaded ${o.concentration}, wanted ${concentration}`);
    o.undefinedInPanel = /undefined|NaN/.test(panel.panel || "");
    out.push({ label: `${label}, ${start}`, ...JSON.parse(JSON.stringify(o)) });
}

fs.writeFileSync(OUT, JSON.stringify({ source: path.relative(ROOT, INDEX), cases: out }, null, 1) + "\n");
for (const o of out)
    console.log(`${o.label.padEnd(34)} terms ${String(o.terms).padStart(2)}  units ${String(o.units).padStart(3)}  bound ${o.chainBound}`
        + `  minFloat ${o.minFloat}  outside ${o.outsideUnits}u [${o.outside.join(", ")}]  undefined:${o.undefinedInPanel}\n    `
        + o.choices.map(c => `${c.id} ${c.label.slice(0, 28)} = ${c.chosen}`).join("\n    "));
console.log("-> " + path.relative(ROOT, OUT));
