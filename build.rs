use std::{env, fs, path::{Path, PathBuf}, process::Command};

/// Lines of firmware/mix.c that only work inside the keyboard, and what stands there on a PC.
const SWAPS: [(&str, &str); 6] = [
    ("#define TIMER (*(volatile u32 *)0x80140200)", "static u32 host_now;\n#define TIMER host_now"),
    ("#define FRAME_TICKS (SECOND / 30)", "#define FRAME_TICKS 0u"),
    ("#define S ((volatile Shared *)0x82468)", "static Shared host_shared;\n#define S ((volatile Shared *)&host_shared)"),
    (r#"__asm__("fcvt.w.s %0, %1, rne" : "=r"(n) : "f"(x));"#, "n = (int)__builtin_rintf(x);"),
    (r#"__asm__("fcvt.w.s %0, %1, rdn" : "=r"(n) : "f"(x));"#, "n = (int)__builtin_floorf(x);"),
    (r#"} M __attribute__((section(".mix")));"#, "} M;"),
];

fn main() {
    let mut code = fs::read_to_string("firmware/mix.c").expect("firmware/mix.c");
    for (old, new) in SWAPS {
        assert_eq!(code.matches(old).count(), 1, "firmware/mix.c has changed: {old}");
        code = code.replace(old, new);
    }
    let out = env::var("OUT_DIR").expect("OUT_DIR");
    fs::write(Path::new(&out).join("mix_host.c"), code).expect("mix_host.c");
    cc::Build::new()
        .file("firmware/host.c")
        .include(&out)
        .include("firmware")
        .opt_level(2)
        .flag("-ffast-math")
        .flag("-fno-strict-aliasing")
        .warnings(false)
        .flag("-w")
        .compile("effects");
    println!("cargo:rerun-if-changed=firmware");
    println!("cargo:rerun-if-changed=lang");
    let config = slint_build::CompilerConfiguration::new()
        .with_bundled_translations(words(Path::new(&out)))
        .with_default_translation_context(slint_build::DefaultTranslationContext::None);
    slint_build::compile_with_config("ui/app.slint", config).expect("ui/app.slint");
    resource(Path::new(&out));
}

/// The icon and the version Windows shows for the file
fn resource(out: &Path) {
    println!("cargo:rerun-if-changed=ui/logo.ico");
    let version = env::var("CARGO_PKG_VERSION").expect("the version");
    let numbers = ["MAJOR", "MINOR", "PATCH"].map(|part| env::var(format!("CARGO_PKG_VERSION_{part}")).expect("a number")).join(",");
    let icon = fs::canonicalize("ui/logo.ico").expect("ui/logo.ico");
    let icon = icon.display().to_string().trim_start_matches(r"\\?\").replace('\\', "/");
    let text = format!(
        r#"1 ICON "{icon}"
1 VERSIONINFO
FILEVERSION {numbers},0
PRODUCTVERSION {numbers},0
FILEOS 0x40004
FILETYPE 1
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904b0"
    BEGIN
      VALUE "CompanyName", "GODIS00"
      VALUE "FileDescription", "Rainy Studio"
      VALUE "FileVersion", "{version}"
      VALUE "LegalCopyright", "MIT License, GODIS00"
      VALUE "OriginalFilename", "RainyStudio.exe"
      VALUE "ProductName", "Rainy Studio"
      VALUE "ProductVersion", "{version}"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
"#
    );
    let (source, object) = (out.join("app.rc"), out.join("app.o"));
    fs::write(&source, text).expect("app.rc");
    let done = Command::new("windres").arg("-i").arg(&source).arg("-o").arg(&object).status().expect("windres of MinGW");
    assert!(done.success(), "windres failed");
    println!("cargo:rustc-link-arg-bins={}", object.display());
}

/// The translations as Slint wants them: a gettext file for every language
fn words(out: &Path) -> PathBuf {
    const CODES: [&str; 8] = ["ru", "en", "pl", "de", "fr", "es", "fi", "it"];
    let folder = out.join("lang");
    let read = |name: &str| -> Vec<Vec<String>> {
        serde_json::from_str(&fs::read_to_string(Path::new("lang").join(name)).expect(name)).expect(name)
    };
    let rows = [read("table.json"), read("extra.json")].concat();
    for (n, code) in CODES.iter().enumerate().skip(1) {
        let mut text = String::from("msgid \"\"\nmsgstr \"Content-Type: text/plain; charset=UTF-8\\n\"\n");
        for row in &rows {
            // Both kinds of files write quotes and line ends the same way.
            let quoted = |text: &String| serde_json::to_string(text).expect("text");
            text += &format!("\nmsgid {}\nmsgstr {}\n", quoted(&row[0]), quoted(&row[n]));
        }
        let place = folder.join(code).join("LC_MESSAGES");
        fs::create_dir_all(&place).expect("the folder");
        fs::write(place.join("rainy-studio.po"), text).expect("the file");
    }
    folder
}
