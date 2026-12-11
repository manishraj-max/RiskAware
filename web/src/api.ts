export type Action = "approve" | "hold" | "reject";

export interface Decision {
  id: number;
  message_id: string;
  created_at: string;
  request: { supplier: string | { name: string }; amount: number; clues?: Clues };
  belief: Record<string, number>;
  expected_costs: Record<Action, number>;
  action: Action;
  status: "final" | "pending" | "reviewed";
  review_action: Action | null;
  reviewed_by: string | null;
  assumptions_version: string;
  extraction: { clues: Clues; urgency_quote: string | null; problems: string[] } | null;
}

export type Clues = Record<string, boolean | null>;

export async function call<T>(key: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "X-API-Key": key, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(
      Array.isArray(detail)
        ? detail.map((d) => `${d.field}: ${d.problem}`).join("; ")
        : detail ?? `request failed (${response.status})`,
    );
  }
  return data as T;
}
