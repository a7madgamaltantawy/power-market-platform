"""Upload a local bronze folder to S3, keeping the same partition paths."""

import sys
from pathlib import Path

import boto3


def upload(local_dir: str, s3_uri: str) -> int:
    bucket, _, prefix = s3_uri.removeprefix("s3://").partition("/")
    s3 = boto3.client("s3")
    root = Path(local_dir)
    count = 0
    for path in sorted(root.rglob("*.json")):
        key = f"{prefix.rstrip('/')}/{path.relative_to(root).as_posix()}"
        s3.upload_file(str(path), bucket, key)
        print(f"uploaded s3://{bucket}/{key}")
        count += 1
    return count


if __name__ == "__main__":
    n = upload(sys.argv[1], sys.argv[2])
    print(f"done: {n} files")
