use std::env;
use std::path::PathBuf;
use std::process::Command;

fn main() {
    let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());

    let gen_rs = out_dir.join("gen_program.rs");

    let status = Command::new("python3")
        .args(["-m", "compiler"])
        .args(["--out-program", gen_rs.to_str().unwrap()])
        .status()
        .expect("Failed to run compiler");

    if !status.success() {
        panic!("compiler failed");
    }

    println!("cargo:rustc-link-search=native={}", out_dir.display());
    println!("cargo:rerun-if-changed=linker.ld");
    for entry in std::fs::read_dir("compiler").unwrap() {
        let path = entry.unwrap().path();
        if path.extension().and_then(|e| e.to_str()) == Some("py") {
            println!("cargo:rerun-if-changed={}", path.display());
        }
    }
}
