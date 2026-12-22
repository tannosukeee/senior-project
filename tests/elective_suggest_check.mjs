// Runs web/index.html's own likeProfile and likeSuggestions ("Electives like your courses") in a Node sandbox on
// web/elective_similarity_data.js and prints JSON for tests/test_elective_suggest.py. Input (argv[2], JSON): a list
// of { major, conc, courses }; for each, the profile, the unknown courses and the suggestions with the planner's
// exclusions minus the planned courses (taken, core): the pure part of likeInner.
//   node tests/elective_suggest_check.mjs '[{"major": "CS", "conc": null, "courses": ["DATA 3301"]}]'
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const html = fs.readFileSync(path.join(ROOT, "web/index.html"), "utf8");
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).find(s => /\bfunction likeSuggestions\(/.test(s));
const grab = name => {
    const i = script.search(new RegExp(`\\bfunction ${name}\\(`));
    if (i < 0) throw new Error("no function " + name);
    let d = 0;
    for (let k = script.indexOf("{", i); k < script.length; k++) {
        if (script[k] === "{") d++;
        else if (script[k] === "}" && --d === 0) return script.slice(i, k + 1);
    }
};
const ctx = {};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ROOT, "web/elective_similarity_data.js"), "utf8"), ctx);
vm.runInContext(["codeOrder", "likeProfile", "likeSuggestions"].map(grab).join("\n")
    + ";globalThis.__p = { likeProfile, likeSuggestions };", ctx);
const { likeProfile, likeSuggestions } = ctx.__p, data = ctx.ELECTIVE_SIMILARITY;
const cases = JSON.parse(process.argv[2] || "[]");
console.log(JSON.stringify(cases.map(c => {
    const p = likeProfile(data, c.major, c.conc, c.courses);
    const exclude = new Set([...c.courses, ...(data.core[c.major] || [])]);
    return { ...p, suggestions: likeSuggestions(data, p.profile, data.pool[c.major] || [], exclude) };
})));
