// Spec 231 test runner: like contract_runner_110.mjs, but the fake form reads any error shape (a list under any key, the field
// under `field` or `loc`, the text under `message` or `msg`) and can place the shown message at the field, with its own fixed
// text, at the form only, at another field, or not at all. It prints [{name, result, fed}] as JSON; `fed` is what the engine fed.
// Usage: node contract_runner_231.mjs <engine.ts> <contract dir> '<options json>'
import { pathToFileURL } from "node:url";

const [engine, dir, optionsJson] = process.argv.slice(2);
const o = {
  titleMax: 200,
  titleRequired: true,
  statuses: ["open", "done"],
  placement: "field", // field | form | other | none
  fixedText: null, // shown at the field instead of the provider's message
  unlisted: "Something went wrong. Please try again.",
  ...JSON.parse(optionsJson || "{}"),
};

const mod = await import(pathToFileURL(engine).href);
let fed = [];

const adapter = {
  base: () => ({ title: "x", status: "open" }),
  validate: (endpoint, body) => {
    const errors = {};
    if (typeof body.title === "string" && body.title.length > o.titleMax) errors.title = "Title too long";
    if (o.titleRequired && (body.title === undefined || body.title === "")) errors.title = "Title is required";
    if (body.status !== undefined && !o.statuses.includes(body.status)) errors.status = "Unknown status";
    return errors;
  },
  showResponse: async (endpoint, response) => {
    fed.push(response);
    const body = response.body;
    let items = [];
    if (body && typeof body === "object") {
      const list = Object.values(body).find((v) => Array.isArray(v));
      items = list ?? [body];
    }
    const e = items.find((i) => i && typeof i === "object" && (i.field !== undefined || i.loc !== undefined));
    if (!e) return { fields: o.unlistedAtField ? { title: o.unlisted } : {}, form: o.unlisted };
    const field = e.field ?? e.loc;
    const message = e.message ?? e.msg;
    if (o.placement === "form") return { fields: {}, form: message };
    if (o.placement === "other") return { fields: { elsewhere: message }, form: "" };
    if (o.placement === "none") return { fields: {}, form: "" };
    return { fields: { [field]: o.fixedText ?? message } };
  },
};

const out = [];
for (const c of mod.contractCases(dir)) {
  fed = [];
  out.push({ name: c.name, result: await c.run(adapter), fed });
}
console.log(JSON.stringify(out));
