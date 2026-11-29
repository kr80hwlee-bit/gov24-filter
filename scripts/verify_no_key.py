"""Check the public artifact without printing filenames, file contents or keys."""
import argparse
import os
from pathlib import Path
from urllib.parse import quote

from check_key import load_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-env-key", action="store_true")
    args = parser.parse_args()
    key = os.environ.get("DATA_GO_KR_SERVICE_KEY", "") if args.require_env_key else load_key()
    if not key.strip() or key.startswith("여기에"):
        if args.require_env_key:
            print("FAIL: missing refresh key")
            return 1
        print("SKIP: exact key check (key not supplied)")
        key = ""

    patterns = {key.encode(), quote(key, safe="").encode()} if key else set()
    public = Path(__file__).resolve().parents[1] / "public"
    if public.is_symlink() or not public.is_dir():
        print("FAIL: missing public directory")
        return 1

    def raise_scan_error(error):
        raise error

    for directory, subdirs, names in os.walk(public, onerror=raise_scan_error):
        if any((Path(directory) / name).is_symlink() for name in subdirs):
            print("FAIL: unsupported artifact directory")
            return 1
        for name in names:
            path = Path(directory) / name
            if path.is_symlink() or not path.is_file():
                print("FAIL: unsupported artifact file")
                return 1
            content = path.read_bytes()
            if any(pattern in content for pattern in patterns):
                print("FAIL: key found in artifact")
                return 1
            if path.relative_to(public).parts[0] != "data":
                if b"odcloud.kr" in content or b"serviceKey" in content:
                    print("FAIL: direct API marker in public code")
                    return 1
    print("OK")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError:
        raise SystemExit("FAIL: artifact scan unavailable")
