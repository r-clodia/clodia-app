//! The front door's route table (clodia-platform#755), first match wins.
//!
//! It reproduces today's `webui` vite proxy (`web/vite.config.ts`) plus the
//! nginx `ingress` (`clodia-platform/docker/ingress/nginx.conf`): same paths,
//! same targets, same `htmlBypass`. A pure function, so every row is a test.

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Target {
    /// Rule 1: Host is not this front door (DNS-rebinding guard) → 421.
    Misdirected,
    /// Rule 2: the launch handshake.
    Launch,
    /// Rule 2: any other `/__clodia/*`.
    NotFound,
    /// Rules 3–4: the gateway, with the upstream path to use.
    Gateway { path: String },
    /// Rule 5: the gateway's `/tools` API (UI-token rule applies).
    Tools,
    /// Rules 6, 7 and 10: the orchestrator (today's agent-server).
    Orchestrator,
    /// Rule 8: a file of the embedded web build (its embedded path).
    Static(String),
    /// Rules 5, 6 and 9: the SPA shell, `index.html`.
    Spa,
}

/// Prefixes that always go to the orchestrator (rule 7). Prefix semantics,
/// as vite's proxy keys: `/api` also matches `/apifoo`.
const ORCHESTRATOR_PREFIXES: &[&str] = &["/api", "/daemons", "/health", "/profile", "/auth"];

/// `Host` must be this front door: `127.0.0.1:<port>`, `localhost:<port>`
/// or `[::1]:<port>` (the IPv6 loopback listener, #751).
pub fn host_allowed(host: Option<&str>, port: u16) -> bool {
    match host {
        Some(h) => h == format!("127.0.0.1:{port}") || h == format!("localhost:{port}")
            || h == format!("[::1]:{port}"),
        None => false,
    }
}

/// Paths that exist only between the app and its backends (#749, #751):
/// never served from the front door, whatever the backend would answer.
fn private_backend_path(path: &str) -> bool {
    ["/internal", "/app"].iter().any(|p| path == *p || path.starts_with(&format!("{p}/")))
}

/// `/(download|file)(\?|$)` on the path-and-query, as in `vite.config.ts`.
fn is_binary_endpoint(path_and_query: &str) -> bool {
    for marker in ["/download", "/file"] {
        let mut from = 0;
        while let Some(i) = path_and_query[from..].find(marker) {
            let end = from + i + marker.len();
            match path_and_query.as_bytes().get(end) {
                None | Some(b'?') => return true,
                _ => from = end,
            }
        }
    }
    false
}

/// Exactly `htmlBypass` of `vite.config.ts`: a GET whose Accept contains
/// `text/html` gets the SPA, except the binary endpoints, which are always API.
pub fn html_bypass(method: &str, path_and_query: &str, accept: &str) -> bool {
    if is_binary_endpoint(path_and_query) {
        return false;
    }
    method == "GET" && accept.contains("text/html")
}

/// The embedded file a path maps to: `/x.png` → `x.png`; `/about` →
/// `about.html` when only that exists (adapter-static's prerendered pages).
pub fn static_candidate(path: &str, exists: &dyn Fn(&str) -> bool) -> Option<String> {
    let rel = path.trim_start_matches('/');
    if rel.is_empty() || rel.contains("..") {
        return None;
    }
    if exists(rel) {
        return Some(rel.to_string());
    }
    let html = format!("{rel}.html");
    if exists(&html) {
        return Some(html);
    }
    None
}

pub fn classify(
    method: &str,
    path: &str,
    query: Option<&str>,
    accept: &str,
    host_ok: bool,
    static_exists: &dyn Fn(&str) -> bool,
) -> Target {
    if !host_ok {
        return Target::Misdirected;
    }
    if path == "/__clodia/launch" {
        return Target::Launch;
    }
    if path == "/__clodia" || path.starts_with("/__clodia/") {
        return Target::NotFound;
    }
    if path == "/mcp" {
        // The ingress forwards `= /mcp` to `/mcp/` without a redirect.
        return Target::Gateway { path: "/mcp/".into() };
    }
    if path.starts_with("/mcp/") {
        return Target::Gateway { path: path.into() };
    }
    if path == "/proxy/token" {
        return Target::Gateway { path: path.into() };
    }
    if private_backend_path(path) {
        return Target::NotFound;
    }
    // The gateway serves the delegations (#751): before `^/clodia/`, which
    // would send them to the orchestrator, where they do not exist.
    if path == "/clodia/delegations" || path.starts_with("/clodia/delegations/") {
        return Target::Gateway { path: path.into() };
    }
    let pq = match query {
        Some(q) => format!("{path}?{q}"),
        None => path.to_string(),
    };
    if path == "/tools" || path.starts_with("/tools/") {
        return if html_bypass(method, &pq, accept) { Target::Spa } else { Target::Tools };
    }
    if path.starts_with("/topics") || path.starts_with("/gate") {
        return if html_bypass(method, &pq, accept) { Target::Spa } else { Target::Orchestrator };
    }
    // `^/clodia/` is a regex key in vite: `/clodia-icon-192.png` stays static.
    if path.starts_with("/clodia/") || ORCHESTRATOR_PREFIXES.iter().any(|p| path.starts_with(p)) {
        return Target::Orchestrator;
    }
    if let Some(file) = static_candidate(path, static_exists) {
        return Target::Static(file);
    }
    if method == "GET" && accept.contains("text/html") {
        return Target::Spa;
    }
    // The ingress catch-all, kept for clodia-cli and API clients.
    Target::Orchestrator
}

#[cfg(test)]
mod tests {
    use super::*;

    const JSON: &str = "application/json";
    const HTML: &str = "text/html,application/xhtml+xml";

    fn files(p: &str) -> bool {
        matches!(p, "clodia-icon-192.png" | "favicon.ico" | "_app/immutable/x.js" | "index.html")
    }

    fn c(method: &str, path: &str, query: Option<&str>, accept: &str) -> Target {
        classify(method, path, query, accept, true, &files)
    }

    #[test]
    fn the_whole_table() {
        use Target::*;
        let rows: &[(&str, &str, Option<&str>, &str, Target)] = &[
            ("GET", "/__clodia/launch", Some("k=x"), HTML, Launch),
            ("GET", "/__clodia/other", None, HTML, NotFound),
            ("POST", "/mcp", None, JSON, Gateway { path: "/mcp/".into() }),
            ("POST", "/mcp/", None, JSON, Gateway { path: "/mcp/".into() }),
            ("GET", "/mcp/sse", None, JSON, Gateway { path: "/mcp/sse".into() }),
            ("POST", "/proxy/token", None, JSON, Gateway { path: "/proxy/token".into() }),
            ("GET", "/tools", None, HTML, Spa),
            ("GET", "/tools", None, JSON, Tools),
            ("POST", "/tools/oauth/start", None, HTML, Tools),
            ("GET", "/tools/oauth/callback", Some("code=1"), HTML, Spa),
            ("GET", "/topics", None, HTML, Spa),
            ("GET", "/topics", None, JSON, Orchestrator),
            ("GET", "/topics/SEAL-1/acme/download", Some("p=a"), HTML, Orchestrator),
            ("GET", "/topics/SEAL-1/acme/file", None, HTML, Orchestrator),
            ("GET", "/topics/SEAL-1/acme/files", None, HTML, Spa),
            ("GET", "/gate/abc", None, HTML, Spa),
            ("POST", "/gate/abc", None, HTML, Orchestrator),
            ("GET", "/api/agents", None, JSON, Orchestrator),
            ("GET", "/api/agents", None, HTML, Orchestrator),
            ("GET", "/clodia/events", None, "text/event-stream", Orchestrator),
            ("POST", "/clodia/whoami", None, JSON, Orchestrator),
            ("GET", "/daemons", None, JSON, Orchestrator),
            ("GET", "/health", None, JSON, Orchestrator),
            ("GET", "/profile/x", None, JSON, Orchestrator),
            ("GET", "/auth/callback", None, HTML, Orchestrator),
            ("GET", "/clodia-icon-192.png", None, "image/*", Static("clodia-icon-192.png".into())),
            ("GET", "/_app/immutable/x.js", None, "*/*", Static("_app/immutable/x.js".into())),
            ("GET", "/rooms/abc", None, HTML, Spa),
            ("GET", "/", None, HTML, Spa),
            ("GET", "/unknown/api", None, JSON, Orchestrator),
            ("POST", "/whatever", None, HTML, Orchestrator),
            // #751
            ("GET", "/clodia/delegations", None, JSON, Gateway { path: "/clodia/delegations".into() }),
            ("POST", "/clodia/delegations/revoke", None, JSON, Gateway { path: "/clodia/delegations/revoke".into() }),
            ("POST", "/internal/mint", None, JSON, NotFound),
            ("GET", "/internal", None, JSON, NotFound),
            ("GET", "/app/inflight", None, JSON, NotFound),
            ("POST", "/app/wake", None, JSON, NotFound),
            ("GET", "/apps/x", None, HTML, Spa),
        ];
        for (m, p, q, a, want) in rows {
            assert_eq!(&c(m, p, *q, a), want, "{m} {p} {q:?} {a}");
        }
    }

    #[test]
    fn a_foreign_host_is_misdirected_before_anything_else() {
        assert_eq!(classify("GET", "/__clodia/launch", None, HTML, false, &files), Target::Misdirected);
        assert!(host_allowed(Some("127.0.0.1:7842"), 7842));
        assert!(host_allowed(Some("localhost:7842"), 7842));
        assert!(host_allowed(Some("[::1]:7842"), 7842));
        assert!(!host_allowed(Some("evil.example"), 7842));
        assert!(!host_allowed(Some("127.0.0.1:7843"), 7842));
        assert!(!host_allowed(None, 7842));
    }

    #[test]
    fn html_bypass_is_vites() {
        assert!(html_bypass("GET", "/topics", "text/html"));
        assert!(!html_bypass("POST", "/topics", "text/html"));
        assert!(!html_bypass("GET", "/topics", "application/json"));
        assert!(!html_bypass("GET", "/x/download?y=1", "text/html"));
        assert!(!html_bypass("GET", "/x/download", "text/html"));
        assert!(html_bypass("GET", "/x/downloads", "text/html"));
        assert!(html_bypass("GET", "/x/file/y", "text/html"));
    }

    /// clodia-cli's calls (#751): unchanged paths, all to the orchestrator.
    #[test]
    fn clodia_cli_routes_are_unchanged() {
        for (m, p) in [("POST", "/clodia/whoami"), ("GET", "/api/agents"), ("GET", "/topics"),
                       ("POST", "/clodia/dms"), ("GET", "/clodia/channels/SEAL-1/x/messages"),
                       ("POST", "/clodia/channels/SEAL-1/x/post"), ("POST", "/clodia/packs/base-pack/update")] {
            assert_eq!(c(m, p, None, JSON), Target::Orchestrator, "{m} {p}");
        }
    }

    #[test]
    fn no_path_escapes_the_build() {
        assert_eq!(static_candidate("/../secret", &|_| true), None);
        assert_eq!(static_candidate("/", &|_| true), None);
    }
}
