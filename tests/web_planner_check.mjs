// Runs web/index.html's planner functions in a Node sandbox (as scripts/planner_units.mjs does) and prints
// JSON for tests/test_web_planner.py:
//   replan:  a freshman who replans every term (the courses of the term just planned become done, the start
//            moves on a term, settleChoices stores the rule's choice) and the choice of every open group
//            each term, for STAT and CS;
//   cases:   single checks of the sticky rule (one option, and a set for a group that needs several), the elective
//            flag and the one-group-per-course rule;
//   picks:   adding a completed course keeps the stored picks, removing one clears them (removeCourse, resetPicks);
//   concentrations: the groups the planner loads for each concentration of CS, CPE, ME and EE, and by default.
//   node tests/web_planner_check.mjs
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.join(ROOT, "web");
const DATA = ["graph_data.js", "quarter_data.js", "requirements_data.js", "dominance_data.js", "programs_data.js"];
const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const planner = scripts.find(s => /\bfunction buildPlan\(/.test(s));
const pure = planner.slice(0, planner.search(/\bfunction planOpts\(/));
const majorBlock = scripts.find(s => /window\.MAJOR\s*=/.test(s) && /window\.REQUIREMENTS\s*=/.test(s));

// resetPicks and removeCourse sit with the page's event handlers, after planOpts: taken by name.
const grab = name => {
    const i = planner.search(new RegExp(`\\bfunction ${name}\\(`));
    if (i < 0) throw new Error("no function " + name);
    let d = 0;
    for (let k = planner.indexOf("{", i); k < planner.length; k++) {
        if (planner[k] === "{") d++;
        else if (planner[k] === "}" && --d === 0) return planner.slice(i, k + 1);
    }
};

function load(major, concentration) {
    const acct = JSON.stringify({ active: "x", accounts: { x: { me: concentration ? { major, concentration } : { major } } } });
    const ctx = { console, localStorage: { getItem: () => acct, setItem() { } } };
    ctx.window = ctx;
    vm.createContext(ctx);
    for (const f of DATA) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
    vm.runInContext(majorBlock, ctx);
    vm.runInContext(pure + grab("resetPicks") + grab("removeCourse") + `
;globalThis.__p = { buildPlan, resetPicks, removeCourse, ruleOption, chosenOption, settleChoices, usableOptions, groupDone, isElective, termSequence,
    finishOfOption, passTerm, byId, SWITCH_TERMS, isBridge, statusOf, scheduleSet, groupName, plannedCourses, usedCourses, REQUIREMENTS, LEVELS,
    forMajor, requiredMajor, withCoreqs, MAJOR_NAME, bundles, startStanding, standingNote, parseExtraUnits, termsToStanding, UNITS_PER_LEVEL,
    ruleSet, get CONCENTRATION() { return CONCENTRATION; }, set me(v) { me = v; }, get me() { return me; } };`, ctx);
    return ctx.__p;
}

const choose = P => P.REQUIREMENTS.groups.filter(g => g.kind === "choose" && !P.isElective(g) && !P.groupDone(g));
const choices = P => Object.fromEntries(choose(P).map(g => [g.id, P.chosenOption(g).join("+")]));

function replan(major, start) {
    const P = load(major);
    P.me = { courses: [], standing: "freshman", from: {}, major, plan: { start, cap: 16, summer: false, failed: [] } };
    const terms = [];
    for (let k = 0; k < 12; k++) {
        const me = P.me;
        P.settleChoices(me.plan);
        const r = P.buildPlan(me.plan);
        if (!r.terms.length) break;
        terms.push({ start: me.plan.start, standing: me.standing, choices: choices(P), plain: plainChoices(P) });
        me.courses = [...me.courses, ...r.terms[0].courses];
        me.plan = { ...me.plan, start: (() => { const s = P.termSequence(me.plan.start, 2, false); return s[1].season + " " + s[1].year; })() };
        me.standing = P.LEVELS[Math.min(3, Math.floor((k + 1) / 2))];
    }
    return terms;
}

// The rule with no stored choice: what the advice would be without stickiness.
function plainChoices(P) {
    const saved = P.me.plan.rule;
    P.me.plan.rule = {};
    const out = choices(P);
    P.me.plan.rule = saved;
    return out;
}

const out = { replan: { STAT: replan("STAT", "F 2027"), CS: replan("CS", "F 2027") }, cases: {} };

{   // CS-g23: CSC 4460 and CSC 4461 finish in the same term; CSC 4160 + CSC 4161 a term later.
    const P = load("CS");
    const g = P.REQUIREMENTS.groups.find(x => x.id === "CS-g23");
    const fresh = rule => { P.me = { courses: [], standing: "freshman", from: {}, major: "CS", plan: { start: "F 2027", cap: 16, summer: false, failed: [], rule } }; return P.ruleOption(g).join("+"); };
    out.cases.cs_rule = fresh({});
    out.cases.cs_tie_keeps_previous = fresh({ "CS-g23": "CSC 4461" });
    out.cases.cs_one_term_later_keeps = fresh({ "CS-g23": "CSC 4160+CSC 4161" });
    P.me = { courses: ["CSC 4160"], standing: "senior", from: {}, major: "CS", plan: { start: "F 2027", cap: 16, summer: false, failed: [], rule: { "CS-g23": "CSC 4460" } } };
    out.cases.cs_started_wins = P.ruleOption(g).join("+");
    out.cases.elective_flag = Object.fromEntries(P.REQUIREMENTS.groups.map(x => [x.id, [P.isElective(x), Boolean(x.elective)]]));
}
{   // The single-option rule on STAT-g13's options (seasons that differ) for a freshman from Fall 2027: the group
    // without its count (it needs 3 since fix b), with each option stored as the previous choice, what the rule
    // returns, with the finish terms, so the test can check the two-term threshold.
    const P = load("STAT");
    const g = { ...P.REQUIREMENTS.groups.find(x => x.id === "STAT-g13"), count: undefined };
    const me = rule => ({ courses: [], standing: "freshman", from: {}, major: "STAT", plan: { start: "F 2027", cap: 16, summer: false, failed: [], rule } });
    P.me = me({});
    const pick = P.ruleOption(g).join("+");
    out.cases.switch_terms = P.SWITCH_TERMS;
    out.cases.stat_threshold = g.options.map(o => {
        P.me = me({ "STAT-g13": o.join("+") });
        return { previous: o.join("+"), previous_finish: P.finishOfOption(o), pick, pick_finish: P.finishOfOption(pick.split("+")),
                 result: P.ruleOption(g).join("+") };
    });
}
{   // STAT-g13 as it is, a group that needs 3 of its 10 options (fix b): the rule's set for a freshman from Fall
    // 2027; then, with every 3-option set stored as the previous choice, the set settleChoices stores and the term
    // in which the plan ends with each set (buildPlan, unit cap included); and a student with one, two or three
    // List A courses done.
    const P = load("STAT");
    const g = P.REQUIREMENTS.groups.find(x => x.id === "STAT-g13");
    const me = (rule, courses = []) => ({ courses, standing: "freshman", from: {}, major: "STAT",
                                          plan: { start: "F 2027", cap: 16, summer: false, failed: [], rule } });
    const key = set => set.map(o => o.join("+")).join("|");
    const ends = k => { P.me = me({ "STAT-g13": k }); const r = P.buildPlan(P.me.plan); return r.unscheduled.length ? null : r.terms.at(-1).seq; };
    P.me = me({});
    const pick = key(P.ruleSet(g));
    const sets = [];
    for (let a = 0; a < g.options.length; a++) for (let b = a + 1; b < g.options.length; b++)
        for (let c = b + 1; c < g.options.length; c++) sets.push([g.options[a], g.options[b], g.options[c]]);
    P.me = me({});
    out.cases.stat_set = { pick, pick_end: ends(pick), count: g.count,
        planned: (P.me = me({}), [...P.plannedCourses()].filter(c => g.options.some(o => o.includes(c))).sort()),
        rows: sets.map(s => {
            const previous = key(s), previous_end = ends(previous);
            P.me = me({ "STAT-g13": previous });
            const kept = key(P.ruleSet(g));
            P.settleChoices(P.me.plan);
            return { previous, previous_end, kept, result: P.me.plan.rule["STAT-g13"] };
        }) };
    const done = c => { P.me = me({ "STAT-g13": pick }, c); return { result: key(P.ruleSet(g)), done: P.groupDone(g) }; };
    out.cases.stat_set_started = { one: done(["STAT 5530"]), two: done(["STAT 5530", "STAT 5710"]),
                                   three: done(["STAT 5530", "STAT 5710", "STAT 5740"]) };
}
{   // EE: EE 4465 has only "Consent of instructor." (graph.json prereq_text); our assumption adds senior standing.
    const P = load("EE");
    P.me = { courses: [], standing: "freshman", from: {}, major: "EE", plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
    out.cases.ee_4465_tree = P.byId["EE 4465"].tree;
    const r = P.buildPlan(P.me.plan), at = P.passTerm(r);
    out.cases.ee_plan = { terms: r.terms.map(t => ({ term: t.label, units: t.units, courses: t.courses })), unscheduled: r.unscheduled };
    out.cases.ee_choices = choices(P);
    out.cases.ee_senior = Object.fromEntries(["EE 4461", "EE 4462", "EE 4463", "EE 4464", "EE 4465", "EE 4466"]
        .filter(c => c in at).map(c => [c, r.terms[at[c]].label]));
}
{   // STAT-g8 and STAT-g14 both list STAT 3800.
    const P = load("STAT");
    const g8 = P.REQUIREMENTS.groups.find(x => x.id === "STAT-g8"), g14 = P.REQUIREMENTS.groups.find(x => x.id === "STAT-g14");
    P.me = { courses: [], standing: "freshman", from: {}, major: "STAT", plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
    out.cases.stat_g8 = P.chosenOption(g8).join("+");
    out.cases.stat_g14_usable_new = P.usableOptions(g14).map(o => o.join("+"));
    out.cases.stat_g14_elective = P.isElective(g14);
    P.me = { courses: ["STAT 3800"], standing: "junior", from: {}, major: "STAT", plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
    out.cases.stat_g8_done = P.groupDone(g8);
    out.cases.stat_g14_usable_with_3800 = P.usableOptions(g14).map(o => o.join("+"));
    out.cases.stat_g14_units_done = P.groupDone(g14);
}
{   // Bridge courses: the planner's set, and MATH-g2 "Calculus II" (MATH 1262 or MATH 1263 Bridge Calculus II).
    const P = load("MATH");
    out.bridge = { set: Object.keys(P.byId).filter(P.isBridge).sort() };
    const g2 = P.REQUIREMENTS.groups.find(x => x.id === "MATH-g2");
    P.me = { courses: [], standing: "freshman", from: {}, major: "MATH", plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
    out.bridge.new_choice = P.chosenOption(g2).join("+");
    out.bridge.new_plan_has_1263 = P.scheduleSet().has("MATH 1263");
    P.me = { courses: ["MATH 1261", "MATH 1263"], standing: "freshman", from: {}, major: "MATH", plan: { start: "SP 2028", cap: 16, summer: false, failed: [] } };
    out.bridge.done_group = P.groupDone(g2);
    out.bridge.done_2263_status = P.statusOf("MATH 2263");
    out.bridge.done_plan_has_1262 = P.scheduleSet().has("MATH 1262");
}
{   // Stored picks: a CPE sophomore with courses done; the refresh stores the rule's picks (settleChoices) and the
    // student holds an own pick. Adding a course and refreshing keeps both; removing one clears both.
    const P = load("CPE");
    P.me = { courses: ["CSC 1001", "CSC 1001L", "CSC 2001", "CSC 2001L", "MATH 1261", "MATH 1262"], standing: "sophomore",
             from: {}, major: "CPE", plan: { start: "SP 2027", cap: 16, summer: false, failed: [], choice: { "CPE-g27": "CPE 4460+CPE 4461" } } };
    P.settleChoices(P.me.plan);
    const before = { rule: { ...P.me.plan.rule }, choice: { ...P.me.plan.choice } };
    P.me.courses.push("PHYS 1141");
    P.settleChoices(P.me.plan);
    const added = { rule: { ...P.me.plan.rule }, choice: P.me.plan.choice && { ...P.me.plan.choice } };
    P.removeCourse("MATH 1262");
    const removed = { rule: P.me.plan.rule ?? null, choice: P.me.plan.choice ?? null, courses: [...P.me.courses] };
    P.settleChoices(P.me.plan);
    out.picks = { before, added, removed, after_refresh: { rule: P.me.plan.rule } };
}
// Every major: a freshman's choice in every open choose-one group, for the comparison with the simulation.
out.freshman = {};
for (const major of ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]) {
    const P = load(major);
    P.me = { courses: [], standing: "freshman", from: {}, major, plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
    out.freshman[major] = choices(P);
}
// Concentrations: what the planner loads by default and for each concentration, and a freshman's planned courses.
out.concentrations = {};
for (const major of ["CS", "CPE", "ME"]) {
    const view = P => {
        P.me = { courses: [], standing: "freshman", from: {}, major, plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
        return { concentration: P.CONCENTRATION, degree: P.REQUIREMENTS.degree, ids: P.REQUIREMENTS.groups.map(g => g.id),
                 names: Object.fromEntries(P.REQUIREMENTS.groups.map(g => [g.id, P.groupName(g)])),
                 planned: [...P.plannedCourses()].sort() };
    };
    const P0 = load(major);
    out.concentrations[major] = { default: view(P0), each: {} };
    const programs = vm.runInNewContext(fs.readFileSync(path.join(WEB, "programs_data.js"), "utf8").replace("window.PROGRAMS =", "PROGRAMS ="), {});
    for (const c of programs[major].concentrations) out.concentrations[major].each[c.key] = view(load(major, c.key));
    out.concentrations[major].unknown_key = view(load(major, "no-such-concentration")).concentration;
}
// The planned courses of the subjects scraped in December 2026: the term in which a freshman from Fall 2027
// could finish each (finishOfOption), for the comparison with the simulation's State.finish.
out.new_subjects = {};
for (const major of ["CS", "SE", "CPE", "EE", "ME"]) {
    const P = load(major);
    P.me = { courses: [], standing: "freshman", from: {}, major, plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
    const codes = [...new Set(P.REQUIREMENTS.groups.filter(g => g.kind !== "note" && !P.isElective(g)).flatMap(g => g.options.flat()))]
        .filter(c => ["BIO", "BOT", "COMS", "MCRO", "PHIL", "PSY", "WGQS"].includes(c.split(" ")[0])).sort();
    out.new_subjects[major] = Object.fromEntries(codes.map(c => [c, P.finishOfOption([c])]));
}
// Either/or prerequisites: for a freshman from Fall 2027 in every major and concentration, the courses
// usedCourses takes from each scheduled course's tree, and the scheduled set (tests/test_web_planner.py compares
// them with the simulation's State.used).
out.used = {};
for (const major of ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]) {
    const programs = vm.runInNewContext(fs.readFileSync(path.join(WEB, "programs_data.js"), "utf8").replace("window.PROGRAMS =", "PROGRAMS ="), {});
    for (const conc of [null, ...(programs[major].concentrations || []).map(c => c.key)]) {
        const P = load(major, conc || undefined);
        P.me = { courses: [], standing: "freshman", from: {}, major, plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
        const sched = [...P.scheduleSet()].sort();
        out.used[major + (conc ? "/" + conc : "")] = { schedule: sched, used: Object.fromEntries(sched.filter(c => P.byId[c] && P.byId[c].tree)
            .map(c => [c, [...P.usedCourses(P.byId[c].tree)].sort()])) };
    }
}
// "<Name> major" prerequisites: for every major, the planner's tree of each course whose catalog tree has a major
// leaf (tests/test_major_rule.py compares them with choice.for_major), and the major name it used.
out.major_rule = {};
const hasMajorLeaf = (P, t) => t.leaf ? P.requiredMajor(t) !== null : t.args.some(a => hasMajorLeaf(P, a));
for (const major of ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]) {
    const P = load(major);
    const trees = {};
    for (const [c, n] of Object.entries(P.byId)) if (n.shownTree && hasMajorLeaf(P, n.shownTree)) trees[c] = n.tree;
    out.major_rule[major] = { name: P.MAJOR_NAME, trees };
}
// "Concurrent:" bundles of each freshman's schedule set (tests/test_concurrent.py applies choice.bundles to the
// same set), and of a set holding EE 4461, EE 4463 and EE 4465.
out.bundles = {};
for (const major of ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]) {
    const programs = vm.runInNewContext(fs.readFileSync(path.join(WEB, "programs_data.js"), "utf8").replace("window.PROGRAMS =", "PROGRAMS ="), {});
    for (const conc of [null, ...(programs[major].concentrations || []).map(c => c.key)]) {
        const P = load(major, conc || undefined);
        P.me = { courses: [], standing: "freshman", from: {}, major, plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
        const sched = P.scheduleSet();
        out.bundles[major + (conc ? "/" + conc : "")] = { schedule: [...sched], bundles: P.bundles(sched) };
    }
}
out.bundles_ee = load("EE").bundles(new Set(["EE 4465", "EE 4463", "MATH 1261", "EE 4461"]));
// Corequisites (withCoreqs): ME 1148 and IME 1143 are corequisites of each other.
{
    const P = load("ME");
    const pending = [["ME 1148"], ["IME 1143"], ["MATH 1261"]];
    const run = (ok, have) => { const r = P.withCoreqs(pending[0], pending, ok, new Set(have), 0); return r && r.flat(); };
    out.coreq = {
        both: run(() => true, []),
        partner_not_ready: run(g => !g.includes("IME 1143"), []),
        partner_attempted: run(() => true, ["IME 1143"]),
        // An ME freshman with a 6-unit cap: a term with 2 units left has room for ME 1148 (2 units) alone but not
        // for the pair (4 units), so both wait. Each term: courses, units, and whether ME 1148 could have gone.
        tight: (() => {
            P.me = { courses: [], standing: "freshman", from: {}, major: "ME", plan: { start: "F 2027", cap: 6, summer: false, failed: [] } };
            const r = P.buildPlan({ start: "F 2027", cap: 6, summer: false });
            return r.terms.map(t => ({ season: t.season, courses: t.courses, units: t.units }));
        })(),
    };
}
// Class standing from units (startStanding): the rule on hand-made students, the "Planning as:" line, the units box's
// validation, and for every major the finish term of each scheduled course whose tree has a standing leaf, for a
// freshman from Fall 2027 with 0, 15, 30 and 45 other units (tests/test_web_planner.py compares them with the
// simulation's State.finish started from the same level and earned units).
{
    const P = load("CS");
    const SAMPLE = ["CSC 1001", "CSC 1001L", "CSC 2001", "CSC 2001L", "MATH 1261", "MATH 1262"];
    const st = (standing, extraUnits, courses = []) => P.startStanding({ courses, standing, extraUnits });
    const cases = {};
    for (const e of [0, 29, 30, 59, 60, 89, 90, 200]) cases[`freshman+${e}`] = st("freshman", e);
    cases["absent"] = P.startStanding({ courses: [], standing: "freshman" });
    cases["sophomore+10"] = st("sophomore", 10);
    cases["sophomore+45"] = st("sophomore", 45);
    cases["senior+0"] = st("senior", 0);
    cases["graduate+200"] = st("graduate", 200);
    cases["sample+0"] = st("sophomore", 0, SAMPLE);
    cases["sample+14"] = st("sophomore", 14, SAMPLE);
    cases["sample+44"] = st("sophomore", 44, SAMPLE);
    cases["sample_freshman+0"] = st("freshman", 0, SAMPLE);
    const notes = Object.fromEntries(Object.entries(cases).map(([k, v]) => [k, P.standingNote(v)]));
    const parse = Object.fromEntries(["", " ", "0", "45", " 45 ", "200", "201", "-5", "12.5", "abc", "1e2", "1000", "4 5"]
        .map(v => [v, P.parseExtraUnits(v)]));
    P.me = { courses: [], standing: "freshman", extraUnits: 45, from: {}, major: "CS", plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
    const terms = Object.fromEntries(["sophomore", "junior", "senior"].map(l => [l, P.termsToStanding(l)]));
    out.standing = { cases, notes, parse, terms45: terms, units_per_level: P.UNITS_PER_LEVEL, finish: {} };
    const hasStanding = t => t.leaf ? t.leaf === "STANDING" : t.args.some(hasStanding);
    for (const major of ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]) {
        const Q = load(major);
        out.standing.finish[major] = {};
        for (const e of [0, 15, 30, 45]) {
            Q.me = { courses: [], standing: "freshman", extraUnits: e, from: {}, major, plan: { start: "F 2027", cap: 16, summer: false, failed: [] } };
            const codes = [...Q.scheduleSet()].filter(c => Q.byId[c] && Q.byId[c].tree && hasStanding(Q.byId[c].tree)).sort();
            const s = Q.startStanding();
            out.standing.finish[major][e] = { level: s.level, earned: s.earned,
                finish: Object.fromEntries(codes.map(c => [c, Q.finishOfOption([c])])) };
        }
    }
}
console.log(JSON.stringify(out));
