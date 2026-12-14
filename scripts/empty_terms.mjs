// Plans from the web planner, and why a plan has empty or one-course terms, for scripts/empty_terms.py.
//
//   node scripts/empty_terms.mjs --cases <in.json> --out <out.json>
//
// <in.json>: [{ id, major, concentration, courses, standing, start, settle, rule, progress }]. A case with
// "progress" (0-3) is a grid student: its courses are made here (see gridCourses). settle: call settleChoices
// before buildPlan, as the page's refresh does (planner_cases_e2e.mjs); without it, as flowchart_plans.mjs.
// rule: me.plan.rule to start from (the e2e baseline stores it).
//
// Loads web/index.html's planner functions in a Node sandbox with the data files in web/, as
// scripts/planner_cases_e2e.mjs does. For every plan: the terms, each term's class standing as schedulePlan
// counts it, and the page's own sparseTerms(r): for every sparse term (no course, or exactly one, between the
// first and the last non-empty term; and a last term with exactly one course) the courses of the next non-empty
// term with every reason each could not go in the sparse term (not offered that season, a prerequisite not
// finished before it, class standing, a corequisite taken later, the capstone pairing's hold, a "Concurrent:"
// partner that is itself blocked, the unit cap); movable, a course of any later term with no such reason (the plan
// could have placed it in the sparse term); end, the last term's courses with the reasons each could not go one
// term earlier (why the plan ends where it does). noPairing: the course count per term of the same plan without
// the capstone pairing (schedulePlan alone).
// Changes nothing in web/.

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

// Runs inside the sandbox, after the planner's functions.
const DIAGNOSE = String.raw`
function gridCourses(progress, start) {
    // A student with "progress" years of the major done: walk the courses the freshman plan schedules in catalog
    // order (requirement groups and their options as requirements_data.js lists them; courses pulled in from
    // outside the degree last, by code), taking each course whose prerequisites the courses taken so far meet
    // (class standing of the year before), with its "Concurrent:" partners and corequisites, pass after pass,
    // until progress / 4 of the plan's units are taken.
    me = { courses: [], standing: "freshman", from: {}, major: MAJOR, plan: { start, cap: 16, summer: false, failed: [] } };
    computeBehind();
    settleChoices(me.plan);
    const sched = [...scheduleSet()];
    const idx = new Map();
    for (const g of REQUIREMENTS.groups) for (const o of g.options || []) for (const c of o) if (!idx.has(c)) idx.set(c, idx.size);
    const list = sched.sort((a, b) => (idx.has(a) ? idx.get(a) : 1e9) - (idx.has(b) ? idx.get(b) : 1e9) || a.localeCompare(b));
    const total = list.reduce((s, c) => s + planUnits(c), 0);
    const budget = total * progress / 4;
    const level = Math.max(0, progress - 1);
    const done = new Set();
    const partnersOf = c => G.edges.filter(e => e.type === "concurrent" && (e.source === c || e.target === c))
        .map(e => e.source === c ? e.target : e.source).filter(x => list.includes(x));
    const ready = c => !byId[c] || !byId[c].tree || satisfied(byId[c].tree, done, level);
    let units = 0, moved = true;
    while (units < budget && moved) {
        moved = false;
        for (const c of list) {
            if (units >= budget) break;
            if (done.has(c) || !ready(c)) continue;
            const group = new Set([c, ...partnersOf(c)]);
            for (const x of [...group]) {
                const t = byId[x] && byId[x].coreq;
                if (t && !satisfied(t, new Set([...done, ...group]), level))
                    for (const y of usedCourses(t)) if (list.includes(y) && !done.has(y)) group.add(y);
            }
            if (![...group].every(x => done.has(x) || ready(x))) continue;
            group.forEach(x => { if (!done.has(x)) { done.add(x); units += planUnits(x); } });
            moved = true;
        }
    }
    return { courses: list.filter(c => done.has(c)), standing: LEVELS[progress], units, total };
}

// The plan's terms with each term's standing, and sparseTerms(r) (web/index.html): the page's own diagnosis.
function diagnose(r) {
    const { levels, sparse, movable, end } = sparseTerms(r);
    const T = r.terms, paired = r.paired || {};
    return {
        terms: T.map((t, i) => ({ label: t.label, season: t.season, seq: t.seq, courses: t.courses, units: t.units,
            cap: t.cap, level: LEVELS[levels[i]],
            offered: Object.fromEntries(t.courses.map(c => [c, seasonsOf(c).join(", ")])) })),
        unscheduled: r.unscheduled, paired, sparse, movable, end,
        catalogTotal: REQUIREMENTS.catalogTotal || null,
        ge: REQUIREMENTS.groups.filter(g => g.kind === "note" && /general education/i.test(g.section || ""))
            .reduce((s, g) => s + ((g.units && g.units[0]) || 0), 0),
        doneUnits: me.courses.reduce((s, c) => s + planUnits(c), 0),
    };
}
`;

const out = [];
for (const c of CASES) {
    const acct = JSON.stringify({ active: "x", accounts: { x: { me: c.concentration ? { major: c.major, concentration: c.concentration } : { major: c.major } } } });
    const load = () => {
        const doc = { getElementById: () => ({ set innerHTML(v) { }, value: "" }) };
        const ctx = { console, document: doc, localStorage: { getItem: () => acct, setItem() { } } };
        ctx.window = ctx;
        vm.createContext(ctx);
        for (const f of DATA) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
        vm.runInContext(majorBlock, ctx);
        return ctx;
    };
    let courses = c.courses, standing = c.standing, grid = null;
    if (c.progress !== undefined) {
        const g = load();
        vm.runInContext(pure + DIAGNOSE + `;globalThis.__grid = gridCourses(${c.progress}, ${JSON.stringify(c.start)});`, g);
        grid = JSON.parse(JSON.stringify(g.__grid));
        courses = grid.courses;
        standing = grid.standing;
    }
    const ctx = load();
    const plan = { start: c.start, cap: 16, summer: false, failed: [], ...(c.rule ? { rule: c.rule } : {}) };
    vm.runInContext(pure + DIAGNOSE + `
;me = { courses: ${JSON.stringify(courses)}, standing: ${JSON.stringify(standing)}, from: {}, major: ${JSON.stringify(c.major)},
        plan: ${JSON.stringify(plan)} };
computeBehind();
${c.settle ? "settleChoices(me.plan);" : ""}
const r = buildPlan(${c.settle ? "me.plan" : JSON.stringify({ start: c.start, cap: 16, summer: false })});
// The same plan without the capstone pairing: schedulePlan alone (buildPlan sets finishCtx the same way).
finishCtx = { start: ${JSON.stringify(c.start)}, summer: false };
const r0 = schedulePlan(${c.settle ? "me.plan" : JSON.stringify({ start: c.start, cap: 16, summer: false })});
globalThis.__out = { major: MAJOR, concentration: CONCENTRATION || null, ...diagnose(r),
    noPairing: r0.terms.map(t => t.courses.length) };
`, ctx);
    const o = JSON.parse(JSON.stringify(ctx.__out));
    if (o.major !== c.major || o.concentration !== (c.concentration || null)) throw new Error(`${c.id}: loaded ${o.major} ${o.concentration}`);
    out.push({ ...c, courses, standing, grid, ...o });
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1) + "\n");
