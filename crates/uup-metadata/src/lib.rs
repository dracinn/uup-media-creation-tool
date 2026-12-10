use serde::Deserialize;
use serde_json::Value;
use std::collections::BTreeMap;
use std::time::Duration;
use thiserror::Error;
use uup_core::{classify_filename, Architecture, PayloadFile, PayloadManifest, SCHEMA_VERSION};

pub const DEFAULT_API_BASE: &str = "https://api.uupdump.net";
pub const DEFAULT_SITE_BASE: &str = "https://uupdump.net";
pub const USER_AGENT: &str = "uup-media-creation-tool/0.1";

#[derive(Debug, Error)]
pub enum MetadataError {
    #[error("network request failed: {0}")]
    Network(String),
    #[error("invalid metadata response: {0}")]
    InvalidResponse(String),
    #[error("uupdump error: {0}")]
    Service(String),
    #[error("unsupported selection: {0}")]
    Unsupported(String),
}

pub trait Fetcher {
    fn get(&self, url: &str) -> Result<String, MetadataError>;
}

pub struct UreqFetcher {
    agent: ureq::Agent,
}

impl Default for UreqFetcher {
    fn default() -> Self {
        Self {
            agent: ureq::AgentBuilder::new()
                .timeout_connect(Duration::from_secs(20))
                .timeout_read(Duration::from_secs(60))
                .build(),
        }
    }
}

impl Fetcher for UreqFetcher {
    fn get(&self, url: &str) -> Result<String, MetadataError> {
        let mut last = None;
        for attempt in 0..4 {
            match self.agent.get(url).set("User-Agent", USER_AGENT).call() {
                Ok(response) => {
                    return response
                        .into_string()
                        .map_err(|e| MetadataError::Network(e.to_string()));
                }
                Err(error) => {
                    let retry_after = match &error {
                        ureq::Error::Status(_, response) => response
                            .header("Retry-After")
                            .and_then(|v| v.parse::<u64>().ok())
                            .unwrap_or(0),
                        _ => 0,
                    };
                    last = Some(error);
                    if attempt != 3 {
                        let backoff = retry_after.clamp(2, 20).max(2 * (attempt + 1) as u64);
                        std::thread::sleep(Duration::from_secs(backoff));
                    }
                }
            }
        }
        Err(MetadataError::Network(format!(
            "{url}: {}",
            last.map(|e| e.to_string())
                .unwrap_or_else(|| "unknown error".into())
        )))
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct BuildInfo {
    pub title: String,
    pub build: String,
    pub arch: String,
    pub created: u64,
    pub uuid: String,
}

#[derive(Debug, Clone)]
pub struct LanguageInfo {
    pub languages: Vec<String>,
    pub fancy_names: BTreeMap<String, String>,
    pub appx_present: Option<bool>,
    pub update_info: Option<Value>,
}

#[derive(Debug, Clone)]
pub struct EditionInfo {
    pub editions: Vec<String>,
    pub fancy_names: BTreeMap<String, String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ApiFile {
    pub url: String,
    pub sha1: String,
    pub sha256: Option<String>,
    pub size: String,
    pub uuid: Option<String>,
    pub expire: Option<u64>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Aria2Entry {
    pub url: String,
    pub out: String,
    pub sha1: String,
}

pub struct UupDumpClient<F> {
    api_base: String,
    site_base: String,
    fetcher: F,
}

impl UupDumpClient<UreqFetcher> {
    pub fn production() -> Self {
        UupDumpClient::new(DEFAULT_API_BASE, DEFAULT_SITE_BASE, UreqFetcher::default())
    }
}

impl<F: Fetcher> UupDumpClient<F> {
    pub fn new(api_base: &str, site_base: &str, fetcher: F) -> Self {
        Self {
            api_base: api_base.trim_end_matches('/').to_string(),
            site_base: site_base.trim_end_matches('/').to_string(),
            fetcher,
        }
    }

    fn url(base: &str, endpoint: &str, params: &[(&str, &str)]) -> String {
        let mut out = format!("{}/{}", base, endpoint);
        if !params.is_empty() {
            out.push('?');
            out.push_str(
                &params
                    .iter()
                    .map(|(k, v)| format!("{}={}", percent_encode(k), percent_encode(v)))
                    .collect::<Vec<_>>()
                    .join("&"),
            );
        }
        out
    }

    fn api_value(&self, endpoint: &str, params: &[(&str, &str)]) -> Result<Value, MetadataError> {
        let url = Self::url(&self.api_base, endpoint, params);
        let text = self.fetcher.get(&url)?;
        let json: Value = serde_json::from_str(&text)
            .map_err(|e| MetadataError::InvalidResponse(format!("{endpoint}: not json: {e}")))?;
        let response = json.get("response").cloned().ok_or_else(|| {
            MetadataError::InvalidResponse(format!("{endpoint}: missing response object"))
        })?;
        if let Some(error) = response.get("error").and_then(Value::as_str) {
            return Err(MetadataError::Service(error.to_string()));
        }
        Ok(response)
    }

    pub fn list_builds(
        &self,
        search: &str,
        arch: Option<Architecture>,
    ) -> Result<Vec<BuildInfo>, MetadataError> {
        let response = self.api_value("listid.php", &[("search", search), ("sortByDate", "1")])?;
        let builds_value = response
            .get("builds")
            .ok_or_else(|| MetadataError::InvalidResponse("listid: missing builds".into()))?;
        let values = match builds_value {
            Value::Object(map) => map.values().cloned().collect::<Vec<_>>(),
            Value::Array(items) => items.clone(),
            _ => {
                return Err(MetadataError::InvalidResponse(
                    "listid: builds is not a collection".into(),
                ))
            }
        };
        let mut builds = values
            .into_iter()
            .map(serde_json::from_value)
            .collect::<Result<Vec<BuildInfo>, _>>()
            .map_err(|e| MetadataError::InvalidResponse(format!("listid build shape: {e}")))?;
        if let Some(arch) = arch {
            builds.retain(|b| b.arch.eq_ignore_ascii_case(arch.uup_name()));
        }
        Ok(builds)
    }

    pub fn list_languages(&self, update_id: &str) -> Result<LanguageInfo, MetadataError> {
        let response = self.api_value("listlangs.php", &[("id", update_id)])?;
        let languages =
            serde_json::from_value(response.get("langList").cloned().unwrap_or(Value::Null))
                .map_err(|e| MetadataError::InvalidResponse(format!("listlangs langList: {e}")))?;
        let fancy_names = serde_json::from_value(
            response
                .get("langFancyNames")
                .cloned()
                .unwrap_or_else(|| Value::Object(Default::default())),
        )
        .unwrap_or_default();
        Ok(LanguageInfo {
            languages,
            fancy_names,
            appx_present: response.get("appxPresent").and_then(Value::as_bool),
            update_info: response.get("updateInfo").cloned(),
        })
    }

    pub fn list_editions(
        &self,
        update_id: &str,
        language: &str,
    ) -> Result<EditionInfo, MetadataError> {
        let response =
            self.api_value("listeditions.php", &[("id", update_id), ("lang", language)])?;
        let editions =
            serde_json::from_value(response.get("editionList").cloned().unwrap_or(Value::Null))
                .map_err(|e| {
                    MetadataError::InvalidResponse(format!("listeditions editionList: {e}"))
                })?;
        let fancy_names = serde_json::from_value(
            response
                .get("editionFancyNames")
                .cloned()
                .unwrap_or_else(|| Value::Object(Default::default())),
        )
        .unwrap_or_default();
        Ok(EditionInfo {
            editions,
            fancy_names,
        })
    }

    pub fn get_files(
        &self,
        update_id: &str,
        language: &str,
        edition: &str,
    ) -> Result<BTreeMap<String, ApiFile>, MetadataError> {
        let response = self.api_value(
            "get.php",
            &[("id", update_id), ("lang", language), ("edition", edition)],
        )?;
        serde_json::from_value(response.get("files").cloned().unwrap_or(Value::Null))
            .map_err(|e| MetadataError::InvalidResponse(format!("get files shape: {e}")))
    }

    pub fn aria2_script(
        &self,
        update_id: &str,
        language: &str,
        editions: &[String],
    ) -> Result<String, MetadataError> {
        let edition = editions.join(";");
        let url = Self::url(
            &self.site_base,
            "get.php",
            &[
                ("id", update_id),
                ("pack", language),
                ("edition", &edition),
                ("aria2", "2"),
            ],
        );
        let text = self.fetcher.get(&url)?;
        if let Some(line) = text.lines().find(|l| l.starts_with("#UUPDUMP_ERROR:")) {
            return Err(MetadataError::Service(
                line.trim_start_matches("#UUPDUMP_ERROR:")
                    .trim()
                    .to_string(),
            ));
        }
        if parse_aria2_script(&text).is_empty() {
            return Err(MetadataError::InvalidResponse(
                "aria2 script contained no files".into(),
            ));
        }
        Ok(text)
    }

    pub fn payload_manifest(
        &self,
        update_id: &str,
        architecture: Architecture,
        language: &str,
        editions: &[String],
        include_urls: bool,
    ) -> Result<PayloadManifest, MetadataError> {
        let mut merged = BTreeMap::<String, ApiFile>::new();
        for edition in editions {
            for (name, file) in self.get_files(update_id, language, edition)? {
                merged.entry(name).or_insert(file);
            }
        }
        let entries = parse_aria2_script(&self.aria2_script(update_id, language, editions)?);
        let files = entries
            .into_iter()
            .map(|entry| {
                let api = merged.get(&entry.out);
                let size_bytes = api
                    .and_then(|f| f.size.parse::<u64>().ok())
                    .filter(|size| *size > 0)
                    .ok_or_else(|| {
                        MetadataError::InvalidResponse(format!(
                            "no positive size metadata for {}",
                            entry.out
                        ))
                    })?;
                if let Some(api) = api {
                    if !api.sha1.eq_ignore_ascii_case(&entry.sha1) {
                        return Err(MetadataError::InvalidResponse(format!(
                            "sha1 mismatch for {} between API and aria2 metadata",
                            entry.out
                        )));
                    }
                }
                Ok(PayloadFile {
                    name: entry.out.clone(),
                    size_bytes,
                    sha1: entry.sha1.clone(),
                    sha256: api.and_then(|f| f.sha256.clone()),
                    uuid: api.and_then(|f| f.uuid.clone()),
                    classification: classify_filename(&entry.out),
                    download_url: include_urls.then(|| entry.url.clone()),
                    url_expires_epoch: api.and_then(|f| f.expire),
                })
            })
            .collect::<Result<Vec<_>, _>>()?;
        Ok(PayloadManifest {
            schema_version: SCHEMA_VERSION,
            update_id: update_id.to_string(),
            architecture,
            language: language.to_string(),
            retrieved_at: chrono::Utc::now().to_rfc3339(),
            files,
        })
    }
}

pub fn parse_aria2_script(script: &str) -> Vec<Aria2Entry> {
    let mut entries = Vec::new();
    let mut url: Option<String> = None;
    let mut out: Option<String> = None;
    let mut sha1: Option<String> = None;
    let mut flush =
        |url: &mut Option<String>, out: &mut Option<String>, sha1: &mut Option<String>| {
            if let (Some(u), Some(o), Some(s)) = (url.take(), out.take(), sha1.take()) {
                entries.push(Aria2Entry {
                    url: u,
                    out: o,
                    sha1: s,
                });
            }
        };
    for line in script.lines() {
        if line.starts_with("http://") || line.starts_with("https://") {
            flush(&mut url, &mut out, &mut sha1);
            url = Some(line.trim().to_string());
        } else if let Some(value) = line.trim_start().strip_prefix("out=") {
            out = Some(value.trim().to_string());
        } else if let Some(value) = line.trim_start().strip_prefix("checksum=sha-1=") {
            sha1 = Some(value.trim().to_string());
        }
    }
    flush(&mut url, &mut out, &mut sha1);
    entries
}

fn percent_encode(value: &str) -> String {
    let mut out = String::new();
    for byte in value.bytes() {
        if byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b'~' | b';') {
            out.push(byte as char);
        } else {
            out.push_str(&format!("%{byte:02X}"));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    struct FakeFetcher {
        responses: HashMap<String, String>,
    }

    impl Fetcher for FakeFetcher {
        fn get(&self, url: &str) -> Result<String, MetadataError> {
            self.responses
                .get(url)
                .cloned()
                .ok_or_else(|| MetadataError::Network(format!("missing fixture for {url}")))
        }
    }

    #[test]
    fn parses_aria2_entries() {
        let script = "https://example.invalid/a\n  out=one.cab\n  checksum=sha-1=0123456789abcdef0123456789abcdef01234567\nhttps://example.invalid/b\n  out=two.esd\n  checksum=sha-1=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n";
        let entries = parse_aria2_script(script);
        assert_eq!(entries.len(), 2);
        assert_eq!(entries[0].out, "one.cab");
        assert_eq!(entries[1].sha1, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa");
    }

    #[test]
    fn parses_build_collection_object() {
        let url = "https://api.invalid/listid.php?search=28000.3779&sortByDate=1";
        let body = r#"{"response":{"builds":{"34":{"title":"Windows 11","build":"28000.3779","arch":"arm64","created":1,"uuid":"35a4876a-3fa8-4b99-8d7c-75d7e13ff8eb"}}}}"#;
        let fetcher = FakeFetcher {
            responses: HashMap::from([(url.into(), body.into())]),
        };
        let client = UupDumpClient::new("https://api.invalid", "https://site.invalid", fetcher);
        let builds = client
            .list_builds("28000.3779", Some(Architecture::Arm64))
            .unwrap();
        assert_eq!(builds[0].uuid, "35a4876a-3fa8-4b99-8d7c-75d7e13ff8eb");
    }

    #[test]
    fn payload_manifest_merges_api_metadata_with_aria2_authority() {
        let id = "35a4876a-3fa8-4b99-8d7c-75d7e13ff8eb";
        let sha = "0123456789abcdef0123456789abcdef01234567";
        let sha256 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        let core_url = format!("https://api.invalid/get.php?id={id}&lang=en-us&edition=core");
        let pro_url =
            format!("https://api.invalid/get.php?id={id}&lang=en-us&edition=professional");
        let aria_url = format!(
            "https://site.invalid/get.php?id={id}&pack=en-us&edition=core;professional&aria2=2"
        );
        let api_body = format!(
            r#"{{"response":{{"files":{{"core_en-us.esd":{{"url":"https://api.invalid/redacted","sha1":"{sha}","sha256":"{sha256}","size":"123","uuid":"09308e7c-65ec-4318-b38d-de3b02f9b116","expire":99}}}}}}}}"#
        );
        let pro_body = format!(
            r#"{{"response":{{"files":{{"multi-only.cab":{{"url":"https://api.invalid/redacted","sha1":"{sha}","sha256":"{sha256}","size":"456","uuid":"09308e7c-65ec-4318-b38d-de3b02f9b116","expire":99}}}}}}}}"#
        );
        let aria_body = format!(
            "https://cdn.invalid/core\n  out=core_en-us.esd\n  checksum=sha-1={sha}\nhttps://cdn.invalid/multi\n  out=multi-only.cab\n  checksum=sha-1={sha}\n"
        );
        let fetcher = FakeFetcher {
            responses: HashMap::from([
                (core_url, api_body),
                (pro_url, pro_body),
                (aria_url, aria_body),
            ]),
        };
        let client = UupDumpClient::new("https://api.invalid", "https://site.invalid", fetcher);
        let editions = vec!["core".to_string(), "professional".to_string()];
        let manifest = client
            .payload_manifest(id, Architecture::Arm64, "en-us", &editions, false)
            .unwrap();
        assert_eq!(manifest.files.len(), 2);
        assert_eq!(manifest.files[0].size_bytes, 123);
        assert_eq!(manifest.files[0].sha256.as_deref(), Some(sha256));
        assert!(manifest.files.iter().all(|f| f.download_url.is_none()));
        assert!(manifest.files.iter().any(|f| f.name == "multi-only.cab"));
    }

    #[test]
    fn filters_architecture() {
        let url = "https://api.invalid/listid.php?search=x&sortByDate=1";
        let body = r#"{"response":{"builds":{"1":{"title":"a","build":"1.1","arch":"amd64","created":1,"uuid":"x"}}}}"#;
        let fetcher = FakeFetcher {
            responses: HashMap::from([(url.into(), body.into())]),
        };
        let client = UupDumpClient::new("https://api.invalid", "https://site.invalid", fetcher);
        assert!(client
            .list_builds("x", Some(Architecture::Arm64))
            .unwrap()
            .is_empty());
        assert_eq!(
            client
                .list_builds("x", Some(Architecture::X64))
                .unwrap()
                .len(),
            1
        );
    }
}
