// Every text on screen has a Polish translation with the same placeholders, and no text skips t().
import { existsSync, globSync, readFileSync } from "node:fs";
import ts from "typescript";
import { labels, templates, texts } from "../lib/pl.ts";

const problems = [];
const used = new Set();
const letters = /[A-Za-z]{2}/;
const names = (text) => [...new Set([...text.matchAll(/\{(\w+)\}/g)].map((match) => match[1]))].sort().join();
const SILENT = new Set(["className", "d", "viewBox", "pattern", "style", "href", "id", "name", "type", "rel", "accept", "value"]);

function known(text, where) {
  used.add(text);
  const polish = texts[text] ?? labels[text];
  if (!polish) return problems.push(`${where}: no Polish text for ${JSON.stringify(text)}`);
  for (const form of [polish].flat())
    if (names(form) !== names(text)) problems.push(`${where}: other placeholders in ${JSON.stringify(form)}`);
}

for (const file of globSync("{app,components,lib}/**/*.{ts,tsx}").filter((name) => !name.includes(".test.")).sort()) {
  if (file.endsWith("lib/pl.ts") || file.endsWith("route.ts")) continue;
  const source = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true);
  const at = (node) => `${file}:${source.getLineAndCharacterOfPosition(node.getStart()).line + 1}`;
  const ignored = (line) => /i18n-ignore/.test(source.text.split("\n")[line] ?? "");
  const visit = (node) => {
    if (ts.isCallExpression(node)) {
      const called = node.expression.getText();
      if (called === "t" || called === "msg" || called === "t.n") {
        const key = node.arguments[called === "t.n" ? 2 : 0];
        if (ts.isStringLiteralLike(key)) known(key.text, at(node));
        if (called === "t.n" && !Array.isArray(texts[key.text])) problems.push(`${at(node)}: needs three Polish forms`);
        node.arguments.slice(called === "t.n" ? 3 : ts.isStringLiteralLike(key) ? 1 : 0).forEach(visit);
        return;
      }
    }
    if (ts.isJsxElement(node) && ["code", "pre"].includes(node.openingElement.tagName.getText())) return;
    if (ts.isFunctionDeclaration(node) && ignored(source.getLineAndCharacterOfPosition(node.getStart()).line - 1)) return;
    if (ts.isImportDeclaration(node) || ts.isTypeNode(node) || (ts.isJsxAttribute(node) && node.initializer && ts.isStringLiteral(node.initializer) && SILENT.has(node.name.getText()))) return;
    if (ts.isJsxText(node) && letters.test(node.text.replace(/AgentReady|CSV|UTC|VAT|PLN/g, ""))) problems.push(`${at(node)}: text without t(): ${node.text.trim()}`);
    if ((ts.isStringLiteralLike(node) || ts.isTemplateHead(node)) && /^\s*[A-Z][a-z]+( [a-zA-Z(]|…$|:|$)/.test(node.text)
      && !ts.isElementAccessExpression(node.parent) && !ignored(source.getLineAndCharacterOfPosition(node.getStart()).line))
      problems.push(`${at(node)}: text without t(): ${JSON.stringify(node.text)}`);
    ts.forEachChild(node, visit);
  };
  visit(source);
}

// Messages the gateway writes. The folder is absent in the console image.
if (existsSync("../gateway/src")) {
  const python = globSync("../gateway/src/**/*.py").map((file) => readFileSync(file, "utf8")).join("\n");
  for (const [, parts] of python.matchAll(/(?:Problem|UpstreamError)\(\s*\d+,\s*"\w+",\s*((?:"[^"]*"\s*)+)\)/g))
    known([...parts.matchAll(/"([^"]*)"/g)].map((match) => match[1]).join(""), "gateway");
  for (const [, message] of python.matchAll(/^ {4}"\w+": \(\d{3}, "([^"]+)"\),$/gm)) known(message, "gateway");
  const loose = (text) => text.replace(/"\s*f?"/g, "").replace(/\{[^{}]*\}/g, "{}");
  const flat = loose(python);
  for (const [english, polish] of Object.entries(templates)) {
    if (!flat.includes(loose(english))) problems.push(`gateway: this sentence is gone: ${english}`);
    if (names(english) !== names(polish)) problems.push(`gateway: other placeholders in ${polish}`);
  }
}
for (const text of Object.keys(texts)) if (!used.has(text)) problems.push(`lib/pl.ts: not used: ${JSON.stringify(text)}`);

if (problems.length) {
  console.error(problems.join("\n"));
  process.exitCode = 1;
} else console.log(`OK: ${used.size} texts in English and Polish`);
