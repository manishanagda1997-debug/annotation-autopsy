// Pure Service_List helpers of the settings page. No chrome.* call and no DOM access.
//
// The fingerprint equals service_list_sha256 of src/annotation_autopsy/watch/observations.py: the SHA-256 of the
// canonical JSON of the entries (keys sorted, separators "," and ":", no spaces). Entries only ever hold ASCII
// (the domain check below enforces it), so the JavaScript and Python serialisations are identical.

const DOMAIN = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/; // ServiceEntry.domain
const MAX_DOMAIN_LENGTH = 64; // the service identifier is the domain and must fit the 64-character Code type

// Accepts one exact domain. A wildcard, scheme, path, query, port, address or trailing dot is refused.
export function checkDomain(raw) {
  if (typeof raw !== "string") {
    return { ok: false };
  }
  const folded = raw.trim().replace(/[A-Z]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 32));
  if (folded.length > MAX_DOMAIN_LENGTH || !DOMAIN.test(folded)) {
    return { ok: false };
  }
  const lastLabel = folded.slice(folded.lastIndexOf(".") + 1);
  if (/^[0-9]+$/.test(lastLabel)) {
    return { ok: false }; // an IP address, not a domain
  }
  return { ok: true, domain: folded };
}

export function originPattern(domain) {
  return `https://${domain}/*`;
}

export function canonicalJson(value) {
  if (Array.isArray(value)) {
    return `[${value.map(canonicalJson).join(",")}]`;
  }
  if (value !== null && typeof value === "object") {
    return `{${Object.keys(value)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value);
}

export async function fingerprint(entries) {
  const bytes = new TextEncoder().encode(canonicalJson(entries));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

// list-1, list-2, ...: matches the Code type, and every change gives a new value.
export function nextVersion(current) {
  const found = typeof current === "string" ? /^list-(\d+)$/.exec(current) : null;
  return `list-${found ? Number(found[1]) + 1 : 1}`;
}

export function makeEntry(domain, disclosedAt) {
  return { service_id: domain, domain, disclosed_at: disclosedAt };
}

// Builds the stored list for a set of entries. The version is new on every call.
export async function buildList(entries, previousVersion) {
  return {
    list_version: nextVersion(previousVersion),
    list_sha256: await fingerprint(entries),
    entries,
  };
}
