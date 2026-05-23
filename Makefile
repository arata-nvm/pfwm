KERNEL_BIN_DEBUG = target/i686-unknown-none/debug/pfwm
KERNEL_BIN_RELEASE = target/i686-unknown-none/release/pfwm
CARGO_FLAGS = -Zjson-target-spec

.PHONY: check
check:
	python3 -m compiler --check

.PHONY: build
build:
	cargo build $(CARGO_FLAGS)

.PHONY: run
run: build
	-qemu-system-i386 -kernel $(KERNEL_BIN_DEBUG) -m 512 -display none -serial stdio -no-reboot -device isa-debug-exit,iobase=0xf4,iosize=0x04

.PHONY: dist
dist:
	mkdir -p dist
	cargo build $(CARGO_FLAGS) --release
	cp $(KERNEL_BIN_RELEASE) dist/kernel.bin
	python3 -m compiler --out-decrypt dist/decrypt.py

.PHONY: clean
clean:
	cargo clean
	rm -rf dist
