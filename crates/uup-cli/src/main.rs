use clap::{Parser, Subcommand};
use std::fs;
use std::path::PathBuf;
use uup_core::{
    Architecture, SelectionEdition, SelectionMetadata, UpdateSelection, SCHEMA_VERSION,
};
use uup_metadata::{MetadataError, UupDumpClient};

#[derive(Parser)]
#[command(name = "uup", version, about = "UUP media creation engine CLI")]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Search public UUP update metadata.
    Search {
        query: Option<String>,
        #[arg(long, default_value = "arm64")]
        arch: String,
        #[arg(long, default_value_t = 20)]
        limit: usize,
    },
    /// Show language, edition and capability metadata for an update ID.
    Info {
        #[arg(long)]
        id: String,
        #[arg(long, default_value = "en-us")]
        lang: String,
    },
    /// Resolve metadata and write schema-shaped selection/payload manifests.
    Plan {
        #[arg(long)]
        id: String,
        #[arg(long, default_value = "en-us")]
        lang: String,
        #[arg(long, default_value = "core,professional")]
        editions: String,
        #[arg(long)]
        arch: Option<String>,
        #[arg(long)]
        build: Option<String>,
        #[arg(long)]
        selection_out: PathBuf,
        #[arg(long)]
        manifest_out: PathBuf,
        /// Omit signed download URLs from the payload manifest.
        #[arg(long)]
        redact_urls: bool,
        #[arg(long)]
        no_virtual: bool,
        #[arg(long)]
        no_cleanup: bool,
    },
}

fn parse_arch(value: &str) -> Result<Architecture, MetadataError> {
    Architecture::from_uup(value)
        .ok_or_else(|| MetadataError::Unsupported(format!("unknown architecture {value}")))
}

fn main() {
    if let Err(error) = run() {
        eprintln!("error: {error}");
        std::process::exit(1);
    }
}

fn run() -> Result<(), MetadataError> {
    let cli = Cli::parse();
    let client = UupDumpClient::production();
    match cli.command {
        Command::Search { query, arch, limit } => {
            let arch = parse_arch(&arch)?;
            for build in client
                .list_builds(query.as_deref().unwrap_or(""), Some(arch))?
                .into_iter()
                .take(limit)
            {
                println!(
                    "{}  {:6} {:12} {}",
                    build.uuid, build.arch, build.build, build.title
                );
            }
        }
        Command::Info { id, lang } => {
            let lang = lang.to_ascii_lowercase();
            let langs = client.list_languages(&id)?;
            let editions = client.list_editions(&id, &lang)?;
            println!("languages: {}", langs.languages.join(", "));
            println!(
                "appx_present: {}",
                langs
                    .appx_present
                    .map(|v| v.to_string())
                    .unwrap_or_else(|| "unknown".into())
            );
            if let Some(info) = langs.update_info {
                println!(
                    "update: {}",
                    serde_json::to_string_pretty(&info).unwrap_or_default()
                );
            }
            println!("editions for {lang}: {}", editions.editions.join(", "));
        }
        Command::Plan {
            id,
            lang,
            editions,
            arch,
            build,
            selection_out,
            manifest_out,
            redact_urls,
            no_virtual,
            no_cleanup,
        } => {
            let lang = lang.to_ascii_lowercase();
            let editions = editions
                .split(',')
                .map(|v| v.trim().to_string())
                .filter(|v| !v.is_empty())
                .collect::<Vec<_>>();
            if editions.is_empty() {
                return Err(MetadataError::Unsupported(
                    "at least one edition is required".into(),
                ));
            }
            let langs = client.list_languages(&id)?;
            if !langs
                .languages
                .iter()
                .any(|v| v.eq_ignore_ascii_case(&lang))
            {
                return Err(MetadataError::Unsupported(format!(
                    "language {lang} is not available for this update"
                )));
            }
            let info_arch = langs
                .update_info
                .as_ref()
                .and_then(|v| v.get("arch"))
                .and_then(|v| v.as_str());
            let arch = match (arch.as_deref(), info_arch) {
                (Some(requested), _) => parse_arch(requested)?,
                (None, Some(found)) => parse_arch(found)?,
                (None, None) => {
                    return Err(MetadataError::InvalidResponse(
                        "update architecture unavailable; pass --arch".into(),
                    ))
                }
            };
            if let Some(requested_build) = build.as_deref() {
                let actual = langs
                    .update_info
                    .as_ref()
                    .and_then(|v| v.get("build"))
                    .and_then(|v| v.as_str());
                if let Some(actual) = actual {
                    if actual != requested_build {
                        return Err(MetadataError::Unsupported(format!(
                            "update build is {actual}, not {requested_build}"
                        )));
                    }
                }
            }
            let available = client.list_editions(&id, &lang)?;
            for edition in &editions {
                if !available
                    .editions
                    .iter()
                    .any(|v| v.eq_ignore_ascii_case(edition))
                {
                    return Err(MetadataError::Unsupported(format!(
                        "edition {edition} is not available for {lang}"
                    )));
                }
            }
            let selection = UpdateSelection {
                schema_version: SCHEMA_VERSION,
                update_id: id.clone(),
                product: langs
                    .update_info
                    .as_ref()
                    .and_then(|v| v.get("title"))
                    .and_then(|v| v.as_str())
                    .map(str::to_string),
                channel: langs
                    .update_info
                    .as_ref()
                    .and_then(|v| v.get("ring"))
                    .and_then(|v| v.as_str())
                    .map(str::to_string),
                build: langs
                    .update_info
                    .as_ref()
                    .and_then(|v| v.get("build"))
                    .and_then(|v| v.as_str())
                    .map(str::to_string),
                revision: None,
                architecture: arch,
                language: lang.clone(),
                metadata: SelectionMetadata {
                    retrieved_at: chrono::Utc::now().to_rfc3339(),
                    source: "uupdump".to_string(),
                    expires_at: None,
                    notes: None,
                },
                editions: editions
                    .iter()
                    .map(|edition| SelectionEdition {
                        id: edition.clone(),
                        name: available
                            .editions
                            .iter()
                            .find(|v| v.eq_ignore_ascii_case(edition))
                            .and_then(|key| {
                                available.fancy_names.get(&key.to_uppercase()).cloned()
                            }),
                        virtual_edition: None,
                    })
                    .collect(),
                virtual_editions: Some(!no_virtual),
                cleanup: Some(!no_cleanup),
            };
            let manifest = client.payload_manifest(&id, arch, &lang, &editions, !redact_urls)?;
            fs::write(
                &selection_out,
                serde_json::to_vec_pretty(&selection)
                    .map_err(|e| MetadataError::InvalidResponse(e.to_string()))?,
            )
            .map_err(|e| {
                MetadataError::InvalidResponse(format!("write {}: {e}", selection_out.display()))
            })?;
            fs::write(
                &manifest_out,
                serde_json::to_vec_pretty(&manifest)
                    .map_err(|e| MetadataError::InvalidResponse(e.to_string()))?,
            )
            .map_err(|e| {
                MetadataError::InvalidResponse(format!("write {}: {e}", manifest_out.display()))
            })?;
            println!("selection written: {}", selection_out.display());
            println!(
                "payload manifest written: {} ({} files{})",
                manifest_out.display(),
                manifest.files.len(),
                if redact_urls { ", URLs redacted" } else { "" }
            );
        }
    }
    Ok(())
}
