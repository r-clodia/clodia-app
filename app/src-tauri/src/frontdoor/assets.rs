//! The web build, embedded in the binary (clodia-platform#755).
//!
//! `web/build` is produced by `npm run build` in `web/` (with
//! `PUBLIC_API_BASE_URL` empty, so the UI calls its own origin). In debug
//! builds rust-embed reads the folder from disk; `allow_missing` lets the crate
//! compile and its tests run before the web is built.

use std::borrow::Cow;
use std::collections::HashMap;

pub struct Asset {
    pub body: Cow<'static, [u8]>,
    pub mime: String,
}

pub trait Assets: Send + Sync {
    fn get(&self, path: &str) -> Option<Asset>;
    fn exists(&self, path: &str) -> bool {
        self.get(path).is_some()
    }
}

#[derive(rust_embed::RustEmbed)]
#[folder = "../../web/build/"]
#[allow_missing = true]
struct WebBuild;

/// The real build, embedded at compile time.
pub struct Embedded;

impl Assets for Embedded {
    fn get(&self, path: &str) -> Option<Asset> {
        WebBuild::get(path).map(|f| Asset { mime: f.metadata.mimetype().to_string(), body: f.data })
    }
    fn exists(&self, path: &str) -> bool {
        WebBuild::get(path).is_some()
    }
}

/// In-memory files, for tests.
#[derive(Default)]
pub struct InMemory(pub HashMap<String, (String, Vec<u8>)>);

impl InMemory {
    pub fn with(mut self, path: &str, mime: &str, body: &[u8]) -> Self {
        self.0.insert(path.to_string(), (mime.to_string(), body.to_vec()));
        self
    }
}

impl Assets for InMemory {
    fn get(&self, path: &str) -> Option<Asset> {
        self.0.get(path).map(|(m, b)| Asset { mime: m.clone(), body: Cow::Owned(b.clone()) })
    }
}

/// `Cache-Control` for a served file: hashed assets are immutable, HTML is
/// always revalidated (a stale shell would point at an old bundle).
pub fn cache_control(path: &str, mime: &str) -> Option<&'static str> {
    if path.starts_with("_app/immutable/") {
        Some("public, max-age=31536000, immutable")
    } else if mime.starts_with("text/html") {
        Some("no-cache")
    } else {
        None
    }
}
