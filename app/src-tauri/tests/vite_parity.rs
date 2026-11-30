//! Every proxy key of `web/vite.config.ts` has a matching row in the front
//! door's table (rules 5–7, clodia-platform#755). A key added to vite without
//! a route here fails this test instead of silently serving the SPA.

use clodia_desktop::frontdoor::routes::{classify, Target};

fn vite_proxy_keys() -> Vec<String> {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../../web/vite.config.ts");
    let src = std::fs::read_to_string(path).expect("web/vite.config.ts");
    let start = src.find("proxy: {").expect("a proxy block");
    let block = &src[start..];
    let mut keys = Vec::new();
    for line in block.lines().skip(1) {
        let t = line.trim();
        if t.starts_with('}') && !t.contains(':') {
            break;
        }
        if let Some(rest) = t.strip_prefix('\'') {
            if let Some(end) = rest.find('\'') {
                if rest[end + 1..].trim_start().starts_with(':') {
                    keys.push(rest[..end].to_string());
                }
            }
        }
    }
    keys
}

#[test]
fn every_vite_proxy_key_is_routed() {
    let keys = vite_proxy_keys();
    assert!(keys.len() >= 9, "parsed only {keys:?}");
    for key in keys {
        let base = key.trim_start_matches('^');
        let sample = if base.ends_with('/') { format!("{base}x") } else { format!("{base}/x") };
        let got = classify("GET", &sample, None, "application/json", true, &|_| false);
        let want = if base.starts_with("/tools") { Target::Tools } else { Target::Orchestrator };
        assert_eq!(got, want, "vite key {key:?} (sample {sample})");
    }
}

#[test]
fn the_rebrand_assets_stay_static_like_the_regex_key() {
    let got = classify("GET", "/clodia-icon-192.png", None, "image/*", true, &|p| p == "clodia-icon-192.png");
    assert_eq!(got, Target::Static("clodia-icon-192.png".into()));
}
