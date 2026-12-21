// Runs web/index.html's own polyLabel and polyGrade (the label by reported grades) in a Node sandbox on
// web/polyratings_data.js and prints JSON for tests/test_polyratings.py:
//   courses: every course in the data file -> the label and shrunk mean the planner computes;
//   labels:  polyLabel on each value given as a JSON list in argv[2] (boundary checks), with the file's grade_labels.
//   node tests/poly_labels_check.mjs '[3.59, 3.3]'
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const html = fs.readFileSync(path.join(ROOT, "web/index.html"), "utf8");
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).find(s => /\bfunction polyGrade\(/.test(s));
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
vm.runInContext(fs.readFileSync(path.join(ROOT, "web/polyratings_data.js"), "utf8"), ctx);
vm.runInContext(grab("polyLabel") + grab("polyGrade") + ";globalThis.__p = { polyLabel, polyGrade };", ctx);
const { polyLabel, polyGrade } = ctx.__p, data = ctx.POLYRATINGS;
const courses = Object.fromEntries(Object.entries(data.courses).map(([c, p]) => {
    const g = polyGrade(p, data);
    return [c, { label: g.label, shrunk: g.shrunk, n: g.n }];
}));
const values = JSON.parse(process.argv[2] || "[]");
console.log(JSON.stringify({ courses, labels: values.map(v => polyLabel(v, data.grade_labels)) }));
