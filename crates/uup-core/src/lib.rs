use serde::{Deserialize, Serialize};

pub const SCHEMA_VERSION: u32 = 1;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Architecture {
    X86,
    X64,
    Arm64,
}

impl Architecture {
    pub fn from_uup(value: &str) -> Option<Self> {
        match value.to_ascii_lowercase().as_str() {
            "x86" => Some(Self::X86),
            "amd64" | "x64" => Some(Self::X64),
            "arm64" => Some(Self::Arm64),
            _ => None,
        }
    }

    pub fn uup_name(self) -> &'static str {
        match self {
            Self::X86 => "x86",
            Self::X64 => "amd64",
            Self::Arm64 => "arm64",
        }
    }
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum PayloadClassification {
    #[default]
    Unknown,
    Metadata,
    BaseEditionEsd,
    EditionPack,
    LanguagePack,
    FeatureOnDemand,
    Ssu,
    Lcu,
    SafeosDynamicUpdate,
    SetupDynamicUpdate,
    DotnetOrGeneralUpdate,
    Edge,
    VirtualEditionInput,
    StoreAppx,
    Other,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SelectionEdition {
    pub id: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub virtual_edition: Option<bool>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SelectionMetadata {
    pub retrieved_at: String,
    pub source: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub expires_at: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub notes: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct UpdateSelection {
    pub schema_version: u32,
    pub update_id: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub product: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub channel: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub build: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub revision: Option<u32>,
    pub architecture: Architecture,
    pub language: String,
    pub editions: Vec<SelectionEdition>,
    pub metadata: SelectionMetadata,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub virtual_editions: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cleanup: Option<bool>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PayloadFile {
    pub name: String,
    pub size_bytes: u64,
    pub sha1: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub sha256: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub uuid: Option<String>,
    pub classification: PayloadClassification,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub download_url: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub url_expires_epoch: Option<u64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PayloadManifest {
    pub schema_version: u32,
    pub update_id: String,
    pub architecture: Architecture,
    pub language: String,
    pub retrieved_at: String,
    pub files: Vec<PayloadFile>,
}

pub fn classify_filename(name: &str) -> PayloadClassification {
    let n = name.to_ascii_lowercase();
    if n.contains("aggregatedmetadata") {
        PayloadClassification::Metadata
    } else if n.ends_with(".msu") {
        PayloadClassification::Lcu
    } else if n.contains("edge") {
        PayloadClassification::Edge
    } else if n.contains("languagepack") {
        PayloadClassification::LanguagePack
    } else if n.contains("fod-package") || n.contains("optionalfeature") {
        PayloadClassification::FeatureOnDemand
    } else if n.contains("editionpack") {
        PayloadClassification::EditionPack
    } else if n.ends_with(".esd") && (n.starts_with("core_") || n.starts_with("professional_")) {
        PayloadClassification::BaseEditionEsd
    } else if n.contains("appx") || n.contains("store") {
        PayloadClassification::StoreAppx
    } else {
        PayloadClassification::Unknown
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn architecture_accepts_uup_aliases() {
        assert_eq!(Architecture::from_uup("amd64"), Some(Architecture::X64));
        assert_eq!(Architecture::from_uup("arm64"), Some(Architecture::Arm64));
        assert_eq!(Architecture::X64.uup_name(), "amd64");
    }

    #[test]
    fn classification_is_explicitly_unknown_when_uncertain() {
        assert_eq!(
            classify_filename("Windows11.0-KB0000000-arm64.cab"),
            PayloadClassification::Unknown
        );
        assert_eq!(
            classify_filename("core_en-us.esd"),
            PayloadClassification::BaseEditionEsd
        );
    }
}
