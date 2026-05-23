import argparse

from .codegen import compile_ir_to_rust
from .const import FLAG, PASSWORD
from .emit_decrypt import emit_decrypt
from .params import compute_hash
from .programs import build_password_checker
from .solver import check


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
    )
    parser.add_argument(
        "--out-program",
        metavar="out_program",
    )
    parser.add_argument(
        "--out-decrypt",
        metavar="out_decrypt",
    )
    args = parser.parse_args()

    if args.check:
        expected = compute_hash([ord(c) for c in PASSWORD])
        check(expected, PASSWORD)
        print("OK")

    if args.out_program:
        program = build_password_checker()
        rust_output = compile_ir_to_rust(program)
        with open(args.out_program, "w") as f:
            f.write(rust_output)

    if args.out_decrypt:
        decrypt_output = emit_decrypt(PASSWORD, FLAG)
        with open(args.out_decrypt, "w") as f:
            f.write(decrypt_output)


if __name__ == "__main__":
    main()
