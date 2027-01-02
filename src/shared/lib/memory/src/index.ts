/** What lies in an agent's memory, for those who keep it and those who list it. */

export {
  descriptionOf, FIXED_DOMAINS, isFixed, isName, noSuchDomain, whyCommon, type DescribedDomain, type Description, type Domain, type Field,
} from "./domains.ts";
export { linksIn, type Links } from "./links.ts";
export { contentOf, HIDING, RELATIONS, type Content, type FieldValue, type Note, type Relation, type Relations } from "./notes.ts";
export { flawOf, memoryOf, type Signed } from "./signed.ts";
