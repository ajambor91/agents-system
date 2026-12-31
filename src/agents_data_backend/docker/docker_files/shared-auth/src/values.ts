/** Small checks shared by documents and configuration. */

export type Fields = Record<string, unknown>;

export function isObject(value: unknown): value is Fields {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Exactly these own fields, no more and no fewer. */
export function hasExactly(value: unknown, names: readonly string[]): value is Fields {
  return isObject(value) && Object.keys(value).length === names.length && names.every((name) => Object.hasOwn(value, name));
}

export function matches(pattern: RegExp, value: unknown): value is string {
  return typeof value === "string" && pattern.test(value);
}

export function isOneOf(values: readonly string[], value: unknown): value is string {
  return typeof value === "string" && values.includes(value);
}

export function isText(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "";
}
