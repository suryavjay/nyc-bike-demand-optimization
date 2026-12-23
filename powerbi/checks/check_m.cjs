// Optional Microsoft Power Query syntax check. See the Power BI README.
const fs = require("node:fs");
const path = require("node:path");
const parser = require("@microsoft/powerquery-parser");
const root = path.join(__dirname, "..", "BikeShare.SemanticModel", "definition");
const read = file => fs.readFileSync(path.join(root, file), "utf8").replaceAll("\r\n", "\n");
const sources = { DataFolder: read("expressions.tmdl").split(" = ")[1].split("\n")[0] };
for (const entry of fs.readdirSync(path.join(root, "tables"))) {
    if (entry.endsWith(".tmdl")) {
        sources[entry] = read(path.join("tables", entry)).split("source =\n")[1].trim();
    }
}
(async function check() {
    for (const [label, m] of Object.entries(sources)) {
        const result = await parser.TaskUtils.tryLexParse(parser.DefaultSettings, m);
        if (parser.TaskUtils.isError(result)) {
            throw new Error(label + " • " + result.error.message);
        }
    }
    console.log("Microsoft Power Query • " + Object.keys(sources).length + " M expressions parsed.");
})().catch(error => { console.error(error); process.exitCode = 1; });
