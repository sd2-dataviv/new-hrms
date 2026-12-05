"""python -m cp.tools hash-password | master-key  (prints only what you asked for, for your .env)"""
import getpass
import sys

from cp import auth, sealing


def main(argv: list[str]) -> int:
    if argv[:1] == ["hash-password"]:
        pw = getpass.getpass("Operator password: ")
        if len(pw) < 12 or pw != getpass.getpass("Again: "):
            print("12 characters at least, typed the same twice", file=sys.stderr)
            return 2
        print(auth.hash_password(pw))
        return 0
    if argv[:1] == ["master-key"]:
        print(sealing.new_master_key())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
