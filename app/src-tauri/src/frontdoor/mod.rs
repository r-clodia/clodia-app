//! The front door on 127.0.0.1 (clodia-platform#755, ADR 0001 §5): serves the
//! embedded web build and proxies to the orchestrator and the gateway, as
//! today's vite proxy plus nginx ingress do.

pub mod assets;
pub mod routes;

use crate::logging::RotatingLog;
use crate::supervisor::{self, Upstream};
use assets::Assets;
use axum::body::Body;
use axum::extract::{ConnectInfo, State};
use axum::http::{header, HeaderMap, HeaderName, HeaderValue, Request, Response, StatusCode, Uri};
use axum::Router;
use http_body_util::{BodyExt, Limited};
use hyper_util::client::legacy::connect::HttpConnector;
use hyper_util::client::legacy::Client;
use hyper_util::rt::TokioExecutor;
use routes::Target;
use std::net::SocketAddr;
use std::sync::Arc;
use std::time::{Duration, Instant};

/// Request bodies above this get 413 (the ingress allowed 100 MB).
pub const MAX_BODY: u64 = 100 * 1024 * 1024;
/// The cookie set by the launch handshake.
pub const LAUNCH_COOKIE: &str = "clodia_launch";

pub struct FrontDoor {
    /// The port the front door listens on (Host check).
    pub port: u16,
    /// `http://127.0.0.1:<port>` of the orchestrator (the ingress, or the
    /// app's own child whose port can change: #749).
    pub orchestrator: Upstream,
    /// `http://127.0.0.1:<port>` of the gateway (clodia-tools).
    pub gateway: Upstream,
    /// `CLODIA_TOOLS_UI_TOKEN`, when configured.
    pub tools_token: Option<String>,
    /// The per-launch secret of the window (32 random bytes, base64url).
    pub launch_secret: String,
    pub assets: Arc<dyn Assets>,
    pub log: Option<Arc<RotatingLog>>,
    client: Client<HttpConnector, Body>,
}

impl FrontDoor {
    pub fn new(
        port: u16,
        orchestrator: String,
        gateway: String,
        tools_token: Option<String>,
        launch_secret: String,
        assets: Arc<dyn Assets>,
        log: Option<Arc<RotatingLog>>,
    ) -> Self {
        Self::with_upstreams(
            port,
            supervisor::upstream(orchestrator),
            supervisor::upstream(gateway),
            tools_token,
            launch_secret,
            assets,
            log,
        )
    }

    /// The same, with upstreams the supervisor updates (#749).
    pub fn with_upstreams(
        port: u16,
        orchestrator: Upstream,
        gateway: Upstream,
        tools_token: Option<String>,
        launch_secret: String,
        assets: Arc<dyn Assets>,
        log: Option<Arc<RotatingLog>>,
    ) -> Self {
        let mut connector = HttpConnector::new();
        connector.set_nodelay(true);
        let client = Client::builder(TokioExecutor::new())
            .pool_idle_timeout(Duration::from_secs(3600))
            .build(connector);
        Self { port, orchestrator, gateway, tools_token, launch_secret, assets, log, client }
    }

    pub fn router(self: Arc<Self>) -> Router {
        Router::new().fallback(handle).with_state(self)
    }

    /// Serve on `listener` until the process ends.
    pub async fn serve(self: Arc<Self>, listener: tokio::net::TcpListener) -> std::io::Result<()> {
        let app = self.router().into_make_service_with_connect_info::<SocketAddr>();
        axum::serve(listener, app).await
    }
}

/// 32 random bytes, base64url without padding.
pub fn new_launch_secret() -> String {
    use base64::Engine;
    let mut buf = [0u8; 32];
    getrandom::fill(&mut buf).expect("OS random source");
    base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(buf)
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    a.iter().zip(b).fold(0u8, |acc, (x, y)| acc | (x ^ y)) == 0
}

fn cookie_value<'a>(headers: &'a HeaderMap, name: &str) -> Option<&'a str> {
    headers
        .get_all(header::COOKIE)
        .iter()
        .filter_map(|v| v.to_str().ok())
        .flat_map(|v| v.split(';'))
        .map(str::trim)
        .find_map(|kv| kv.strip_prefix(name).and_then(|rest| rest.strip_prefix('=')))
}

/// The `Cookie` header without the launch cookie; `None` if nothing is left.
fn strip_launch_cookie(headers: &HeaderMap) -> Option<HeaderValue> {
    let rest: Vec<&str> = headers
        .get_all(header::COOKIE)
        .iter()
        .filter_map(|v| v.to_str().ok())
        .flat_map(|v| v.split(';'))
        .map(str::trim)
        .filter(|kv| !kv.is_empty() && !kv.starts_with(&format!("{LAUNCH_COOKIE}=")))
        .collect();
    if rest.is_empty() {
        None
    } else {
        HeaderValue::from_str(&rest.join("; ")).ok()
    }
}

impl FrontDoor {
    fn has_launch_cookie(&self, headers: &HeaderMap) -> bool {
        cookie_value(headers, LAUNCH_COOKIE)
            .map(|v| constant_time_eq(v.as_bytes(), self.launch_secret.as_bytes()))
            .unwrap_or(false)
    }
}

const HOP_BY_HOP: &[&str] = &[
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection",
    "te", "trailer", "transfer-encoding", "upgrade",
];

fn json(status: StatusCode, body: &str) -> Response<Body> {
    Response::builder()
        .status(status)
        .header(header::CONTENT_TYPE, "application/json")
        .body(Body::from(body.to_string()))
        .unwrap()
}

async fn handle(
    State(fd): State<Arc<FrontDoor>>,
    ConnectInfo(peer): ConnectInfo<SocketAddr>,
    req: Request<Body>,
) -> Response<Body> {
    let started = Instant::now();
    let method = req.method().as_str().to_string();
    let path = req.uri().path().to_string();
    let host = req.headers().get(header::HOST).and_then(|h| h.to_str().ok()).map(str::to_string);
    let accept = req.headers().get(header::ACCEPT).and_then(|h| h.to_str().ok()).unwrap_or("").to_string();
    let target = routes::classify(
        &method,
        &path,
        req.uri().query(),
        &accept,
        routes::host_allowed(host.as_deref(), fd.port),
        &|p| fd.assets.exists(p),
    );
    let (resp, upstream) = match target.clone() {
        Target::Misdirected => (json(StatusCode::MISDIRECTED_REQUEST, r#"{"error":"misdirected_request"}"#), "-"),
        Target::NotFound => (json(StatusCode::NOT_FOUND, r#"{"error":"not_found"}"#), "-"),
        Target::Launch => (launch(&fd, req.uri()), "launch"),
        Target::Static(file) => (serve_static(&fd, &file), "static"),
        Target::Spa => (serve_static(&fd, "index.html"), "spa"),
        Target::Gateway { path } => {
            (proxy(&fd, req, &supervisor::read(&fd.gateway), Some(&path), false, peer).await, "gateway")
        }
        Target::Tools => (proxy(&fd, req, &supervisor::read(&fd.gateway), None, true, peer).await, "gateway"),
        Target::Orchestrator => {
            (proxy(&fd, req, &supervisor::read(&fd.orchestrator), None, false, peer).await, "orchestrator")
        }
    };
    if let Some(log) = &fd.log {
        // Path without query, never headers (clodia-platform#755).
        log.line(&format!(
            "{method} {path} {} {upstream} {}ms",
            resp.status().as_u16(),
            started.elapsed().as_millis()
        ));
    }
    resp
}

fn launch(fd: &FrontDoor, uri: &Uri) -> Response<Body> {
    let k = uri
        .query()
        .unwrap_or("")
        .split('&')
        .find_map(|kv| kv.strip_prefix("k="))
        .unwrap_or("");
    if !constant_time_eq(k.as_bytes(), fd.launch_secret.as_bytes()) {
        return json(StatusCode::FORBIDDEN, r#"{"error":"bad_launch_secret"}"#);
    }
    Response::builder()
        .status(StatusCode::FOUND)
        .header(header::LOCATION, "/")
        .header(
            header::SET_COOKIE,
            format!("{LAUNCH_COOKIE}={}; HttpOnly; SameSite=Strict; Path=/", fd.launch_secret),
        )
        .header(header::CACHE_CONTROL, "no-store")
        .body(Body::empty())
        .unwrap()
}

fn serve_static(fd: &FrontDoor, file: &str) -> Response<Body> {
    match fd.assets.get(file) {
        Some(a) => {
            let mut b = Response::builder().status(StatusCode::OK).header(header::CONTENT_TYPE, a.mime.as_str());
            if let Some(cc) = assets::cache_control(file, &a.mime) {
                b = b.header(header::CACHE_CONTROL, cc);
            }
            b.body(Body::from(a.body.into_owned())).unwrap()
        }
        None if file == "index.html" => json(StatusCode::SERVICE_UNAVAILABLE, r#"{"error":"web_build_missing"}"#),
        None => json(StatusCode::NOT_FOUND, r#"{"error":"not_found"}"#),
    }
}

async fn proxy(
    fd: &FrontDoor,
    req: Request<Body>,
    upstream: &str,
    path_override: Option<&str>,
    tools: bool,
    peer: SocketAddr,
) -> Response<Body> {
    let (parts, body) = req.into_parts();
    let declared = parts
        .headers
        .get(header::CONTENT_LENGTH)
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.parse::<u64>().ok());
    if declared.map(|n| n > MAX_BODY).unwrap_or(false) {
        return json(StatusCode::PAYLOAD_TOO_LARGE, r#"{"error":"payload_too_large"}"#);
    }
    let path = path_override.unwrap_or(parts.uri.path());
    let pq = match parts.uri.query() {
        Some(q) => format!("{path}?{q}"),
        None => path.to_string(),
    };
    let uri: Uri = match format!("{upstream}{pq}").parse() {
        Ok(u) => u,
        Err(_) => return json(StatusCode::BAD_REQUEST, r#"{"error":"bad_uri"}"#),
    };
    let authority = uri.authority().map(|a| a.to_string()).unwrap_or_default();

    let mut headers = HeaderMap::new();
    for (name, value) in parts.headers.iter() {
        let n = name.as_str();
        if HOP_BY_HOP.contains(&n) || name == header::HOST || name == header::COOKIE {
            continue;
        }
        headers.append(name.clone(), value.clone());
    }
    if let Some(cookie) = strip_launch_cookie(&parts.headers) {
        headers.insert(header::COOKIE, cookie);
    }
    if tools {
        if let Some(token) = &fd.tools_token {
            if fd.has_launch_cookie(&parts.headers) {
                if let Ok(v) = HeaderValue::from_str(&format!("Bearer {token}")) {
                    headers.insert(header::AUTHORIZATION, v);
                }
            }
        }
    }
    if let Ok(v) = HeaderValue::from_str(&authority) {
        headers.insert(header::HOST, v);
    }
    let original_host = parts.headers.get(header::HOST).cloned();
    headers.insert(HeaderName::from_static("x-forwarded-for"), HeaderValue::from_str(&peer.ip().to_string()).unwrap());
    headers.insert(HeaderName::from_static("x-forwarded-proto"), HeaderValue::from_static("http"));
    if let Some(h) = original_host {
        headers.insert(HeaderName::from_static("x-forwarded-host"), h);
    }

    // Streamed both ways; a chunked body above the limit fails mid-stream.
    let limited = Limited::new(body, MAX_BODY as usize);
    let body = Body::new(limited.map_err(|e| std::io::Error::other(e.to_string())));
    let mut out = Request::builder().method(parts.method).uri(uri).version(axum::http::Version::HTTP_11);
    *out.headers_mut().unwrap() = headers;
    let out = match out.body(body) {
        Ok(r) => r,
        Err(_) => return json(StatusCode::BAD_REQUEST, r#"{"error":"bad_request"}"#),
    };

    match fd.client.request(out).await {
        Ok(resp) => {
            let (mut rparts, rbody) = resp.into_parts();
            for h in HOP_BY_HOP {
                rparts.headers.remove(*h);
            }
            Response::from_parts(rparts, Body::new(rbody))
        }
        Err(_) => json(StatusCode::BAD_GATEWAY, r#"{"error":"backend_unreachable"}"#),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cookies() {
        let mut h = HeaderMap::new();
        h.insert(header::COOKIE, HeaderValue::from_static("a=1; clodia_launch=s3cret; b=2"));
        assert_eq!(cookie_value(&h, LAUNCH_COOKIE), Some("s3cret"));
        assert_eq!(strip_launch_cookie(&h).unwrap(), "a=1; b=2");
        let mut only = HeaderMap::new();
        only.insert(header::COOKIE, HeaderValue::from_static("clodia_launch=s3cret"));
        assert!(strip_launch_cookie(&only).is_none());
    }

    #[test]
    fn launch_secret_is_32_random_bytes() {
        let a = new_launch_secret();
        assert_eq!(a.len(), 43);
        assert_ne!(a, new_launch_secret());
    }
}
