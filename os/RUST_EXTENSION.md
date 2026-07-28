# Building `openjarvis_rust` on Windows without admin rights

The native PyO3 extension is **not published on PyPI** (`pyproject.toml` says so
explicitly), so it has to be compiled locally. Without it, `RUST_AVAILABLE` is `False`,
every `/v1/memory/*` route returns **503**, and the `security/` layer — injection scanner,
SSRF checks, file policy, rate limiter, capabilities — plus `agents/loop_guard.py` fall
back to their degraded Python paths.

The documented route needs the MSVC toolchain, which needs Visual Studio Build Tools,
which needs administrator. **This machine has no admin.** Built 2026-07-28 via the GNU
target instead; the whole path is user-scope.

## The build

```bash
# 1. Rust toolchain (installs to %USERPROFILE%\.cargo, no admin)
winget install --id Rustlang.Rustup --accept-source-agreements --accept-package-agreements
rustup toolchain install stable-x86_64-pc-windows-gnu --profile minimal
rustup default stable-x86_64-pc-windows-gnu

# 2. MinGW-w64 binutils — needed for dlltool (see gotcha below)
winget install --id BrechtSanders.WinLibs.POSIX.UCRT --accept-source-agreements --accept-package-agreements

# 3. Put both on PATH, then build
export PATH="/c/Users/jaiyd/.cargo/bin:/c/Users/jaiyd/AppData/Local/Microsoft/WinGet/Packages/BrechtSanders.WinLibs.POSIX.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe/mingw64/bin:$PATH"
uv run maturin develop -m rust/crates/openjarvis-python/Cargo.toml --release
```

Build takes ~2 minutes. Verify:

```bash
uv run python -c "from openjarvis._rust_bridge import RUST_AVAILABLE; print(RUST_AVAILABLE)"
# True
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/v1/memory/stats
# 200   (was 503)
```

## The gotcha — `error calling dlltool 'dlltool.exe': program not found`

The `x86_64-pc-windows-gnu` target needs `dlltool` to generate import libraries for the
`windows-sys` / `getrandom` crates. **`rustup component add rust-mingw` does not provide
it** — that component ships only `rust-lld` and the self-contained linking bits. Nor does
Git for Windows' bundled `/mingw64`, which has no `gcc` or `dlltool` at all.

A real MinGW-w64 binutils install is required. WinLibs is user-scope and works; MSYS2 would
too, at the cost of a package manager.

## Notes

- `rust-version = "1.88"` in `rust/Cargo.toml`. Built here with **1.97.1**.
- Toolchain default is now **GNU, not MSVC**, machine-wide for this user. If MSVC build
  tools are ever installed, `rustup default stable-x86_64-pc-windows-msvc` switches back —
  MSVC is the better-tested PyO3 target and is worth preferring once admin is available.
- The PATH additions in step 3 are **not persistent**. Future rebuilds need them re-exported,
  or added to the user PATH permanently.
- Rebuild after any change under `rust/` — `maturin develop` installs it editable into
  `.venv`, but the compiled `.pyd` is a build artifact, not a source file.
