// The plans the browser test (tests/e2e/test_user_flow.py) must see on the page, from the planner itself.
//
//   node scripts/planner_cases_e2e.mjs                 writes data/processed/planner_cases_e2e.json
//   node scripts/planner_cases_e2e.mjs --out <file>    writes elsewhere
//
// Loads web/index.html's planner functions in a Node sandbox with the data files in web/, as
// scripts/planner_cases.mjs does. The plan depends on the path as well as the final state: every page refresh
// stores the option rule's pick of each choose-one group in me.plan.rule (settleChoices), and a later visit keeps
// it unless another option finishes two terms earlier (ruleOption). So each case replays the refreshes the
// browser test goes through ("steps": each a state the page is refreshed in; a new major or concentration is a
// page reload), carrying me.plan from step to step with the page's resets (a new major or concentration, or a
// removed course, clears me.plan.rule and me.plan.choice), and builds the plan in the last one.
// The cases, all ending at Fall 2027, cap 16, no summers:
//   - the sample student (CS, SAMPLE_COURSES, sophomore, opens at Spring 2027) -> concentration Artificial
//     Intelligence and Machine Learning -> Fall 2027, with "Auto-fill electives" off and on;
//   - a new student from the sign-up wizard, freshman with no courses, in SE, CPE, EE and ME: opens at Spring
//     2027 -> Fall 2027.
// For each: per term the label, the required courses, the suggested electives (toggle on), and the "used / cap"
// units the term head shows. Kept apart from data/processed/planner_cases.json, which stays the byte-identical
// baseline. Changes nothing in web/.

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.join(ROOT, "web");
const DATA = ["graph_data.js", "quarter_data.js", "requirements_data.js", "dominance_data.js", "programs_data.js",
    "elective_fill_data.js"];
const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const OUT = arg("--out") || path.join(ROOT, "data", "processed", "planner_cases_e2e.json");

const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const planner = scripts.find(s => /\bfunction buildPlan\(/.test(s));
const pure = planner.slice(0, planner.search(/\bfunction planOpts\(/));
const majorBlock = scripts.find(s => /window\.MAJOR\s*=/.test(s) && /window\.REQUIREMENTS\s*=/.test(s));
const SAMPLE = JSON.parse(planner.match(/const SAMPLE_COURSES = (\[[^\]]*\])/)[1]);
const START = "F 2027";

const step = (major, concentration, courses, standing, start, fillElectives = false) =>
    ({ major, concentration, courses, standing, start, fillElectives });
const AIML = "artificial-intelligence-and-machine-learning";
const sample = fill => [step("CS", null, SAMPLE, "sophomore", "SP 2027"), step("CS", AIML, SAMPLE, "sophomore", "SP 2027"),
    step("CS", AIML, SAMPLE, "sophomore", START, fill)];
const CASES = [
    { id: "cs-aiml-sample", steps: sample(false) },
    { id: "cs-aiml-sample-fill", steps: sample(true) },
    ...["SE", "CPE", "EE", "ME"].map(m => ({ id: `${m.toLowerCase()}-freshman`,
        steps: [step(m, null, [], "freshman", "SP 2027"), step(m, null, [], "freshman", START)] })),
];

const out = [];
for (const c of CASES) {
    let plan = null, o = null;
    for (const [k, s] of c.steps.entries()) {
        const acct = JSON.stringify({ active: "x", accounts: { x: { me: s.concentration ? { major: s.major, concentration: s.concentration } : { major: s.major } } } });
        const doc = { getElementById: () => ({ set innerHTML(v) { }, value: "" }) };
        const ctx = { console, document: doc, localStorage: { getItem: () => acct, setItem() { } } };
        ctx.window = ctx;
        vm.createContext(ctx);
        for (const f of DATA) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
        vm.runInContext(majorBlock, ctx);
        // The page's resets (resetPicks): a new major or concentration, or a completed course removed, clears the
        // stored picks; adding a course keeps them.
        const prev = c.steps[k - 1];
        if (plan && prev && (prev.major !== s.major || prev.concentration !== s.concentration
            || prev.courses.some(x => !s.courses.includes(x)))) { delete plan.rule; delete plan.choice; }
        plan = { cap: 16, summer: false, failed: [], ...(plan || {}), start: s.start, fillElectives: s.fillElectives };
        vm.runInContext(pure + `
;me = { courses: ${JSON.stringify(s.courses)}, standing: ${JSON.stringify(s.standing)}, from: {}, major: ${JSON.stringify(s.major)},
        plan: ${JSON.stringify(plan)} };
computeBehind();
settleChoices(me.plan);          // what refresh() does before it draws the plan
const r = buildPlan(me.plan);
const f = me.plan.fillElectives ? fillElectives(r) : null;
globalThis.__out = { major: MAJOR, concentration: CONCENTRATION || null, plan: me.plan,
    terms: r.terms.map((t, i) => {
        const sugg = f ? f.terms[i] : [];
        return { label: t.label, courses: t.courses, suggested: sugg.map(x => x.courses.join(" & ")),
                 head: (t.units + sugg.reduce((s, x) => s + x.units, 0)) + " / " + t.cap + " units" };
    }),
    unscheduled: r.unscheduled };
`, ctx);
        o = JSON.parse(JSON.stringify(ctx.__out));
        if (o.major !== s.major || o.concentration !== s.concentration) throw new Error(`${c.id} step ${k}: loaded ${o.major} ${o.concentration}`);
        plan = o.plan;
    }
    const last = c.steps.at(-1);
    out.push({ id: c.id, steps: c.steps, major: last.major, concentration: last.concentration, courses: last.courses,
        standing: last.standing, start: last.start, fill: last.fillElectives, rule: plan.rule, terms: o.terms, unscheduled: o.unscheduled });
}
fs.writeFileSync(OUT, JSON.stringify({ source: "web/index.html", cases: out }, null, 1) + "\n");
for (const o of out) console.log(`${o.id}: ${o.terms.length} terms; ${o.terms.map(t => t.head.split(" ")[0]).join(" ")}`);
