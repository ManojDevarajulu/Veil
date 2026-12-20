import type { AddedSpan, Decisions, Finding, Profile } from "./types.ts";

export interface RedactReply {
  findings: Finding[];
  output: string;
  label: string;
}

export interface ExportReply {
  output: string;
  label: string;
}

export class ApiError extends Error {}

function message(status: number): string {
  if (status === 422) return "The server rejected the request. The note may be over 100,000 characters.";
  if (status === 409) return "Decide every review item before exporting.";
  return "The local server failed. If the model was never downloaded, run python -m veil.model download once, then restart.";
}

async function post<T>(path: string, body: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Could not reach the local server. Check that it is still running, then retry.");
  }
  if (!res.ok) throw new ApiError(message(res.status));
  try {
    return (await res.json()) as T;
  } catch {
    throw new ApiError("The local server sent an unreadable reply. Retry.");
  }
}

export const redact = (text: string, profile: Profile) => post<RedactReply>("/api/redact", { text, profile });

export const exportNote = (text: string, profile: Profile, decisions: Decisions, added: AddedSpan[]) =>
  post<ExportReply>("/api/export", { text, profile, decisions, added });

export type Health = "checking" | "ready" | "no-model" | "unreachable";

export async function health(): Promise<Health> {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) return "unreachable";
    const data = (await res.json()) as { detectors?: { model?: unknown } };
    return data.detectors?.model === true ? "ready" : "no-model";
  } catch {
    return "unreachable";
  }
}
