//! clodia-platform#749: the supervisor's policy, and its behaviour with fake
//! children (a few lines of Python that answer /health).

use super::policy::*;
use super::*;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant, SystemTime};

const S: fn(u64) -> Duration = Duration::from_secs;

#[test]
fn backoff_doubles_to_sixty() {
    let mut p = Policy::default();
    let t0 = Instant::now();
    let mut got = vec![];
    // Crashes two minutes apart never reach five in five minutes.
    for i in 0..8u64 {
        match p.on_exit("orchestrator", Some(1), S(10), t0 + S(120 * i)) {
            Decision::Restart(d) => got.push(d.as_secs()),
            other => panic!("unexpected {other:?}"),
        }
    }
    assert_eq!(got, vec![1, 2, 4, 8, 16, 32, 60, 60]);
}

#[test]
fn five_crashes_in_five_minutes_leave_it_down() {
    let mut p = Policy::default();
    let t0 = Instant::now();
    for i in 0..4u64 {
        assert!(matches!(p.on_exit("gateway", Some(1), S(1), t0 + S(i)), Decision::Restart(_)));
    }
    assert!(matches!(p.on_exit("gateway", Some(1), S(1), t0 + S(5)), Decision::GiveUp(m) if m.contains("5 times")));
}

#[test]
fn a_healthy_run_resets_the_backoff() {
    let mut p = Policy::default();
    let t0 = Instant::now();
    p.on_exit("gateway", Some(1), S(1), t0);
    p.on_exit("gateway", Some(1), S(1), t0 + S(1));
    assert_eq!(p.on_exit("gateway", Some(1), S(600), t0 + S(700)), Decision::Restart(S(1)));
}

#[test]
fn port_collisions_move_port_three_times() {
    let mut p = Policy::default();
    let t0 = Instant::now();
    for _ in 0..3 {
        assert_eq!(p.on_exit("gateway", Some(EXIT_ADDR_IN_USE), S(1), t0), Decision::NewPort);
    }
    assert!(matches!(p.on_exit("gateway", Some(EXIT_ADDR_IN_USE), S(1), t0), Decision::GiveUp(_)));
    // A late 98 is an ordinary crash.
    let mut q = Policy::default();
    assert!(matches!(q.on_exit("gateway", Some(EXIT_ADDR_IN_USE), S(30), t0), Decision::Restart(_)));
}

#[test]
fn special_exit_codes() {
    let t0 = Instant::now();
    assert!(matches!(Policy::default().on_exit("orchestrator", Some(78), S(1), t0), Decision::GiveUp(_)));
    assert_eq!(Policy::default().on_exit("gateway", Some(75), S(100), t0), Decision::RestoreSwap);
    assert!(matches!(Policy::default().on_exit("orchestrator", Some(75), S(100), t0), Decision::Restart(_)));
}

#[test]
fn the_wake_gap_detector() {
    let mut g = WakeGap::default();
    let (w, m) = (SystemTime::now(), Instant::now());
    assert_eq!(g.tick(w, m), None);
    assert_eq!(g.tick(w + S(10), m + S(10)), None); // awake
    let slept = g.tick(w + S(10) + S(3600), m + S(20)).unwrap(); // 10 s awake, ~1 h asleep
    assert!(slept >= S(3500));
    assert_eq!(g.tick(w + S(3630), m + S(30)), None);
}

#[test]
fn env_inflight_and_python() {
    let l = Launch { gateway_port: 5001, orchestrator_port: 5002, app_secret: "a".into(), orchestrator_secret: "o".into() };
    let env: std::collections::HashMap<_, _> = child_env(&l, Path::new("/d"), Path::new("/src")).into_iter().collect();
    assert_eq!(env["CLODIA_HOME"], "/d");
    let expected = Path::new("/d").join("run").join("gw.sock");
    assert_eq!(env["CLODIA_GATEWAY_INTERNAL_SOCKET"], expected.to_string_lossy());
    let long = PathBuf::from(format!("/{}", "x".repeat(120)));
    assert!(internal_socket(&long).ends_with("gw.sock"));
    assert!(internal_socket(&long).as_os_str().len() < internal_socket(&long.join("run")).as_os_str().len() + 200);
    assert!(!internal_socket(&long).starts_with(&long));
    assert_eq!(env["CLODIA_BUNDLE_ROOT"], "/src");
    assert_eq!(env["CLODIA_TOOLS_MCP_URL"], "http://127.0.0.1:5001/mcp/");
    assert_eq!(env["SERVER_HOST"], "127.0.0.1");
    assert_eq!(env["CLODIA_ISOLATION_SELFCHECK"], "native");
    assert_eq!(env["CLODIA_ORCH_PORT"], "5002");
    assert!(env["PATH"].starts_with("/opt/homebrew/bin:"));
    assert_eq!(parse_inflight(r#"{"turns_in_flight": 3}"#), Some(3));
    assert_eq!(parse_inflight("nope"), None);
    assert_eq!(new_secret().len(), 64);
    let p = python_for(Path::new("/src"), "gateway", Some(Path::new("/py")));
    assert_eq!(p, PathBuf::from("/py"));
}

// ── fake children (Unix: they need python3 and process groups) ────────────

#[cfg(unix)]
const FAKE: &str = r#"
import http.server, os, sys, subprocess, pathlib, threading
role = sys.argv[1]
d = pathlib.Path(os.environ['FAKE_DIR'])
n = len(list(d.glob(role + '.start.*')))
(d / f'{role}.start.{n}').write_text(str(os.getpid()))
mode = os.environ.get('FAKE_' + role.upper(), 'serve')
if mode == 'fatal':
    sys.exit(78)
if mode == 'swap' and n == 0:
    threading.Timer(1.0, lambda: os._exit(75)).start()
if mode == 'grandchild':
    p = subprocess.Popen(['sleep', '60'])
    (d / f'{role}.gc.{n}').write_text(str(p.pid))
port = int(os.environ['CLODIA_GATEWAY_PORT' if role == 'gateway' else 'CLODIA_ORCH_PORT'])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"turns_in_flight": 0}')
    do_POST = do_GET
    def log_message(self, *a):
        pass
http.server.HTTPServer(('127.0.0.1', port), H).serve_forever()
"#;

#[cfg(unix)]
struct Fake {
    dir: PathBuf,
    fatal: Arc<AtomicUsize>,
    swaps: Arc<AtomicUsize>,
}

#[cfg(unix)]
fn fake(tag: &str, gateway_mode: &str, orch_mode: &str) -> (Fake, Supervisor) {
    let dir = std::env::temp_dir().join(format!("clodia-sup-{tag}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let (fatal, swaps) = (Arc::new(AtomicUsize::new(0)), Arc::new(AtomicUsize::new(0)));
    let (d, gm, om) = (dir.clone(), gateway_mode.to_string(), orch_mode.to_string());
    let sup = Supervisor {
        data_dir: dir.clone(),
        specs: Box::new(move |which, launch| {
            let mut env = child_env(launch, &d, &d);
            env.push(("FAKE_DIR".into(), d.to_string_lossy().into_owned()));
            env.push(("FAKE_GATEWAY".into(), gm.clone()));
            env.push(("FAKE_ORCHESTRATOR".into(), om.clone()));
            ChildSpec {
                program: PathBuf::from("python3"),
                args: vec!["-c".into(), FAKE.into(), which.name().into()],
                cwd: d.clone(),
                env,
            }
        }),
        timing: Timing {
            ready: S(10),
            stop_grace: S(2),
            inflight_max: S(2),
            poll: Duration::from_millis(100),
        },
        on_fatal: {
            let f = fatal.clone();
            Box::new(move |_msg| {
                f.fetch_add(1, Ordering::SeqCst);
            })
        },
        restore_swap: {
            let s = swaps.clone();
            Box::new(move || {
                s.fetch_add(1, Ordering::SeqCst);
            })
        },
        app_log: Arc::new(RotatingLog::new(&dir.join("logs").join("app.log"), 1 << 20, 1)),
        extra_env: vec![],
    };
    (Fake { dir, fatal, swaps }, sup)
}

#[cfg(unix)]
fn starts(dir: &Path, role: &str) -> usize {
    std::fs::read_dir(dir)
        .map(|r| r.filter_map(|e| e.ok()).filter(|e| e.file_name().to_string_lossy().starts_with(&format!("{role}.start."))).count())
        .unwrap_or(0)
}

#[cfg(unix)]
fn pid_of(dir: &Path, file: &str) -> Option<u32> {
    std::fs::read_to_string(dir.join(file)).ok()?.trim().parse().ok()
}

#[cfg(unix)]
async fn until(max: Duration, mut f: impl FnMut() -> bool) -> bool {
    let end = Instant::now() + max;
    while Instant::now() < end {
        if f() {
            return true;
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
    }
    f()
}

#[cfg(unix)]
fn ports() -> (u16, u16) {
    (crate::tunnel::free_port().unwrap(), crate::tunnel::free_port().unwrap())
}

#[cfg(unix)]
fn alive(pid: u32) -> bool {
    // A zombie still answers kill(0): ask ps for its state too.
    let exists = unsafe { libc::kill(pid as libc::pid_t, 0) == 0 };
    exists
        && std::process::Command::new("ps")
            .args(["-o", "stat=", "-p", &pid.to_string()])
            .output()
            .map(|o| !String::from_utf8_lossy(&o.stdout).trim().starts_with('Z') && !o.stdout.is_empty())
            .unwrap_or(false)
}

#[cfg(unix)]
#[tokio::test(flavor = "multi_thread")]
async fn both_start_in_order_on_loopback_and_stop() {
    let (f, sup) = fake("order", "serve", "serve");
    let (g, o) = ports();
    let h = sup.start(g, o);
    assert!(until(S(15), || starts(&f.dir, "orchestrator") == 1).await);
    assert_eq!(local_http("GET", o, "/health", &[]).await.map(|x| x.0), Some(200));
    assert_eq!(read(&h.gateway), format!("http://127.0.0.1:{g}"));
    let (gpid, opid) = (pid_of(&f.dir, "gateway.start.0").unwrap(), pid_of(&f.dir, "orchestrator.start.0").unwrap());
    h.stop(S(10)).await;
    #[cfg(unix)]
    {
        assert!(until(S(5), || !alive(gpid) && !alive(opid)).await);
    }
    let _ = std::fs::remove_dir_all(&f.dir);
}

#[cfg(unix)]
#[tokio::test(flavor = "multi_thread")]
async fn a_killed_orchestrator_is_restarted_and_its_group_dies() {
    let (f, sup) = fake("kill9", "serve", "grandchild");
    let (g, o) = ports();
    let h = sup.start(g, o);
    assert!(until(S(15), || pid_of(&f.dir, "orchestrator.gc.0").is_some()).await);
    let opid = pid_of(&f.dir, "orchestrator.start.0").unwrap();
    let gc = pid_of(&f.dir, "orchestrator.gc.0").unwrap();
    unsafe {
        libc::kill(opid as libc::pid_t, libc::SIGKILL);
    }
    assert!(until(S(15), || starts(&f.dir, "orchestrator") == 2).await, "not restarted");
    assert!(until(S(5), || !alive(gc)).await, "the old group's child survived");
    assert_eq!(starts(&f.dir, "gateway"), 1);
    h.stop(S(10)).await;
    let _ = std::fs::remove_dir_all(&f.dir);
}

#[cfg(unix)]
#[tokio::test(flavor = "multi_thread")]
async fn exit_78_is_not_restarted_and_is_shown() {
    let (f, sup) = fake("fatal", "serve", "fatal");
    let (g, o) = ports();
    let h = sup.start(g, o);
    assert!(until(S(15), || f.fatal.load(Ordering::SeqCst) == 1).await);
    tokio::time::sleep(S(3)).await;
    assert_eq!(starts(&f.dir, "orchestrator"), 1);
    assert_eq!(f.fatal.load(Ordering::SeqCst), 1);
    h.stop(S(10)).await;
    let _ = std::fs::remove_dir_all(&f.dir);
}

#[cfg(unix)]
#[tokio::test(flavor = "multi_thread")]
async fn gateway_exit_75_stops_swaps_and_starts_again() {
    let (f, sup) = fake("swap", "swap", "serve");
    let (g, o) = ports();
    let h = sup.start(g, o);
    assert!(until(S(20), || f.swaps.load(Ordering::SeqCst) == 1).await, "no swap");
    assert!(until(S(20), || starts(&f.dir, "gateway") == 2 && starts(&f.dir, "orchestrator") == 2).await);
    assert_eq!(f.fatal.load(Ordering::SeqCst), 0);
    h.stop(S(10)).await;
    let _ = std::fs::remove_dir_all(&f.dir);
}

#[cfg(unix)]
#[tokio::test(flavor = "multi_thread")]
async fn a_guarded_restart_waits_then_restarts_both() {
    let (f, sup) = fake("guarded", "serve", "serve");
    let (g, o) = ports();
    let h = sup.start(g, o);
    assert!(until(S(15), || starts(&f.dir, "orchestrator") == 1).await);
    h.send(Cmd::RestartGuarded);
    assert!(until(S(20), || starts(&f.dir, "gateway") == 2 && starts(&f.dir, "orchestrator") == 2).await);
    h.stop(S(10)).await;
    let _ = std::fs::remove_dir_all(&f.dir);
}

/// The real backends of a source checkout, under the supervisor. Skipped
/// unless `CLODIA_LIVE_SOURCE` names a checkout with both venvs synced:
/// `CLODIA_LIVE_SOURCE=$PWD/../.. cargo test live_native -- --ignored`.
#[cfg(unix)]
#[tokio::test(flavor = "multi_thread")]
#[ignore]
async fn live_native_backends() {
    let Ok(source) = std::env::var("CLODIA_LIVE_SOURCE") else { return };
    let dir = std::env::temp_dir().join(format!("clodia-live-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let fatal = Arc::new(AtomicUsize::new(0));
    let f2 = fatal.clone();
    let sup = Supervisor {
        data_dir: dir.clone(),
        specs: {
            // HOME too: the backends create ~/ClodiaShared, never the real one here.
            let inner = source_specs(PathBuf::from(source), None, dir.clone());
            let home = dir.clone();
            Box::new(move |which, launch| {
                let mut spec = inner(which, launch);
                spec.env.push(("HOME".into(), home.to_string_lossy().into_owned()));
                spec
            })
        },
        timing: Timing { ready: S(90), ..Timing::default() },
        on_fatal: Box::new(move |m| {
            eprintln!("FATAL: {m}");
            f2.fetch_add(1, Ordering::SeqCst);
        }),
        restore_swap: Box::new(|| {}),
        app_log: Arc::new(RotatingLog::new(&dir.join("logs").join("app.log"), 1 << 20, 1)),
        extra_env: vec![],
    };
    let (g, o) = ports();
    let h = sup.start(g, o);
    let ok = until(S(120), || std::fs::read_to_string(dir.join("logs").join("app.log")).map(|t| t.contains("orchestrator ready")).unwrap_or(false)).await;
    assert!(ok, "orchestrator not ready: {}", std::fs::read_to_string(dir.join("logs").join("app.log")).unwrap_or_default());
    // Neither listens outside loopback.
    for port in [g, o] {
        let out = std::process::Command::new("lsof").args(["-nP", &format!("-iTCP:{port}"), "-sTCP:LISTEN"]).output().unwrap();
        let text = String::from_utf8_lossy(&out.stdout);
        assert!(text.contains(&format!("127.0.0.1:{port}")), "{text}");
        assert!(!text.contains(&format!("*:{port}")), "{text}");
    }
    // #751: no internal route on the public port; the socket is 0600.
    assert_eq!(local_http("POST", g, "/internal/mint", &[]).await.map(|x| x.0), Some(404));
    let sock = internal_socket(&dir);
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = std::fs::metadata(&sock).expect("the internal socket exists").permissions().mode() & 0o777;
        assert_eq!(mode, 0o600, "{}", sock.display());
    }
    // kill -9 of the orchestrator: restarted.
    let pid = std::process::Command::new("lsof").args(["-t", "-nP", &format!("-iTCP:{o}"), "-sTCP:LISTEN"]).output().unwrap();
    let pid: i32 = String::from_utf8_lossy(&pid.stdout).lines().next().unwrap().trim().parse().unwrap();
    unsafe {
        libc::kill(pid, libc::SIGKILL);
    }
    let back = until(S(120), || std::fs::read_to_string(dir.join("logs").join("app.log")).map(|t| t.matches("orchestrator ready").count() >= 2).unwrap_or(false)).await;
    assert!(back, "orchestrator not restarted");
    assert_eq!(fatal.load(Ordering::SeqCst), 0);
    h.stop(S(20)).await;
    let _ = std::fs::remove_dir_all(&dir);
}
