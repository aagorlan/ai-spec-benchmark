// Recompute file sizes without running the archived applications.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const encoder = require("js-tiktoken").getEncoding("o200k_base");
const root = path.resolve(__dirname, "..");
const load = name => fs.readFileSync(path.join(root, name), "utf8").trimEnd().split("\n");
const files = load("results/solutions.sha256").map(line => line.split("  ")[1]);
const [header, ...lines] = load("results/results.csv");
const cache = new Map();
const tasks = new Set(["TASK.md", "CHANGE.md", "NEXT.md", "FOUR.md"]);
for (const line of lines) {
  // All fields in this dataset are plain identifiers or decimal numbers.
  const values = line.split(",");
  const row = Object.fromEntries(header.split(",").map((key,i) => [key, values[i]]));
  const prefix = 'solutions/' + row.run + '/v' + row.stage + '/';
  const sizes = {app_tokens: 0, test_tokens: 0, doc_tokens: 0};
  for (const file of files.filter(f => f.startsWith(prefix))) {
    const name = file.slice(prefix.length);
    if (tasks.has(name) || !/\.(py|md)$/.test(name)) continue;
    const type = name.endsWith(".md") ? "doc_tokens" :
                 name.includes("test") ? "test_tokens" : "app_tokens";
    const text = fs.readFileSync(path.join(root,file), "utf8");
    if (!cache.has(text)) cache.set(text,encoder.encode(text).length);
    sizes[type] += cache.get(text);
  }
  for (const [field,count] of Object.entries(sizes)) {
    assert.equal(count,Number(row[field]), prefix + field);
  }
}
assert.equal(lines.length,48);
console.log("Verified file tokens in all 48 submissions");
