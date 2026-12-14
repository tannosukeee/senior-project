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
// counts it, and for every sparse term (no course, or exactly one, between the first and the last non-empty term;
// and a last term with exactly one course) the courses of the next non-empty term with every reason each could not
// go in the sparse term, read from the plan: not offered that season, a prerequisite not finished before it
// (with the term the plan finishes it), class standing, a corequisite taken later, the capstone pairing's hold
// (buildPlan's notBefore), a "Concurrent:" partner that is itself blocked, the unit cap. A course of any later term
// with no such reason is listed as movable: the plan could have placed it in the sparse term. end: the last term's
// courses with the reasons each could not go one term earlier (why the plan ends where it does). noPairing: the
// course count per term of the same plan without the capstone pairing (schedulePlan alone).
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

function diagnose(r) {
    const T = r.terms;
    const levels = [];
    {   // standing at the start of each term, as schedulePlan counts it (empty fall/spring terms count too)
        let level = LEVELS.indexOf(me.standing), earned = 0;
        for (const t of T) {
            levels.push(level);
            const lost = t.failed.reduce((s, c) => s + planUnits(c), 0);
            earned += Math.max(0, Math.min(t.cap, 30 / TERMS_PER_LEVEL) - lost);
            while (earned >= 30 && level < LEVELS.length - 1) { earned -= 30; level++; }
        }
    }
    const termOf = {};
    T.forEach((t, i) => t.courses.forEach(c => { if (!t.failed.includes(c)) termOf[c] = i; }));
    const doneBefore = T.map((_, k) => new Set([...me.courses, ...T.slice(0, k).flatMap(t => t.courses.filter(c => !t.failed.includes(c)))]));
    const paired = r.paired || {};
    const partnersOf = c => G.edges.filter(e => e.type === "concurrent" && (e.source === c || e.target === c))
        .map(e => e.source === c ? e.target : e.source).filter(x => termOf[x] !== undefined);

    // The leaves that keep tree t from being met: every unmet branch of an AND; of an OR, the branch the plan
    // took (all its courses finished somewhere in the plan, the earliest), else the first usable branch.
    function blockers(t, done, level, out) {
        if (satisfied(t, done, level)) return out;
        if (t.leaf) {
            if (t.leaf === "COURSE") out.courses.push(t.code);
            if (t.leaf === "STANDING") out.standing = t.level;
            return out;
        }
        const args = usableArgs(t);
        if (t.op === "AND") { args.forEach(a => blockers(a, done, level, out)); return out; }
        const when = a => { const cs = [...usedCourses(a)]; return cs.every(c => done.has(c) || termOf[c] !== undefined) ? Math.max(-1, ...cs.map(c => termOf[c] ?? -1)) : Infinity; };
        const best = args.reduce((b, a) => when(a) < when(b) ? a : b, args[0]);
        return blockers(best, done, level, out);
    }

    function why(c, k, partners = true) {
        const R = [], t = T[k], n = byId[c];
        if (!seasonsOf(c).includes(t.season)) R.push({ kind: "season", offered: seasonsOf(c).join(", ") });
        if (n && n.tree && !satisfied(n.tree, doneBefore[k], levels[k])) {
            const b = blockers(n.tree, doneBefore[k], levels[k], { courses: [], standing: null });
            for (const x of b.courses) R.push({ kind: "prereq", course: x, term: termOf[x] ?? null });
            if (b.standing) R.push({ kind: "standing", need: b.standing, have: LEVELS[levels[k]] });
        }
        if (n && n.coreq) {
            const have = new Set([...doneBefore[k], ...t.courses, c]);
            if (!satisfied(n.coreq, have, levels[k]))
                for (const x of blockers(n.coreq, have, levels[k], { courses: [], standing: null }).courses)
                    if ((termOf[x] ?? Infinity) > k) R.push({ kind: "coreq", course: x, term: termOf[x] ?? null });
        }
        if (paired[c] !== undefined && paired[c] > t.seq) R.push({ kind: "pairing", until: paired[c] });
        if (partners) for (const p of partnersOf(c)) {
            if (termOf[p] < k) continue;                    // partner finished before: nothing to wait for
            const w = why(p, k, false);
            if (w.length) R.push({ kind: "partner", course: p, reasons: w.map(x => x.kind) });
        }
        if (!R.length) {
            const u = planUnits(c) + (partners ? partnersOf(c).filter(p => termOf[p] !== k).reduce((s, p) => s + planUnits(p), 0) : 0);
            if (t.courses.length > 0 && t.units + u > t.cap) R.push({ kind: "cap", units: t.units, add: u, cap: t.cap });
        }
        return R;
    }

    const nonEmpty = T.map((t, i) => t.courses.length ? i : -1).filter(i => i >= 0);
    const sparse = [], movable = [];
    let end = null;                                             // why the plan ends where it does
    if (nonEmpty.length > 1) {
        const l = nonEmpty[nonEmpty.length - 1];
        end = { k: l, waiting: T[l].courses.map(c => ({ course: c, reasons: why(c, l - 1) })) };
    }
    if (nonEmpty.length) {
        const f = nonEmpty[0], l = nonEmpty[nonEmpty.length - 1];
        const look = (k, kind) => {
            const n = T.findIndex((t, i) => i > k && t.courses.length > 0);
            const target = kind === "final-single" ? l : n;
            const at = kind === "final-single" ? l - 1 : k;     // a lone last course: why not one term earlier
            sparse.push({ k, kind, at, next: target,
                waiting: T[target].courses.map(c => ({ course: c, reasons: why(c, at) })) });
            for (let j = at + 1; j < T.length; j++) for (const c of T[j].courses)
                if (!why(c, at).length) movable.push({ k: at, course: c, from: j });
        };
        for (let k = f + 1; k < l; k++) {
            if (T[k].courses.length === 0) look(k, "empty");
            else if (T[k].courses.length === 1) look(k, "single");
        }
        if (l > f && T[l].courses.length === 1) look(l, "final-single");
    }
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
