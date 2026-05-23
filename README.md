# pfwm

## Requirements

- Python 3
- Rust nightly
- QEMU i386 (`qemu-system-i386`)

```sh
pip install z3-solver pycryptodome
rustup toolchain install nightly --component rust-src
```

## Usage

```sh
# Check generated constraints.
make check

# Build the kernel.
make build

# Run with QEMU.
make run

# Clean build outputs.
make clean
```
