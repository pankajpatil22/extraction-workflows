export type RecordItem = {
  id: string;
  kind: string;
  organization_id: string;
  project_id: string;
  report_id: string;
  key: string;
  version: number;
  status: string;
  data: Record<string, any>;
  created_at: string;
};
export type Catalog = Record<string, RecordItem[]>;
let bearer = sessionStorage.getItem("fliptype-token") || "";
export function setToken(value: string) {
  bearer = value;
  if (value) sessionStorage.setItem("fliptype-token", value);
  else sessionStorage.removeItem("fliptype-token");
}
export function authHeaders(): Record<string, string> {
  return bearer ? { Authorization: `Bearer ${bearer}` } : {};
}
export async function request<T = any>(
  path: string,
  method = "GET",
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  const response = await fetch("/api/v1" + path, {
    method,
    headers: {
      ...authHeaders(),
      ...(body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...headers,
    },
    body:
      body === undefined
        ? undefined
        : body instanceof FormData
          ? body
          : JSON.stringify(body),
  });
  if (!response.ok) {
    let error;
    try {
      error = await response.json();
    } catch {
      error = { detail: response.statusText };
    }
    throw new Error(
      typeof error.detail === "string"
        ? error.detail
        : JSON.stringify(error.detail || error),
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
export async function artifact(path: string) {
  const response = await fetch("/api/v1" + path, { headers: authHeaders() });
  if (!response.ok) throw new Error("Cannot load authorized artifact");
  return URL.createObjectURL(await response.blob());
}
export const pretty = (value: unknown) => JSON.stringify(value, null, 2);
export function latest(records: RecordItem[] = []) {
  const groups = new Map<string, RecordItem>();
  for (const record of records) {
    const key = record.organization_id + ":" + record.key;
    const old = groups.get(key);
    if (!old || old.version < record.version) groups.set(key, record);
  }
  return [...groups.values()];
}
export function canEdit(role: string) {
  return role === "platform_admin";
}
