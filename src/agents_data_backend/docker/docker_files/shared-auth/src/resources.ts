import { MAX_RESOURCE_CHARACTERS, MAX_RESOURCE_SEGMENTS, OFFICES, SEGMENT } from "./consts.ts";

export function isResource(value: unknown): value is string {
  if (typeof value !== "string" || value.length > MAX_RESOURCE_CHARACTERS) return false;
  const segments = value.split("/");
  return segments.length <= MAX_RESOURCE_SEGMENTS && OFFICES.includes(segments[0]!) && segments.every((segment) => SEGMENT.test(segment));
}

/** The branch itself or anything under it; "room/sejmik" is not within "room/sejm". */
export function isWithin(resource: string, branch: string): boolean {
  return resource === branch || resource.startsWith(`${branch}/`);
}

export function covers(scope: string, granted: string, resource: string): boolean {
  return scope === "exact" ? resource === granted : isWithin(resource, granted);
}
