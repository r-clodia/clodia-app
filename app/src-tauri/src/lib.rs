//! Clodia desktop app (clodia-platform#755, #749; ADR 0001 §3–§5).
//!
//! A Tauri window that opens clodia-web from the front door on
//! `127.0.0.1:<port>`. The front door serves the embedded web build and
//! proxies to the orchestrator and the gateway: today's containers on this
//! machine or on a backend host reached through an SSH tunnel, or, with
//! `mode = "native"`, the app's own children (`supervisor`).

pub mod config;
pub mod download;
pub mod frontdoor;
pub mod logging;
pub mod supervisor;
pub mod tunnel;
pub mod update;

use config::AppConfig;
use frontdoor::{assets::Embedded, FrontDoor};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, OnceLock};
use tauri::webview::NewWindowResponse;
use tauri::{Manager, Url, WebviewUrl, WebviewWindowBuilder};

static WINDOW_SEQ: AtomicUsize = AtomicUsize::new(1);
/// Set in `setup`: the supervisor reports a child that stays down through it.
static APP: OnceLock<tauri::AppHandle> = OnceLock::new();

/// What the app opens in its main window: the front door, or an error page.
enum Start {
    FrontDoor { port: u16, secret: String, backends: Option<supervisor::Handle> },
    Problem(String),
}

/// Show `message` in the Home window (a native child stays down: #749).
fn show_problem(message: String) {
    if let Some(app) = APP.get() {
        if let Some(w) = app.get_webview_window("main") {
            let _ = w.navigate(problem_page(&message));
        }
    }
}

/// Start the native backends (#749), or explain what is missing.
fn start_native(
    config: &AppConfig,
    data_dir: &std::path::Path,
    frontdoor_port: u16,
    tools_token: &str,
) -> Result<supervisor::Handle, String> {
    let source = config.native_source();
    for component in ["gateway", "orchestrator"] {
        let py = supervisor::python_for(&source, component, config.native_python().as_deref());
        if !py.exists() {
            return Err(format!(
                "The {component} cannot start: {} does not exist.\n\n\
                 Native mode runs the backends from the source checkout {}. Prepare it with\n\
                 `uv sync --frozen` in its gateway/ and orchestrator/ directories\n\
                 (the installer does it with --native), or set [native] python in app.toml.",
                py.display(),
                source.display()
            ));
        }
    }
    let (g, o) = match (tunnel::free_port(), tunnel::free_port()) {
        (Ok(g), Ok(o)) => (g, o),
        _ => return Err("No free local port for the backends.".into()),
    };
    let app_log = Arc::new(logging::RotatingLog::new(&data_dir.join("logs").join("app.log"), 10 * 1024 * 1024, 5));
    let swap_log = app_log.clone();
    let pending = supervisor::restore_pending(data_dir);
    let sup = supervisor::Supervisor {
        data_dir: data_dir.to_path_buf(),
        specs: supervisor::source_specs(source, config.native_python(), data_dir.to_path_buf()),
        timing: supervisor::Timing::default(),
        on_fatal: Box::new(show_problem),
        // The swap itself arrives with the native restore (#761).
        extra_env: vec![
            // The gateway's /tools API trusts this token; only the front door
            // holds it, new at every launch (#751).
            ("CLODIA_TOOLS_UI_TOKEN".into(), tools_token.to_string()),
            // The OAuth callback's origin: the window's own (#751).
            ("CLODIA_WEBUI_URL".into(), format!("http://127.0.0.1:{frontdoor_port}")),
            ("CLODIA_BUILD_INFO".into(), config.native_source().join("build-info.json").to_string_lossy().into_owned()),
        ],
        restore_swap: Box::new(move || {
            swap_log.line(&format!("restore swap requested ({}): not implemented before #761", pending.display()));
        }),
        app_log,
    };
    let handle = tauri::async_runtime::block_on(async move { sup.start(g, o) });
    let wake = handle.clone();
    tauri::async_runtime::spawn(supervisor::watch_wake(wake, std::time::Duration::from_secs(10)));
    Ok(handle)
}

/// Bind the front door and start the tunnel, or explain why not.
fn prepare(data_dir: &std::path::Path) -> Start {
    let config = match AppConfig::load_or_create(&data_dir.join("app.toml")) {
        Ok(c) => c,
        Err(e) => return Start::Problem(format!("The configuration cannot be read.\n\n{e}")),
    };
    if let Some(msg) = config.mode_problem().or_else(|| config.same_machine_conflict()) {
        return Start::Problem(msg);
    }
    let mut tools_token = match config.tools_ui_token() {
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
    let mut backends = None;
    let (orchestrator, gateway) = if config.is_native() {
        let token = supervisor::new_secret();
        tools_token = Some(token.clone());
        match start_native(&config, data_dir, port, &token) {
            Ok(h) => {
                let urls = (h.orchestrator.clone(), h.gateway.clone());
                backends = Some(h);
                urls
            }
            Err(msg) => return Start::Problem(msg),
        }
    } else if config.is_remote() {
        let (a, b) = match (tunnel::free_port(), tunnel::free_port()) {
            (Ok(a), Ok(b)) => (a, b),
            _ => return Start::Problem("No free local port for the SSH tunnel.".into()),
        };
        let host = config.backend.ssh_host.trim().to_string();
        let args = tunnel::ssh_args(&host, a, config.backend.orchestrator_port, b, config.backend.gateway_port);
        let tlog = log.clone();
        tauri::async_runtime::spawn(tunnel::supervise(host, args, move |l| tlog.line(&l)));
        (supervisor::upstream(format!("http://127.0.0.1:{a}")), supervisor::upstream(format!("http://127.0.0.1:{b}")))
    } else {
        (
            supervisor::upstream(format!("http://127.0.0.1:{}", config.backend.orchestrator_port)),
            supervisor::upstream(format!("http://127.0.0.1:{}", config.backend.gateway_port)),
        )
    };
    let secret = frontdoor::new_launch_secret();
    let fd = Arc::new(FrontDoor::with_upstreams(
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
    // `localhost` may resolve to ::1: the same front door on the IPv6
    // loopback too, best effort (#751).
    let v6 = std::net::TcpListener::bind(("::1", port)).ok().filter(|l| l.set_nonblocking(true).is_ok());
    for l in std::iter::once(listener).chain(v6) {
        let (fd, log) = (fd.clone(), log.clone());
        tauri::async_runtime::spawn(async move {
            match tokio::net::TcpListener::from_std(l) {
                Ok(l) => {
                    if let Err(e) = fd.serve(l).await {
                        log.line(&format!("front door stopped: {e}"));
                    }
                }
                Err(e) => log.line(&format!("front door socket: {e}")),
            }
        });
    }
    Start::FrontDoor { port, secret, backends }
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

/// The tab key of a topic-tab URL (clodia-platform#777): the decoded
/// `/topics/<tier>/<name>` path when the URL carries `tab=1`, else `None`.
pub fn topic_tab_key(url: &Url) -> Option<String> {
    if !url.query_pairs().any(|(k, v)| k == "tab" && v == "1") {
        return None;
    }
    let segments: Vec<String> = url
        .path_segments()?
        .filter(|s| !s.is_empty())
        .map(|s| url::form_urlencoded::parse(format!("x={s}").as_bytes()).next().map(|(_, v)| v.into_owned()).unwrap_or_default())
        .collect();
    match segments.as_slice() {
        [topics, tier, name] if topics == "topics" => Some(format!("/topics/{tier}/{name}")),
        _ => None,
    }
}

/// On macOS, make `tab` a native tab of the Home window, whatever the
/// system's "prefer tabs" setting (clodia-platform#777).
#[cfg(target_os = "macos")]
fn add_as_tab(handle: &tauri::AppHandle, tab: &tauri::WebviewWindow) {
    let (Some(home), tab) = (handle.get_webview_window("main"), tab.clone()) else { return };
    let _ = handle.run_on_main_thread(move || {
        if let (Ok(h), Ok(t)) = (home.ns_window(), tab.ns_window()) {
            // SAFETY: both pointers are live NSWindows owned by Tauri, used on
            // the main thread.
            #[allow(unused_unsafe)]
            unsafe {
                let h = &*(h as *const objc2_app_kit::NSWindow);
                let t = &*(t as *const objc2_app_kit::NSWindow);
                h.addTabbedWindow_ordered(t, objc2_app_kit::NSWindowOrderingMode::Above);
            }
        }
    });
}

#[cfg(not(target_os = "macos"))]
fn add_as_tab(_handle: &tauri::AppHandle, _tab: &tauri::WebviewWindow) {}

/// What a `window.open` in any Clodia window does (clodia-platform#755, #777).
fn new_window_handler(
    handle: tauri::AppHandle,
    origin: Option<String>,
) -> impl Fn(Url, tauri::webview::NewWindowFeatures) -> NewWindowResponse<tauri::Wry> + Send + 'static {
    move |url, features| {
        let same_origin = origin.as_deref().map(|o| url.origin().ascii_serialization() == o).unwrap_or(false);
        if same_origin && is_download(&url) {
            let target = url.to_string();
            tauri::async_runtime::spawn(async move {
                if let Ok(path) = download::fetch_to(&target, &download::downloads_dir()).await {
                    let _ = tauri_plugin_opener::reveal_item_in_dir(&path);
                }
            });
            return NewWindowResponse::Deny;
        }
        // A topic tab: one per topic, brought forward when already open. An
        // about:blank window is a topic tab whose topic is not known yet (it is
        // opened inside the click, then pointed at the topic: openTopicTabAfter).
        let key = if same_origin { topic_tab_key(&url) } else { None };
        let blank = url.as_str() == "about:blank";
        if let Some(key) = &key {
            for w in handle.webview_windows().values() {
                if w.url().ok().as_ref().and_then(topic_tab_key).as_deref() == Some(key.as_str()) {
                    let _ = w.set_focus();
                    return NewWindowResponse::Deny;
                }
            }
        }
        if key.is_some() || blank || same_origin {
            let tab = key.is_some() || blank;
            let label = format!("{}{}", if tab { "topic-" } else { "w" }, WINDOW_SEQ.fetch_add(1, Ordering::Relaxed));
            let mut builder = WebviewWindowBuilder::new(&handle, label, WebviewUrl::External(url.clone()))
                .window_features(features)
                .title("Clodia")
                .on_navigation(|_url| true)
                .on_new_window(new_window_handler(handle.clone(), origin.clone()))
                .on_document_title_changed(|w, title| {
                    let _ = w.set_title(&title);
                });
            if tab {
                builder = tabbed(builder);
            }
            return match builder.build() {
                Ok(window) => {
                    if tab {
                        add_as_tab(&handle, &window);
                    }
                    NewWindowResponse::Create { window }
                }
                Err(_) => NewWindowResponse::Deny,
            };
        }
        let _ = tauri_plugin_opener::open_url(url.as_str(), None::<&str>);
        NewWindowResponse::Deny
    }
}

/// Home and the topic tabs share it, so macOS groups them as tabs.
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
const TABBING_ID: &str = "clodia";

/// `builder` with the shared tabbing identifier. Only macOS has window tabs
/// (and the builder method); elsewhere the builder is returned unchanged.
fn tabbed<'a, R: tauri::Runtime, M: Manager<R>>(
    builder: WebviewWindowBuilder<'a, R, M>,
) -> WebviewWindowBuilder<'a, R, M> {
    #[cfg(target_os = "macos")]
    return builder.tabbing_identifier(TABBING_ID);
    #[cfg(not(target_os = "macos"))]
    builder
}

pub fn run() {
    let data_dir = config::data_dir();
    let start = prepare(&data_dir);
    let backends = match &start {
        Start::FrontDoor { backends, .. } => backends.clone(),
        Start::Problem(_) => None,
    };
    let menu_backends = backends.clone();

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_opener::init())
        // "Open at Login" (#749): a LaunchAgent on macOS, off until chosen.
        .plugin(tauri_plugin_autostart::init(tauri_plugin_autostart::MacosLauncher::LaunchAgent, None))
        .setup(move |app| {
            let handle = app.handle().clone();
            let _ = APP.set(handle.clone());
            // The standard menu (Edit keeps copy and paste working in the web
            // view) plus "Check for Updates…" in the app menu (#756).
            let menu = tauri::menu::Menu::default(app.handle())?;
            let check = tauri::menu::MenuItemBuilder::with_id("check-updates", "Check for Updates…").build(app)?;
            if let Some(tauri::menu::MenuItemKind::Submenu(first)) = menu.items()?.into_iter().next() {
                first.insert(&check, 1)?;
                {
                    use tauri_plugin_autostart::ManagerExt;
                    let on = app.autolaunch().is_enabled().unwrap_or(false);
                    let login = tauri::menu::CheckMenuItemBuilder::with_id("open-at-login", "Open at Login")
                        .checked(on)
                        .build(app)?;
                    first.insert(&login, 2)?;
                }
                if menu_backends.is_some() {
                    // Native backends (#749): restart them once the turns in flight end.
                    let restart = tauri::menu::MenuItemBuilder::with_id("restart-backends", "Restart Backends").build(app)?;
                    first.insert(&restart, 3)?;
                }
            }
            app.set_menu(menu)?;
            let restart_target = menu_backends.clone();
            app.on_menu_event(move |app, event| {
                if event.id() == "open-at-login" {
                    use tauri_plugin_autostart::ManagerExt;
                    let launcher = app.autolaunch();
                    let _ = if launcher.is_enabled().unwrap_or(false) { launcher.disable() } else { launcher.enable() };
                }
                if event.id() == "restart-backends" {
                    if let Some(h) = &restart_target {
                        h.send(supervisor::Cmd::RestartGuarded);
                    }
                }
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
                Start::FrontDoor { port, secret, .. } => {
                    let origin = format!("http://127.0.0.1:{port}");
                    (Url::parse(&format!("{origin}/__clodia/launch?k={secret}"))?, Some(origin))
                }
                Start::Problem(msg) => (problem_page(msg), None),
            };
            // The main window is the Home tab: the full shell, and the way back
            // to the navbar from the topic tabs (clodia-platform#777).
            tabbed(WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url)))
                .title("Home")
                .inner_size(1280.0, 860.0)
                .min_inner_size(720.0, 480.0)
                // Top-level navigation stays allowed: the MCP OAuth flow leaves
                // and returns in the same tab (clodia-platform#755).
                .on_navigation(|_url| true)
                .on_new_window(new_window_handler(handle.clone(), origin))
                .build()?;
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing Home quits the app, topic tabs and popups included.
            if window.label() == "main" {
                if let tauri::WindowEvent::CloseRequested { .. } = event {
                    window.app_handle().exit(0);
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building the Clodia desktop app")
        .run(move |_app, event| {
            // Quitting stops the native backends and the CLIs they spawned (#749).
            if let tauri::RunEvent::Exit = event {
                if let Some(h) = &backends {
                    tauri::async_runtime::block_on(h.stop(std::time::Duration::from_secs(15)));
                }
            }
        });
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
    fn topic_tab_keys() {
        let k = |u: &str| topic_tab_key(&Url::parse(u).unwrap());
        assert_eq!(k("http://127.0.0.1:7842/topics/SEAL-1/acme?tab=1"), Some("/topics/SEAL-1/acme".into()));
        assert_eq!(k("http://127.0.0.1:7842/topics/SEAL-1/acme/?tab=1#m-3"), Some("/topics/SEAL-1/acme".into()));
        assert_eq!(k("http://127.0.0.1:7842/topics/SEAL-1/a%20b?tab=1"), Some("/topics/SEAL-1/a b".into()));
        assert_eq!(k("http://127.0.0.1:7842/topics/SEAL-1/acme"), None);
        assert_eq!(k("http://127.0.0.1:7842/topics?tab=1"), None);
        assert_eq!(k("http://127.0.0.1:7842/topics/SEAL-1/acme/download?tab=1"), None);
        assert_eq!(k("http://127.0.0.1:7842/preview/SEAL-1/acme?tab=1"), None);
    }

    #[test]
    fn the_problem_page_is_a_data_url_with_the_message() {
        let u = problem_page("Port 7842 <busy>");
        assert_eq!(u.scheme(), "data");
        assert!(u.as_str().contains("Port%207842"));
        assert!(!u.as_str().contains("<busy>"));
    }
}
