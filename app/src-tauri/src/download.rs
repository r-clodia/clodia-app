//! Signed downloads opened with `window.open` (clodia-platform#755): fetched
//! through the front door and saved to the Downloads folder.

use http_body_util::BodyExt;
use std::path::{Path, PathBuf};

/// The file name from a `Content-Disposition` header: `filename*=UTF-8''…`
/// wins over `filename="…"`. Path separators and control characters are
/// removed, so a server cannot write outside the Downloads folder.
pub fn filename_from_disposition(value: &str) -> Option<String> {
    let mut plain = None;
    let mut extended = None;
    for part in value.split(';').map(str::trim) {
        if let Some(v) = part.strip_prefix("filename*=") {
            let v = v.trim_matches('"');
            let encoded = v.splitn(3, '\'').nth(2).unwrap_or(v);
            extended = Some(percent_decode(encoded));
        } else if let Some(v) = part.strip_prefix("filename=") {
            plain = Some(v.trim_matches('"').to_string());
        }
    }
    extended.or(plain).map(|n| sanitize(&n)).filter(|n| !n.is_empty())
}

fn percent_decode(s: &str) -> String {
    let bytes = s.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let Ok(b) = u8::from_str_radix(&s[i + 1..i + 3], 16) {
                out.push(b);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn sanitize(name: &str) -> String {
    let base = name.rsplit(['/', '\\']).next().unwrap_or(name);
    let cleaned: String = base.chars().filter(|c| !c.is_control()).collect();
    cleaned.trim().trim_start_matches('.').to_string()
}

/// `dir/name`, or `dir/name (2).ext` … when the name is taken.
pub fn unique_path(dir: &Path, name: &str) -> PathBuf {
    let candidate = dir.join(name);
    if !candidate.exists() {
        return candidate;
    }
    let (stem, ext) = match name.rfind('.') {
        Some(i) if i > 0 => (&name[..i], &name[i..]),
        _ => (name, ""),
    };
    (2..).map(|n| dir.join(format!("{stem} ({n}){ext}"))).find(|p| !p.exists()).unwrap()
}

pub fn downloads_dir() -> PathBuf {
    std::env::var_os("HOME")
        .or_else(|| std::env::var_os("USERPROFILE"))
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."))
        .join("Downloads")
}

/// GET `url` (same origin, through the front door) and save it in `dir`.
pub async fn fetch_to(url: &str, dir: &Path) -> Result<PathBuf, String> {
    let client = hyper_util::client::legacy::Client::builder(hyper_util::rt::TokioExecutor::new())
        .build_http::<http_body_util::Empty<bytes_alias::Bytes>>();
    let uri: hyper::Uri = url.parse().map_err(|e| format!("{e}"))?;
    let resp = client.get(uri).await.map_err(|e| format!("{e}"))?;
    if !resp.status().is_success() {
        return Err(format!("HTTP {}", resp.status()));
    }
    let name = resp
        .headers()
        .get(hyper::header::CONTENT_DISPOSITION)
        .and_then(|v| v.to_str().ok())
        .and_then(filename_from_disposition)
        .or_else(|| url.split('?').next().and_then(|p| p.rsplit('/').next()).map(sanitize))
        .filter(|n| !n.is_empty())
        .unwrap_or_else(|| "download".into());
    let body = resp.into_body().collect().await.map_err(|e| format!("{e}"))?.to_bytes();
    std::fs::create_dir_all(dir).map_err(|e| format!("{e}"))?;
    let path = unique_path(dir, &name);
    std::fs::write(&path, &body).map_err(|e| format!("{e}"))?;
    Ok(path)
}

/// `bytes::Bytes`, as re-exported by hyper's body types.
mod bytes_alias {
    pub use axum::body::Bytes;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extended_name_wins_and_is_decoded() {
        let v = "attachment; filename=\"fallback.pdf\"; filename*=UTF-8''Rel%C3%A0zione%20Q3.pdf";
        assert_eq!(filename_from_disposition(v).unwrap(), "Relàzione Q3.pdf");
        assert_eq!(filename_from_disposition("attachment; filename=\"a.txt\"").unwrap(), "a.txt");
        assert_eq!(filename_from_disposition("inline"), None);
    }

    #[test]
    fn a_server_cannot_escape_the_downloads_folder() {
        assert_eq!(filename_from_disposition("attachment; filename=\"../../etc/passwd\"").unwrap(), "passwd");
        assert_eq!(filename_from_disposition("attachment; filename=\"..\\..\\x.bat\"").unwrap(), "x.bat");
        assert_eq!(filename_from_disposition("attachment; filename=\".hidden\"").unwrap(), "hidden");
    }

    #[test]
    fn taken_names_get_a_counter() {
        let dir = std::env::temp_dir().join(format!("clodia-dl-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("a.pdf"), b"x").unwrap();
        assert_eq!(unique_path(&dir, "a.pdf"), dir.join("a (2).pdf"));
        assert_eq!(unique_path(&dir, "b.pdf"), dir.join("b.pdf"));
        let _ = std::fs::remove_dir_all(&dir);
    }
}
