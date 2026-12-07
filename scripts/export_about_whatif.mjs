// Export the about page's what-if data from the planner's own code.
//
//   node scripts/export_about_whatif.mjs
//
// Loads web/index.html's planner functions (found by name, never by line number) in a Node sandbox,
// with the same data files the planner loads, then runs buildPlan for the sample student with every
// planned course failed once, with keepStanding off (the planner) and on (failed units still count).
// Writes web/about_whatif.js; the about page reads its outcomes only from that file.

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.join(ROOT, "web");
const OUT = path.join(WEB, "about_whatif.js");
const DATA = ["graph_data.js", "quarter_data.js", "requirements_data.js", "dominance_data.js", "programs_data.js"];

function fail(msg) {
    console.error("export_about_whatif: " + msg);
    process.exit(1);
}

const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);

// The planner's script is the inline block that declares buildPlan. Its pure part (data, the student,
// CPM and the scheduler) ends where planOpts starts: from there on the code builds the page.
const planner = scripts.find(s => /\bfunction buildPlan\(/.test(s));
if (!planner) fail("no inline <script> in web/index.html declares function buildPlan");
const cut = planner.search(/\bfunction planOpts\(/);
if (cut < 0) fail("function planOpts not found: cannot tell where the planner's pure code ends");
const pure = planner.slice(0, cut);

// Every name this export uses must be declared in that part.
const NEEDED = {
    function: ["buildPlan", "floatTable", "passTerm", "usedCourses", "reach", "seasonsOf", "planUnits", "termSequence"],
    const: ["SAMPLE_COURSES", "LEVELS", "prereqOut", "byId"],
    let: ["me"],
};
const missing = [];
for (const [kind, names] of Object.entries(NEEDED)) {
    for (const n of names) {
        // "const a = 1, b = 2;" declares b too
        const re = kind === "function" ? new RegExp(`\\bfunction ${n}\\(`) : new RegExp(`\\b${kind}\\s[^;]*?\\b${n}\\s*=`);
        if (!re.test(pure)) missing.push(`${kind} ${n}`);
    }
}
// The block that loads the major (REQUIREMENTS) before the planner starts.
const majorBlock = scripts.find(s => /window\.MAJOR\s*=/.test(s) && /window\.REQUIREMENTS\s*=/.test(s));
if (!majorBlock) missing.push("the script that sets window.MAJOR and window.REQUIREMENTS");
// The sample student and the plan settings, as the planner writes them.
const sample = planner.match(/name:\s*"Sample student",\s*me:\s*\{\s*courses:\s*\[\.\.\.SAMPLE_COURSES\],\s*standing:\s*"(\w+)".*?major:\s*"(\w+)"/);
if (!sample) missing.push('the sample account ({ name: "Sample student", me: { courses, standing, major } })');
const optsSrc = planner.slice(cut).match(/function planOpts\(\)\s*\{[\s\S]*?me\.plan\s*=\s*me\.plan\s*\|\|\s*(\{[^}]*\})/);
if (!optsSrc) missing.push("the default plan settings in planOpts");
if (missing.length) fail("missing from web/index.html:\n  " + missing.join("\n  "));

const [, standing, major] = sample;
const opts = Function(`return (${optsSrc[1]});`)();      // { start: "SP 2027", cap: 16, summer: false }

const ctx = { console, localStorage: { getItem: () => null, setItem() { } } };
ctx.window = ctx;
vm.createContext(ctx);
for (const f of DATA) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
vm.runInContext(majorBlock, ctx, { filename: "index.html (major)" });
vm.runInContext(pure + `
;me = { courses: [...SAMPLE_COURSES], standing: ${JSON.stringify(standing)}, from: {}, major: ${JSON.stringify(major)}, plan: ${JSON.stringify({ ...opts, failed: [] })} };
globalThis.__planner = { buildPlan, floatTable, passTerm, usedCourses, reach, seasonsOf, planUnits, termSequence, prereqOut, byId, SAMPLE_COURSES, LEVELS };
`, ctx, { filename: "index.html (planner)" });
const P = ctx.__planner;
if (ctx.MAJOR !== major) fail(`the planner loaded major ${ctx.MAJOR}, the sample student is ${major}`);

const run = (failed, keepStanding) => P.buildPlan({ ...opts, failed, keepStanding });
const base = run([], false);
const baseAt = P.passTerm(base);
const planned = base.terms.flatMap(t => t.courses);
const done = [...P.SAMPLE_COURSES];
if (base.unscheduled.length) fail("the base plan leaves courses unscheduled: " + base.unscheduled.join(", "));

const hasStanding = t => t.leaf ? t.leaf === "STANDING" : t.args.some(hasStanding);
const prereqsOf = c => (P.byId[c] && P.byId[c].tree ? [...P.usedCourses(P.byId[c].tree)] : []);

// Why a course moved, from the planner's own data (see RULE below).
function classify(course, failed, after, afterOtherToggle, keepStanding, r) {
    const blocker = prereqsOf(course).find(p => after[p] !== undefined && after[p] >= baseAt[course]);
    if (blocker) return { why: "prerequisite", blocker };
    // buildPlan's capstone pairing (r.paired: first course -> the term it was held to) placed it there.
    const passSeq = (r.terms.find(t => t.courses.includes(course) && !t.failed.includes(course)) || {}).seq;
    if (r.paired && course in r.paired && passSeq === r.paired[course]) return { why: "pair" };
    const tree = P.byId[course] && P.byId[course].tree;
    if (!keepStanding && tree && hasStanding(tree) && (afterOtherToggle[course] ?? Infinity) < after[course]) return { why: "standing" };
    return { why: "room" };
}

function outcome(course, keepStanding) {
    const r = run([course], keepStanding);
    const other = P.passTerm(run([course], !keepStanding));
    const after = P.passTerm(r);
    const failedAt = r.terms.findIndex(t => t.failed.includes(course));
    const moved = {};
    for (const c of planned) {
        if (c === course) continue;
        const by = after[c] - baseAt[c];
        if (by === 0) continue;
        // Greedy scheduling is not monotone (index.html: Graham's anomaly): a course can move earlier.
        moved[c] = by < 0 ? { by, why: "earlier" } : { by, ...classify(c, course, after, other, keepStanding, r) };
    }
    if (r.unscheduled.length) fail(`failing ${course} leaves courses unscheduled: ${r.unscheduled.join(", ")}`);
    return { terms: r.terms.length, failedAt, retakeAt: after[course], at: after, moved };
}

const floats = base.floats;
const fails = {};
for (const c of planned) fails[c] = { off: outcome(c, false), on: outcome(c, true) };

const maxTerms = Math.max(base.terms.length, ...Object.values(fails).flatMap(f => [f.off.terms, f.on.terms]));
const termLabels = P.termSequence(opts.start, maxTerms, opts.summer).map(t => t.label);
if (termLabels.length < maxTerms) fail("could not name every term");

const RULE = {
    prerequisite: "Waits for a prerequisite: a course it needs (the planner's usedCourses of its prerequisite tree) now finishes in or after the term it was planned for.",
    standing: "Waits for senior standing: it needs senior standing, no prerequisite holds it back, and it moves less when failed units still count (keepStanding).",
    pair: "Kept with its capstone partner: the first course of a two-course capstone (CAPSTONE_PAIRS in index.html), which the planner places in the term before the second when that does not delay graduation; no prerequisite holds it back.",
    earlier: "Moved earlier: the planner's greedy schedule is not monotone (Graham's anomaly, as index.html notes), so a retake can free a place sooner.",
    room: "Moved to make room: every other move. No prerequisite holds it back; the retake takes its place under the 16-unit cap and the planner's ordering.",
};

const data = {
    source: "scripts/export_about_whatif.mjs: buildPlan from web/index.html",
    student: { courses: done, standing, major },
    opts: { start: opts.start, cap: opts.cap, summer: opts.summer },
    terms: termLabels,
    base: { terms: base.terms.length, at: baseAt },
    planned,
    floats,
    rule: RULE,
    fails,
};
fs.writeFileSync(OUT, "// Generated by scripts/export_about_whatif.mjs from the planner's buildPlan. Do not edit.\n"
    + "window.ABOUT_WHATIF = " + JSON.stringify(data) + ";\n");

// The table it wrote.
const L = i => termLabels[i];
const why = { prerequisite: "waits for a prerequisite", standing: "waits for senior standing", pair: "kept with its capstone partner", room: "moved to make room", earlier: "moved earlier" };
const movedText = m => Object.entries(m).map(([c, v]) => `${c} ${v.by > 0 ? "+" : "−"}${Math.abs(v.by)} (${why[v.why]})`).join("; ") || "nothing";
console.log(`Sample student: ${major}, ${standing}, completed ${done.join(", ")}`);
console.log(`Plan: start ${opts.start}, ${opts.cap} units, summers ${opts.summer ? "on" : "off"}; ${base.terms.length} terms without a failure\n`);
console.log("| Course | Float | Planned | Toggle off | Toggle on | Moves, toggle off | Moves, toggle on |");
console.log("|---|---|---|---|---|---|---|");
for (const c of planned) {
    const f = fails[c];
    console.log(`| ${c} | ${floats[c]} | ${L(baseAt[c])} | ${f.off.terms} | ${f.on.terms} | ${movedText(f.off.moved)} | ${movedText(f.on.moved)} |`);
}
console.log(`\nWrote ${path.relative(ROOT, OUT)} (${planned.length} courses x 2 toggles)`);
