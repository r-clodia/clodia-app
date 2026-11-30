//! Clodia desktop app, phase 0 (clodia-platform#755, ADR 0001 §4–§5).
//!
//! A Tauri window that opens clodia-web from the front door on
//! `127.0.0.1:<port>`. The front door serves the embedded web build and
//! proxies to today's agent-server and clodia-tools, either on this machine or
//! on a backend host reached through an SSH tunnel.

pub mod config;
pub mod download;
pub mod frontdoor;
pub mod logging;
pub mod tunnel;
pub mod update;

use config::AppConfig;
use frontdoor::{assets::Embedded, FrontDoor};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use tauri::webview::NewWindowResponse;
use tauri::{Manager, Url, WebviewUrl, WebviewWindowBuilder};

static WINDOW_SEQ: AtomicUsize = AtomicUsize::new(1);

/// What the app opens in its main window: the front door, or an error page.
enum Start {
    FrontDoor { port: u16, secret: String },
    Problem(String),
}

/// Bind the front door and start the tunnel, or explain why not.
fn prepare(data_dir: &std::path::Path) -> Start {
    let config = match AppConfig::load_or_create(&data_dir.join("app.toml")) {
        Ok(c) => c,
        Err(e) => return Start::Problem(format!("The configuration cannot be read.\n\n{e}")),
    };
    if let Some(msg) = config.same_machine_conflict() {
        return Start::Problem(msg);
    }
    let tools_token = match config.tools_ui_token() {
        Ok(t) => t,
        Err(e) => return Start::Problem(format!("The tools UI token cannot be read.\n\n{e}")),
    };
    let port = config.frontdoor.port;
    let listener = match std::net::TcpListener::bind(("127.0.0.1", port)) {
        Ok(l) => l,
        Err(e) => {
            return Start::Problem(format!(
                "Port {port} on 127.0.0.1 is not available ({e}).\n\nIs Clodia already running, \
                 or is another program using it? The port is set under [frontdoor] in app.toml."
            ))
        }
    };
    let log = Arc::new(logging::RotatingLog::frontdoor(data_dir));
    let (orchestrator, gateway) = if config.is_remote() {
        let (a, b) = match (tunnel::free_port(), tunnel::free_port()) {
            (Ok(a), Ok(b)) => (a, b),
            _ => return Start::Problem("No free local port for the SSH tunnel.".into()),
        };
        let host = config.backend.ssh_host.trim().to_string();
        let args = tunnel::ssh_args(&host, a, config.backend.orchestrator_port, b, config.backend.gateway_port);
        let tlog = log.clone();
        tauri::async_runtime::spawn(tunnel::supervise(host, args, move |l| tlog.line(&l)));
        (format!("http://127.0.0.1:{a}"), format!("http://127.0.0.1:{b}"))
    } else {
        (
            format!("http://127.0.0.1:{}", config.backend.orchestrator_port),
            format!("http://127.0.0.1:{}", config.backend.gateway_port),
        )
    };
    let secret = frontdoor::new_launch_secret();
    let fd = Arc::new(FrontDoor::new(
        port,
        orchestrator,
        gateway,
        tools_token,
        secret.clone(),
        Arc::new(Embedded),
        Some(log.clone()),
    ));
    if listener.set_nonblocking(true).is_err() {
        return Start::Problem("The front door socket cannot be configured.".into());
    }
    tauri::async_runtime::spawn(async move {
        match tokio::net::TcpListener::from_std(listener) {
            Ok(l) => {
                if let Err(e) = fd.serve(l).await {
                    log.line(&format!("front door stopped: {e}"));
                }
            }
            Err(e) => log.line(&format!("front door socket: {e}")),
        }
    });
    Start::FrontDoor { port, secret }
}

fn problem_page(message: &str) -> Url {
    let escaped = message.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;");
    let html = format!(
        "<!doctype html><meta charset=utf-8><title>Clodia</title>\
         <body style=\"font:15px -apple-system,system-ui,sans-serif;max-width:40em;margin:3em auto;\
         padding:0 1em;line-height:1.5\"><h2>Clodia cannot start</h2>\
         <pre style=\"white-space:pre-wrap;font:inherit\">{escaped}</pre></body>"
    );
    let encoded: String = url::form_urlencoded::byte_serialize(html.as_bytes()).collect();
    Url::parse(&format!("data:text/html;charset=utf-8,{}", encoded.replace('+', "%20"))).unwrap()
}

/// Same-origin `/download` and `/file` URLs, as in the route table.
fn is_download(url: &Url) -> bool {
    let pq = match url.query() {
        Some(q) => format!("{}?{q}", url.path()),
        None => url.path().to_string(),
    };
    !frontdoor::routes::html_bypass("GET", &pq, "text/html")
}

pub fn run() {
    let data_dir = config::data_dir();
    let start = prepare(&data_dir);

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .setup(move |app| {
            let handle = app.handle().clone();
            // The standard menu (Edit keeps copy and paste working in the web
            // view) plus "Check for Updates…" in the app menu (#756).
            let menu = tauri::menu::Menu::default(app.handle())?;
            let check = tauri::menu::MenuItemBuilder::with_id("check-updates", "Check for Updates…").build(app)?;
            if let Some(tauri::menu::MenuItemKind::Submenu(first)) = menu.items()?.into_iter().next() {
                first.insert(&check, 1)?;
            }
            app.set_menu(menu)?;
            app.on_menu_event(|app, event| {
                if event.id() == "check-updates" {
                    let text = match update::start() {
                        Ok(_) => "Clodia is updating: it will close and reopen when the new version is installed.".to_string(),
                        Err(e) => e,
                    };
                    if let Some(w) = app.get_webview_window("main") {
                        let _ = w.eval(update::alert_js(&text));
                    }
                }
            });
            let (url, origin) = match &start {
                Start::FrontDoor { port, secret } => {
                    let origin = format!("http://127.0.0.1:{port}");
                    (Url::parse(&format!("{origin}/__clodia/launch?k={secret}"))?, Some(origin))
                }
                Start::Problem(msg) => (problem_page(msg), None),
            };
            let new_window_origin = origin.clone();
            WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url))
                .title("Clodia")
                .inner_size(1280.0, 860.0)
                .min_inner_size(720.0, 480.0)
                // Top-level navigation stays allowed: the MCP OAuth flow leaves
                // and returns in the same tab (clodia-platform#755).
                .on_navigation(|_url| true)
                .on_new_window(move |url, features| {
                    let same_origin = new_window_origin
                        .as_deref()
                        .map(|o| url.origin().ascii_serialization() == o)
                        .unwrap_or(false);
                    if same_origin && is_download(&url) {
                        let target = url.to_string();
                        tauri::async_runtime::spawn(async move {
                            if let Ok(path) = download::fetch_to(&target, &download::downloads_dir()).await {
                                let _ = tauri_plugin_opener::reveal_item_in_dir(&path);
                            }
                        });
                        return NewWindowResponse::Deny;
                    }
                    if same_origin {
                        let label = format!("w{}", WINDOW_SEQ.fetch_add(1, Ordering::Relaxed));
                        let built = WebviewWindowBuilder::new(&handle, label, WebviewUrl::External(url.clone()))
                            .window_features(features)
                            .title("Clodia")
                            .on_document_title_changed(|w, title| {
                                let _ = w.set_title(&title);
                            })
                            .build();
                        return match built {
                            Ok(window) => NewWindowResponse::Create { window },
                            Err(_) => NewWindowResponse::Deny,
                        };
                    }
                    let _ = tauri_plugin_opener::open_url(url.as_str(), None::<&str>);
                    NewWindowResponse::Deny
                })
                .build()?;
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the main window quits the app, popups included.
            if window.label() == "main" {
                if let tauri::WindowEvent::CloseRequested { .. } = event {
                    window.app_handle().exit(0);
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running the Clodia desktop app");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn downloads_are_recognised_like_the_route_table() {
        assert!(is_download(&Url::parse("http://127.0.0.1:7842/topics/S/n/download?p=a").unwrap()));
        assert!(is_download(&Url::parse("http://127.0.0.1:7842/x/file").unwrap()));
        assert!(!is_download(&Url::parse("http://127.0.0.1:7842/preview/S/n?path=a").unwrap()));
    }

    #[test]
    fn the_problem_page_is_a_data_url_with_the_message() {
        let u = problem_page("Port 7842 <busy>");
        assert_eq!(u.scheme(), "data");
        assert!(u.as_str().contains("Port%207842"));
        assert!(!u.as_str().contains("<busy>"));
    }
}
