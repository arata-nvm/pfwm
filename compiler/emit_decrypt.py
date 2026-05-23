import hashlib
import os

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

SALT = os.urandom(16)
IV = os.urandom(16)


def emit_decrypt(password: str, flag: str) -> str:
    key = hashlib.scrypt(password.encode(), salt=SALT, n=2**14, r=8, p=1, dklen=32)
    cipher = AES.new(key, AES.MODE_CBC, IV)
    ct = cipher.encrypt(pad(flag.encode(), 16))

    return f"""\
import hashlib
import sys

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

SALT = bytes.fromhex("{SALT.hex()}")
IV = bytes.fromhex("{IV.hex()}")
CT = bytes.fromhex("{ct.hex()}")

if len(sys.argv) != 2:
    print(f"Usage: {{sys.argv[0]}} <password>")
    exit(1)

password = sys.argv[1].encode()
key = hashlib.scrypt(password, salt=SALT, n=2**14, r=8, p=1, dklen=32)
cipher = AES.new(key, AES.MODE_CBC, IV)
try:
    flag = unpad(cipher.decrypt(CT), 16)
    print(f'Flag: {{flag.decode()}}')
except (ValueError, UnicodeDecodeError):
    print("Decryption failed.")
"""
