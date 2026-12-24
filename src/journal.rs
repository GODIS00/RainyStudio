//! Errors go to a small file next to the settings, so that a complaint can carry more than "it
//! does not work". It holds no key presses, and the user's folder is cut out of the paths.
use std::collections::HashSet;
use std::fs::OpenOptions;
use std::io::Write;
use std::path::PathBuf;
use std::sync::{LazyLock, Mutex, PoisonError};

use crate::{config, system};

pub const NAME: &str = "errors.log";
const LONGEST: u64 = 200_000;

/// Trouble that was written down already. The same one thirty times a second is one line.
static SEEN: LazyLock<Mutex<HashSet<String>>> = LazyLock::new(Mutex::default);

/// The user's folder says who it is. With both kinds of slashes and in any case
fn plain(text: &str, home: &str) -> String {
    if home.is_empty() {
        return text.into();
    }
    let same = |c: char| if c == '/' { '\\' } else { c.to_ascii_lowercase() };
    let (letters, home): (Vec<char>, Vec<char>) = (text.replace("\\\\", "\\").chars().collect(), home.chars().map(same).collect());
    let (mut out, mut at) = (String::new(), 0);
    while at < letters.len() {
        if letters[at..].len() >= home.len() && letters[at..at + home.len()].iter().map(|c| same(*c)).eq(home.iter().copied()) {
            out.push('~');
            at += home.len();
        } else {
            out.push(letters[at]);
            at += 1;
        }
    }
    out
}

pub fn clean(text: &str) -> String {
    plain(text, &std::env::var("USERPROFILE").unwrap_or_default())
}

fn path() -> Option<PathBuf> {
    config::folder().map(|folder| folder.join(NAME))
}

fn write(level: &str, text: &str) {
    let Some(path) = path().filter(|_| !cfg!(any(test, feature = "shot"))) else { return };
    if std::fs::metadata(&path).is_ok_and(|data| data.len() > LONGEST) {
        let _ = std::fs::rename(&path, path.with_extension("log.1"));
    }
    let line = format!("{} {level} {}\n", system::now(), clean(text));
    let file = OpenOptions::new().create(true).append(true).open(path);
    let _ = file.and_then(|mut file| file.write_all(line.as_bytes()));
}

pub fn info(text: &str) {
    write("INFO", text);
}

pub fn error(text: &str) {
    let mut seen = SEEN.lock().unwrap_or_else(PoisonError::into_inner);
    if seen.len() <= 200 && seen.insert(text.into()) {
        write("ERROR", text);
    }
}

/// Also writes down why the program broke, if it ever does.
pub fn start(version: &str) {
    if let Some(folder) = config::folder() {
        let _ = std::fs::create_dir_all(folder);
    }
    info(&format!("Rainy Studio {version} (Rust), Windows {}", system::windows()));
    let usual = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |trouble| {
        write("ERROR", &format!("Unexpected error: {trouble}"));
        usual(trouble);
    }));
}

/// The last lines, for a report
pub fn tail(lines: usize) -> String {
    let text = path().and_then(|path| std::fs::read(path).ok()).unwrap_or_default();
    let text = String::from_utf8_lossy(&text);
    let all: Vec<&str> = text.lines().collect();
    if all.is_empty() { "-".into() } else { all[all.len().saturating_sub(lines)..].join("\n") }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_home_folder_stays_private() {
        let home = "C:\\Users\\Somebody";
        assert_eq!(plain("at C:\\Users\\Somebody\\a.txt", home), "at ~\\a.txt");
        assert_eq!(plain("c:/users/SOMEBODY/a and C:\\\\Users\\\\Somebody", home), "~/a and ~");
        assert_eq!(plain("C:\\Users", home), "C:\\Users");
        assert_eq!(plain("text", ""), "text");
    }
}
