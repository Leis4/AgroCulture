//! Локальная мини-база знаний Fiduce Agro.
//!
//! JSON-файл `knowledge/knowledge_base.json` встраивается в бинарник на этапе
//! компиляции: в автономном приложении нет сетевых запросов и внешних файлов.
//! Каждая статья содержит id, тему, аудиторию, источник, дату обновления,
//! уровень достоверности, содержание, ограничения и ключевые фразы для поиска.

use serde::Deserialize;

#[derive(Deserialize, Clone, Debug)]
pub struct KnowledgeEntry {
    pub id: String,
    pub topic: String,
    pub audience: Vec<String>,
    pub source: String,
    pub updated: String,
    pub confidence: String,
    #[serde(default)]
    pub keywords: Vec<String>,
    pub content: String,
    pub limitations: String,
}

#[derive(Deserialize, Clone, Debug)]
pub struct KnowledgeBase {
    pub version: u32,
    pub updated: String,
    pub note: String,
    pub entries: Vec<KnowledgeEntry>,
}

const RAW: &str = include_str!("../../knowledge/knowledge_base.json");

/// Разобранная при первом обращении база знаний (без паники на битом JSON).
pub fn base() -> Option<&'static KnowledgeBase> {
    static CELL: std::sync::OnceLock<Option<KnowledgeBase>> = std::sync::OnceLock::new();
    CELL.get_or_init(|| serde_json::from_str::<KnowledgeBase>(RAW).ok())
        .as_ref()
}

pub fn entries() -> &'static [KnowledgeEntry] {
    base().map(|b| b.entries.as_slice()).unwrap_or(&[])
}

fn normalized(text: &str) -> String {
    text.to_lowercase()
        .replace('ё', "е")
        .chars()
        .map(|c| if c.is_alphanumeric() { c } else { ' ' })
        .collect::<String>()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

/// Детерминированный поиск по ключевым фразам. Возвращает статью с максимумом
/// совпавших ключей; при равенстве — более раннюю в файле. Слишком короткие
/// запросы (< 2 значимых слов) не ищутся, чтобы не подменять уточнение.
pub fn find(query: &str) -> Option<&'static KnowledgeEntry> {
    let q = normalized(query);
    let words = q.split_whitespace().count();
    if words < 2 {
        return None;
    }
    let padded = format!(" {q} ");
    let mut best: Option<(&KnowledgeEntry, usize)> = None;
    for e in entries() {
        let mut score = 0usize;
        for k in &e.keywords {
            let key = normalized(k);
            if key.is_empty() {
                continue;
            }
            let matched = if key.contains(' ') {
                padded.contains(&format!(" {key} "))
            } else {
                q.split_whitespace()
                    .any(|w| w == key || (key.len() >= 5 && w.starts_with(&key) && w.len() <= key.len() + 3))
            };
            if matched {
                score += if key.contains(' ') { 2 } else { 1 };
            }
        }
        if score > 0 && best.map(|(_, s)| score > s).unwrap_or(true) {
            best = Some((e, score));
        }
    }
    best.map(|(e, _)| e)
}

/// Текст ответа советника со ссылкой на источник и явными ограничениями.
pub fn answer(entry: &KnowledgeEntry) -> String {
    format!(
        "{}: {}\nИсточник: {}. Обновлено: {}. Достоверность: {}.\nОграничения: {}",
        entry.topic, entry.content, entry.source, entry.updated, entry.confidence, entry.limitations
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn knowledge_base_is_valid_and_non_empty() {
        let b = base().expect("knowledge_base.json должен парситься");
        assert!(b.version >= 1);
        assert!(b.entries.len() >= 10);
        for e in &b.entries {
            assert!(!e.id.is_empty() && !e.topic.is_empty());
            assert!(!e.source.is_empty() && !e.updated.is_empty());
            assert!(!e.confidence.is_empty() && !e.content.is_empty());
            assert!(!e.limitations.is_empty());
            assert!(!e.audience.is_empty());
        }
        let mut ids: Vec<_> = b.entries.iter().map(|e| e.id.as_str()).collect();
        ids.sort_unstable();
        ids.dedup();
        assert_eq!(ids.len(), b.entries.len(), "id статей должны быть уникальны");
    }

    #[test]
    fn knowledge_retrieval_is_deterministic_and_grounded() {
        let e = find("Какая кислотность почвы оптимальна?").expect("статья о pH");
        assert_eq!(e.id, "kb_soil_ph");
        assert!(answer(e).contains("Источник:") && answer(e).contains("Ограничения:"));
        let e = find("Что показывает NDVI?").expect("статья об NDVI");
        assert_eq!(e.id, "kb_ndvi");
        assert!(find("фывапролдж").is_none());
        assert!(find("кислотность").is_none(), "одного слова мало для уверенного поиска");
    }
}
