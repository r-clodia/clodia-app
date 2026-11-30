//! The front door against mock upstreams on port 0 (clodia-platform#755).

use axum::body::{Body, Bytes};
use axum::extract::Request;
use axum::http::{HeaderMap, StatusCode};
use axum::response::Response;
use axum::Router;
use clodia_desktop::frontdoor::assets::InMemory;
use clodia_desktop::frontdoor::FrontDoor;
use http_body_util::{BodyExt, Full};
use hyper_util::client::legacy::Client;
use hyper_util::rt::TokioExecutor;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tokio::io::{AsyncReadExt, AsyncWriteExt};

const SECRET: &str = "launch-secret-for-tests";

#[derive(Clone, Default)]
struct Seen(Arc<Mutex<Vec<(String, String, HeaderMap, Vec<u8>)>>>);

/// An upstream that records every request and answers with its own name.
async fn upstream(name: &'static str, seen: Seen) -> String {
    let app = Router::new().fallback(move |req: Request| {
        let seen = seen.clone();
        async move {
            let (parts, body) = req.into_parts();
            if parts.uri.path() == "/clodia/events" {
                let stream = async_stream(5, Duration::from_millis(100));
                return Response::builder()
                    .header("content-type", "text/event-stream")
                    .body(Body::from_stream(stream))
                    .unwrap();
            }
            let bytes = body.collect().await.map(|b| b.to_bytes().to_vec()).unwrap_or_default();
            seen.0.lock().unwrap().push((
                parts.method.to_string(),
                parts.uri.to_string(),
                parts.headers.clone(),
                bytes,
            ));
            Response::builder()
                .header("content-type", "application/json")
                .body(Body::from(format!("{{\"upstream\":\"{name}\"}}")))
                .unwrap()
        }
    });
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = l.local_addr().unwrap();
    tokio::spawn(async move { axum::serve(l, app).await.unwrap() });
    format!("http://{addr}")
}

/// `n` SSE events, one every `every`.
fn async_stream(n: usize, every: Duration) -> impl futures_util::Stream<Item = Result<Bytes, std::io::Error>> + Send + 'static {
    futures_util::stream::unfold(n, move |left| async move {
        if left == 0 {
            return None;
        }
        tokio::time::sleep(every).await;
        Some((Ok(Bytes::from(format!("data: {}\n\n", left - 1))), left - 1))
    })
}

struct Harness {
    base: String,
    port: u16,
    orch: Seen,
    gw: Seen,
}

async fn harness(tools_token: Option<&str>) -> Harness {
    let orch = Seen::default();
    let gw = Seen::default();
    let orch_url = upstream("orchestrator", orch.clone()).await;
    let gw_url = upstream("gateway", gw.clone()).await;
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = l.local_addr().unwrap().port();
    let assets = InMemory::default().with("index.html", "text/html", b"<html>spa</html>");
    let fd = Arc::new(FrontDoor::new(
        port,
        orch_url,
        gw_url,
        tools_token.map(str::to_string),
        SECRET.into(),
        Arc::new(assets),
        None,
    ));
    tokio::spawn(fd.serve(l));
    Harness { base: format!("http://127.0.0.1:{port}"), port, orch, gw }
}

async fn send(method: &str, url: &str, headers: &[(&str, &str)], body: &'static [u8]) -> (StatusCode, HeaderMap, Vec<u8>) {
    let client = Client::builder(TokioExecutor::new()).build_http::<Full<Bytes>>();
    let mut req = hyper::Request::builder().method(method).uri(url);
    for (k, v) in headers {
        req = req.header(*k, *v);
    }
    let resp = client.request(req.body(Full::new(Bytes::from_static(body))).unwrap()).await.unwrap();
    let status = resp.status();
    let h = resp.headers().clone();
    let b = resp.into_body().collect().await.unwrap().to_bytes().to_vec();
    (status, h, b)
}

#[tokio::test]
async fn authorization_passes_through_untouched() {
    let h = harness(Some("ui-token")).await;
    let (s, _, _) = send("GET", &format!("{}/api/agents", h.base), &[("authorization", "Bearer person")], b"").await;
    assert_eq!(s, StatusCode::OK);
    let seen = h.orch.0.lock().unwrap();
    assert_eq!(seen[0].2.get("authorization").unwrap(), "Bearer person");
}

#[tokio::test]
async fn ui_token_replaces_authorization_only_with_a_valid_launch_cookie() {
    let h = harness(Some("ui-token")).await;
    let json = ("accept", "application/json");
    send("GET", &format!("{}/tools", h.base), &[("authorization", "Bearer person"), json], b"").await;
    send(
        "GET",
        &format!("{}/tools/x", h.base),
        &[("authorization", "Bearer person"), json, ("cookie", "clodia_launch=wrong")],
        b"",
    )
    .await;
    send(
        "GET",
        &format!("{}/tools/y", h.base),
        &[("authorization", "Bearer person"), json, ("cookie", &format!("a=1; clodia_launch={SECRET}"))],
        b"",
    )
    .await;
    let seen = h.gw.0.lock().unwrap();
    assert_eq!(seen[0].2.get("authorization").unwrap(), "Bearer person");
    assert_eq!(seen[1].2.get("authorization").unwrap(), "Bearer person");
    assert_eq!(seen[2].2.get("authorization").unwrap(), "Bearer ui-token");
}

#[tokio::test]
async fn the_launch_cookie_never_reaches_an_upstream() {
    let h = harness(None).await;
    send("GET", &format!("{}/api/x", h.base), &[("cookie", &format!("view=a; clodia_launch={SECRET}"))], b"").await;
    send("GET", &format!("{}/api/y", h.base), &[("cookie", &format!("clodia_launch={SECRET}"))], b"").await;
    let seen = h.orch.0.lock().unwrap();
    assert_eq!(seen[0].2.get("cookie").unwrap(), "view=a");
    assert!(seen[1].2.get("cookie").is_none());
}

#[tokio::test]
async fn mcp_post_reaches_mcp_slash_intact_without_a_redirect() {
    let h = harness(None).await;
    let (s, _, _) = send("POST", &format!("{}/mcp", h.base), &[("content-type", "application/json")], b"{\"jsonrpc\":\"2.0\"}").await;
    assert_eq!(s, StatusCode::OK);
    let seen = h.gw.0.lock().unwrap();
    assert_eq!(seen[0].0, "POST");
    assert_eq!(seen[0].1, "/mcp/");
    assert_eq!(seen[0].3, b"{\"jsonrpc\":\"2.0\"}");
}

#[tokio::test]
async fn sse_delivers_the_first_event_before_the_stream_ends() {
    let h = harness(None).await;
    let client = Client::builder(TokioExecutor::new()).build_http::<Full<Bytes>>();
    let req = hyper::Request::get(format!("{}/clodia/events", h.base))
        .header("accept", "text/event-stream")
        .body(Full::new(Bytes::new()))
        .unwrap();
    let started = Instant::now();
    let mut body = client.request(req).await.unwrap().into_body();
    let first = body.frame().await.unwrap().unwrap().into_data().unwrap();
    let first_at = started.elapsed();
    assert!(String::from_utf8_lossy(&first).starts_with("data: "));
    while body.frame().await.is_some() {}
    let total = started.elapsed();
    assert!(first_at < Duration::from_millis(300), "first event after {first_at:?}");
    assert!(total >= Duration::from_millis(450), "stream ended after {total:?}");
}

#[tokio::test]
async fn a_body_above_100_mib_gets_413() {
    let h = harness(None).await;
    let mut s = tokio::net::TcpStream::connect(("127.0.0.1", h.port)).await.unwrap();
    let head = format!(
        "POST /api/upload HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nContent-Length: {}\r\n\r\n",
        h.port,
        101 * 1024 * 1024
    );
    s.write_all(head.as_bytes()).await.unwrap();
    let mut buf = vec![0u8; 256];
    let n = s.read(&mut buf).await.unwrap();
    assert!(String::from_utf8_lossy(&buf[..n]).starts_with("HTTP/1.1 413"));
    assert!(h.orch.0.lock().unwrap().is_empty());
}

#[tokio::test]
async fn forwarded_headers_and_upstream_host_are_set() {
    let h = harness(None).await;
    send("GET", &format!("{}/api/x", h.base), &[], b"").await;
    let seen = h.orch.0.lock().unwrap();
    let hd = &seen[0].2;
    assert_eq!(hd.get("x-forwarded-for").unwrap(), "127.0.0.1");
    assert_eq!(hd.get("x-forwarded-proto").unwrap(), "http");
    assert_eq!(hd.get("x-forwarded-host").unwrap().to_str().unwrap(), format!("127.0.0.1:{}", h.port));
    assert_ne!(hd.get("host").unwrap().to_str().unwrap(), format!("127.0.0.1:{}", h.port));
}

#[tokio::test]
async fn foreign_host_launch_and_spa() {
    let h = harness(None).await;
    let (s, _, _) = send("GET", &format!("{}/api/x", h.base), &[("host", "evil.example")], b"").await;
    assert_eq!(s, StatusCode::MISDIRECTED_REQUEST);

    let (s, hd, _) = send("GET", &format!("{}/__clodia/launch?k={SECRET}", h.base), &[], b"").await;
    assert_eq!(s, StatusCode::FOUND);
    let cookie = hd.get("set-cookie").unwrap().to_str().unwrap();
    assert!(cookie.contains("HttpOnly") && cookie.contains("SameSite=Strict"));
    let (s, _, _) = send("GET", &format!("{}/__clodia/launch?k=nope", h.base), &[], b"").await;
    assert_eq!(s, StatusCode::FORBIDDEN);

    let (s, hd, b) = send("GET", &format!("{}/topics", h.base), &[("accept", "text/html")], b"").await;
    assert_eq!(s, StatusCode::OK);
    assert_eq!(b, b"<html>spa</html>");
    assert_eq!(hd.get("cache-control").unwrap(), "no-cache");
    let (_, _, b) = send("GET", &format!("{}/topics", h.base), &[("accept", "application/json")], b"").await;
    assert_eq!(b, b"{\"upstream\":\"orchestrator\"}");
}

#[tokio::test]
async fn an_unreachable_upstream_is_502_backend_unreachable() {
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = l.local_addr().unwrap().port();
    let dead = format!("http://127.0.0.1:{}", clodia_desktop::tunnel::free_port().unwrap());
    let fd = Arc::new(FrontDoor::new(port, dead.clone(), dead, None, SECRET.into(), Arc::new(InMemory::default()), None));
    tokio::spawn(fd.serve(l));
    let (s, _, b) = send("GET", &format!("http://127.0.0.1:{port}/api/x"), &[], b"").await;
    assert_eq!(s, StatusCode::BAD_GATEWAY);
    assert_eq!(b, b"{\"error\":\"backend_unreachable\"}");
}
