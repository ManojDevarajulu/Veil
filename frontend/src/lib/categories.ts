import type { Profile } from "../types.ts";

/** Category -> display name and colour family (see the hue tokens in styles.css). */
export const CATEGORIES: Record<string, [label: string, family: string]> = {
  NAME: ["Name", "person"],
  LOCATION: ["Location", "place"],
  ORGANIZATION: ["Organisation", "place"],
  DATE: ["Date", "time"],
  DOB: ["Birth date", "time"],
  AGE: ["Age", "time"],
  PHONE: ["Phone", "contact"],
  FAX: ["Fax", "contact"],
  EMAIL: ["Email", "contact"],
  SSN: ["SSN", "number"],
  MRN: ["MRN", "number"],
  HEALTH_PLAN_ID: ["Health plan ID", "number"],
  ACCOUNT: ["Account", "number"],
  LICENSE: ["Licence", "number"],
  VEHICLE: ["Vehicle", "number"],
  DEVICE: ["Device", "number"],
  URL: ["URL", "contact"],
  IP: ["IP address", "contact"],
  BIOMETRIC: ["Biometric", "number"],
  POSTCODE: ["Postcode", "place"],
  OTHER_ID: ["Other ID", "number"],
  OCCUPATION: ["Occupation", "person"],
  SENSITIVE_TRAIT: ["Sensitive trait", "person"],
};

export const categoryLabel = (c: string) => CATEGORIES[c]?.[0] ?? c;
export const categoryFamily = (c: string) => CATEGORIES[c]?.[1] ?? "number";

/** Occupation and sensitive traits are highlighted but stay in the text under the US rules. */
export const staysUnderRules = (category: string, profile: Profile) =>
  profile === "us" && (category === "OCCUPATION" || category === "SENSITIVE_TRAIT");
