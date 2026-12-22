/**
 * Reader for identification verdict files (mrdb-identify --json; schema web/src/data/schemas/identify-verdict.schema.json).
 * The identification job page supplies the server response and the release manifest for validation.
 * Terms: GLOSSARY.md. A function hint is a hypothesis, never an evidence level (docs/adr/0001).
 */
import type { VerdictFile } from "../data/identifyTypes";
import schema from "../data/schemas/identify-verdict.schema.json";

/** The release and database the site serves (data/current.json, build_info source_db). */
export interface ServedRelease {
  readonly dataset_release: string;
  readonly sha256: string;
}

export const FORMAT = "microrhododb-identify-verdicts";
/** Schema versions this reader accepts; 1.1.0 adds the optional `bundle` field, so a 1.0.0 file is also valid 1.1.0. */
export const SCHEMA_VERSIONS: readonly string[] = ["1.0.0", "1.1.0", "1.2.0", "1.3.0"];
export const SCHEMA_VERSION = SCHEMA_VERSIONS[SCHEMA_VERSIONS.length - 1];

export type RefusalKind = "not_json" | "not_a_verdict_file" | "schema_version" | "other_release" | "other_database"
  | "invalid";
export type ParseResult = { ok: true; file: VerdictFile } | { ok: false; kind: RefusalKind; reason: string };

const refuse = (kind: RefusalKind, reason: string): ParseResult => ({ ok: false, kind, reason });
const isObject = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null && !Array.isArray(x);
const RERUN = "Run mrdb-identify --json again with the release this site uses for identification.";

type Node = Record<string, unknown>;
const DEFS = (schema as unknown as { $defs: Record<string, Node> }).$defs;

/**
 * First violation of `node` by `x`, as "path: problem", or null. Covers the JSON Schema subset the verdict schema
 * uses ($ref, anyOf, const, enum, type, pattern, minLength, minimum, maximum, required, additionalProperties: false,
 * properties, minItems, maxItems, prefixItems, items), so the reader checks the contract the Python writer uses.
 */
function violation(x: unknown, node: Node, path: string): string | null {
  if (typeof node.$ref === "string") return violation(x, DEFS[node.$ref.split("/").pop() as string], path);
  if (Array.isArray(node.anyOf)) {
    return (node.anyOf as Node[]).some((n) => violation(x, n, path) === null) ? null : `${path}: unexpected value ${JSON.stringify(x)}`;
  }
  if ("const" in node && x !== node.const) return `${path}: must be ${JSON.stringify(node.const)}`;
  if (Array.isArray(node.enum) && !node.enum.includes(x)) return `${path}: unexpected value ${JSON.stringify(x)}`;
  if (node.if && violation(x, node.if as Node, path) === null) {
    const issue = violation(x, node.then as Node, path);
    if (issue) return issue;
  }
  switch (node.type ?? (node.required || node.properties ? "object" : undefined)) {
    case "null": return x === null ? null : `${path}: must be null`;
    case "boolean": return typeof x === "boolean" ? null : `${path}: must be true or false`;
    case "integer":
    case "number":
      if (typeof x !== "number" || !Number.isFinite(x)) return `${path}: must be a number`;
      if (node.type === "integer" && !Number.isInteger(x)) return `${path}: must be an integer`;
      if (typeof node.exclusiveMinimum === "number" && x <= node.exclusiveMinimum) return `${path}: too small`;
      if (typeof node.minimum === "number" && x < node.minimum) return `${path}: below ${node.minimum}`;
      if (typeof node.maximum === "number" && x > node.maximum) return `${path}: above ${node.maximum}`;
      return null;
    case "string":
      if (typeof x !== "string") return `${path}: must be a string`;
      if (typeof node.minLength === "number" && x.length < node.minLength) return `${path}: must not be empty`;
      if (typeof node.pattern === "string" && !new RegExp(node.pattern, "u").test(x)) return `${path}: unexpected value ${JSON.stringify(x)}`;
      return null;
    case "array": {
      if (!Array.isArray(x)) return `${path}: must be a list`;
      if (typeof node.minItems === "number" && x.length < node.minItems) return `${path}: too few items`;
      if (typeof node.maxItems === "number" && x.length > node.maxItems) return `${path}: too many items`;
      const prefix = node.prefixItems as Node[] | undefined;
      for (let i = 0; i < x.length; i++) {
        const item = prefix?.[i] ?? node.items as Node | undefined;
        const v = item && violation(x[i], item, `${path}[${i}]`);
        if (v) return v;
      }
      return null;
    }
    case "object": {
      if (!isObject(x)) return `${path}: must be an object`;
      const props = (node.properties ?? {}) as Record<string, Node>;
      for (const k of (node.required ?? []) as string[]) if (!(k in x)) return `${path}.${k}: missing`;
      for (const k of Object.keys(x)) {
        if (!(k in props)) {
          if (node.additionalProperties === false) return `${path}.${k}: unexpected field`;
          continue;
        }
        const v = violation(x[k], props[k], `${path}.${k}`);
        if (v) return v;
      }
      return null;
    }
  }
  return null;
}

export function parseVerdictFile(text: string, served: ServedRelease): ParseResult {
  let d: unknown;
  try {
    d = JSON.parse(text);
  } catch {
    return refuse("not_json", "This file is not JSON. Choose the file written by mrdb-identify --json (not the TSV).");
  }
  if (!isObject(d) || d.format !== FORMAT) {
    return refuse("not_a_verdict_file", "This JSON file is not a MicroRhodoDB verdict file (written by mrdb-identify --json).");
  }
  if (!SCHEMA_VERSIONS.includes(d.schema_version as string)) {
    return refuse("schema_version", `This verdict file uses schema ${String(d.schema_version)}; this site reads schema ` +
      `${SCHEMA_VERSIONS.join(" and ")}.`);
  }
  if (d.dataset_release !== served.dataset_release) {
    return refuse("other_release", `This file was made against MicroRhodoDB v${String(d.dataset_release)}; identification on this site uses ` +
      `v${served.dataset_release}, so its record and clade links would not match. ${RERUN}`);
  }
  if (d.database_sha256 !== served.sha256) {
    return refuse("other_database", `This file names release v${served.dataset_release} but a different database ` +
      `(SHA-256 ${String(d.database_sha256).slice(0, 12)}...; identification on this site uses ${served.sha256.slice(0, 12)}...). ${RERUN}`);
  }
  const v = violation(d, DEFS.VerdictFile, "file");
  if (v) return refuse("invalid", `This verdict file does not match schema ${SCHEMA_VERSION} (${v.replace(/^file\./, "")}).`);
  return { ok: true, file: d as unknown as VerdictFile };
}
