from pathlib import Path
from uuid import uuid4
import re
from .config import settings

class Storage:
    def _key(self, key):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_.-]+)*", key) or ".." in key:
            raise ValueError("Invalid storage key")
        return key
    def write(self, key, content):
        key = self._key(key)
        if settings.storage_backend == "s3":
            self._s3().put_object(Bucket=settings.s3_bucket, Key=settings.s3_prefix + key, Body=content)
        else:
            p = self._local(key)
            p.parent.mkdir(parents=True, exist_ok=True)
            temporary = p.with_suffix(p.suffix + "." + str(uuid4()) + ".tmp")
            temporary.write_bytes(content)
            temporary.replace(p)
        return key
    def read(self, key):
        key = self._key(key)
        if settings.storage_backend == "s3":
            response = self._s3().get_object(Bucket=settings.s3_bucket, Key=settings.s3_prefix + key)
            try:
                if response["ContentLength"] > settings.max_upload_bytes:
                    raise ValueError("Stored object exceeds size limit")
                content = response["Body"].read(settings.max_upload_bytes + 1)
            finally:
                response["Body"].close()
        else:
            p = self._local(key)
            if p.stat().st_size > settings.max_upload_bytes:
                raise ValueError("Stored object exceeds size limit")
            content = p.read_bytes()
        if len(content) > settings.max_upload_bytes:
            raise ValueError("Stored object exceeds size limit")
        return content
    def _local(self, key):
        root = Path(settings.storage_root).resolve()
        p = (root / key).resolve()
        if not p.is_relative_to(root):
            raise ValueError("Storage path escapes configured root")
        return p
    def _s3(self):
        import boto3
        return boto3.client("s3")

storage = Storage()
