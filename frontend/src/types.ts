export type Profile = "us" | "eu";
export type Choice = "remove" | "keep";

/** Offsets are Unicode code points, matching the Python server. */
export interface Range {
  start: number;
  end: number;
}

export interface Finding extends Range {
  id: string;
  category: string;
  needs_review: boolean;
  reason: string;
}

export interface AddedSpan extends Range {
  category: string;
}

export interface Analysis {
  text: string;
  chars: string[];
  profile: Profile;
  findings: Finding[];
  output: string;
  label: string;
}

export type Decisions = Record<string, Choice>;
