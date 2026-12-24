//! Display text only. Settings, profiles and codes of keys stay the same in every language.
//! table.json comes from src/languages.py of the Python version, extra.json holds what only this
//! version says. Russian stands first, it is the key. build.rs makes the words of the window
//! out of the same files.
use std::collections::HashMap;
use std::sync::LazyLock;
use std::sync::atomic::{AtomicUsize, Ordering};

use crate::fx::Effect;

pub const NAMES: [&str; 8] = ["Русский", "English", "Polski", "Deutsch", "Français", "Español", "Suomi", "Italiano"];
pub const CODES: [&str; 8] = ["ru", "en", "pl", "de", "fr", "es", "fi", "it"];

static CURRENT: AtomicUsize = AtomicUsize::new(0);
static TABLE: LazyLock<HashMap<String, [String; 8]>> = LazyLock::new(|| {
    let files = [include_str!("../lang/table.json"), include_str!("../lang/extra.json")];
    let rows = files.iter().flat_map(|text| serde_json::from_str::<Vec<[String; 8]>>(text).unwrap_or_default());
    rows.map(|row| (row[0].clone(), row)).collect()
});

pub fn index() -> usize {
    CURRENT.load(Ordering::Relaxed)
}

pub fn name() -> &'static str {
    NAMES[index()]
}

/// Everything that is shown from now on is in this language.
pub fn choose(n: usize) {
    CURRENT.store(n.min(NAMES.len() - 1), Ordering::Relaxed);
    let _ = slint::select_bundled_translation(if n == 0 { "" } else { CODES[index()] });
}

/// The language of Windows if it is one of these, else English
pub fn usual() -> usize {
    let wanted = crate::system::languages();
    wanted.iter().find_map(|name| CODES.iter().position(|code| name.starts_with(code))).unwrap_or(1)
}

fn look(text: &str, language: usize) -> Option<&'static str> {
    TABLE.get(text).map(|row| row[language].as_str())
}

/// The text in the language of the window. Unknown text stays as it is.
pub fn tr(text: &str) -> &str {
    match index() {
        0 => text,
        n => look(text, n).unwrap_or(text),
    }
}

fn whole(text: &str, language: usize) -> String {
    if let Some(found) = look(text, language) {
        return found.into();
    }
    for gap in ["   ·   ", " · "] {
        if text.contains(gap) {
            return text.split(gap).map(|part| whole(part, language)).collect::<Vec<_>>().join(gap);
        }
    }
    text.into()
}

/// The same for text that is put together: every part between the dots on its own
pub fn say(text: &str) -> String {
    if index() == 0 { text.into() } else { whole(text, index()) }
}

/// What an effect looks like
pub fn about(effect: &Effect) -> &'static str {
    if index() == 0 { effect.about } else { tr(effect.id) }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::effects::{EFFECTS, GROUPS, MIXES, PALETTES, SOLID, STOCK};
    use crate::fx::Kind;

    fn missing<'a>(texts: impl IntoIterator<Item = &'a str>) -> Vec<&'a str> {
        let russian = |text: &str| text.chars().any(|c| ('А'..='ё').contains(&c));
        texts.into_iter().filter(|text| russian(text) && look(text, 1).is_none()).collect()
    }

    /// The text after every `before`, up to the end of the string
    fn after<'a>(code: &'a str, before: &str) -> Vec<&'a str> {
        code.split(before).skip(1).filter_map(|rest| rest.split('"').next()).collect()
    }

    #[test]
    fn the_table_is_whole() {
        assert!(TABLE.len() > 1000, "{}", TABLE.len());
        assert!(TABLE.values().all(|row| row.iter().all(|text| !text.is_empty())));
        assert_eq!((tr("Отмена"), look("Отмена", 1)), ("Отмена", Some("Cancel")));
        assert_eq!(whole("Файл сохранён · Мой", 1), format!("{} · Мой", look("Файл сохранён", 1).unwrap()));
        assert_eq!(whole("a   ·   Отмена", 3), "a   ·   Abbrechen");
    }

    #[test]
    fn every_word_of_the_window_is_known() {
        let mut seen = 0;
        for file in std::fs::read_dir("ui").unwrap().flatten().filter(|file| file.path().extension().is_some_and(|end| end == "slint")) {
            let code = std::fs::read_to_string(file.path()).unwrap();
            let code: String = code.lines().filter(|line| !line.trim_start().starts_with("//")).collect::<Vec<_>>().join("\n");
            let words = after(&code, "@tr(\"");
            seen += words.len();
            assert_eq!(missing(words), Vec::<&str>::new(), "{:?}", file.path());
            // Whole words outside of @tr would stay Russian. Single letters are shortcuts.
            let mut before = "";
            for (n, part) in code.split('"').enumerate() {
                let russian = part.chars().any(|c| ('А'..='ё').contains(&c)) && part.chars().count() > 1;
                assert!(n % 2 == 0 || !russian || before.ends_with("@tr("), "{:?}: {part}", file.path());
                before = part;
            }
        }
        assert!(seen > 300, "{seen}");
    }

    #[test]
    fn everything_the_code_says_is_known() {
        for file in std::fs::read_dir("src").unwrap().flatten() {
            let code = std::fs::read_to_string(file.path()).unwrap();
            let code = code.split("#[cfg(test)]\nmod tests").next().unwrap();
            for before in ["tr(\"", "notify(app, \"", "notify(&app, \"", "Err(\"", "Refused(\"", "Failed(\"", "note: \"", "label: \""] {
                let found: Vec<&str> = after(code, before).into_iter().flat_map(|text| text.split(" · ")).filter(|text| !text.contains(['{', '\\'])).collect();
                assert_eq!(missing(found), Vec::<&str>::new(), "{:?} {before}", file.path());
            }
        }
    }

    #[test]
    fn effects_and_keys_have_names() {
        let effects = || EFFECTS.iter().chain([&SOLID]);
        assert_eq!(missing(effects().map(|effect| effect.name)), Vec::<&str>::new());
        assert!(EFFECTS.iter().all(|effect| look(effect.id, 1).is_some()));
        assert_eq!(missing(GROUPS.iter().copied().chain(STOCK.iter().map(|s| s.0)).chain(PALETTES.iter().map(|p| p.0)).chain(MIXES.iter().map(|m| m.0))), Vec::<&str>::new());
        for param in effects().flat_map(|effect| effect.params) {
            let options = match param.kind {
                Kind::Choice(options) => options,
                Kind::Slider(_, _, unit) => &[unit.trim_ascii()][..],
                Kind::Toggle => &[],
            };
            assert_eq!(missing(options.iter().copied().chain([param.label])), Vec::<&str>::new());
        }
        for (group, entries) in crate::codes::CATALOG {
            assert_eq!(missing(entries.iter().map(|entry| entry.1).chain([group])), Vec::<&str>::new());
        }
        assert_eq!(missing(crate::codes::NAMES.iter().map(|entry| entry.1)), Vec::<&str>::new());
    }
}
