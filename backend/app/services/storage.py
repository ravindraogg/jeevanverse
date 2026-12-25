from pathlib import Path, PurePosixPath
import re
import uuid

from app.core.config import get_settings


class StorageError(RuntimeError):
    pass


class UnsafeStorageKeyError(StorageError):
    pass


_SAFE_EXT_RE = re.compile(r"^\.[a-z0-9]{1,10}$")


def build_storage_key(prefix: str, original_filename: str | None = None) -> str:
    """Generate a server-owned storage key; never embeds a user path."""
    clean_prefix = prefix.strip("/")
    if not clean_prefix or any(part in {"", ".", ".."} for part in clean_prefix.split("/")):
        raise UnsafeStorageKeyError("Invalid storage key prefix")
    suffix = ""
    if original_filename and "." in original_filename:
        raw_ext = "." + original_filename.rsplit(".", 1)[-1].lower()
        if _SAFE_EXT_RE.match(raw_ext):
            suffix = raw_ext
    return f"{clean_prefix}/{uuid.uuid4().hex}{suffix}"


class StorageService:
    """Private object storage with a path-confined local filesystem fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._local_root = Path(self.settings.local_storage_dir).resolve()
        self._local_root.mkdir(parents=True, exist_ok=True)
        self._s3 = None
        if self.settings.s3_endpoint and self.settings.s3_access_key:
            try:
                import boto3
            except ImportError as exc:
                raise StorageError("S3 is configured but boto3 is not installed") from exc
            self._s3 = boto3.client(
                "s3",
                endpoint_url=self.settings.s3_endpoint,
                aws_access_key_id=self.settings.s3_access_key,
                aws_secret_access_key=self.settings.s3_secret_key,
                region_name=self.settings.s3_region,
            )

    @staticmethod
    def _validate_key(key: str) -> str:
        if not key or not key.strip():
            raise UnsafeStorageKeyError("Storage key is required")
        if "\\" in key or "\x00" in key or any(ord(ch) < 32 for ch in key):
            raise UnsafeStorageKeyError("Storage key contains unsafe characters")
        if key.startswith("/") or re.match(r"^[A-Za-z]:", key):
            raise UnsafeStorageKeyError("Absolute storage paths are not allowed")
        pure = PurePosixPath(key)
        if pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
            raise UnsafeStorageKeyError("Storage key contains path traversal components")
        return pure.as_posix()

    def _resolve_local(self, key: str) -> Path:
        clean_key = self._validate_key(key)
        target = (self._local_root / clean_key).resolve(strict=False)
        if target == self._local_root or not target.is_relative_to(self._local_root):
            raise UnsafeStorageKeyError("Storage key resolves outside the storage root")
        return target

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        clean_key = self._validate_key(key)
        if self._s3 is not None:
            try:
                self._s3.put_object(
                    Bucket=self.settings.s3_bucket,
                    Key=clean_key,
                    Body=data,
                    ContentType=content_type,
                )
                return clean_key
            except Exception as exc:
                raise StorageError("Failed to write object to configured object storage") from exc
        target = self._resolve_local(clean_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return clean_key

    def get_bytes(self, key: str) -> bytes:
        clean_key = self._validate_key(key)
        if self._s3 is not None:
            try:
                resp = self._s3.get_object(Bucket=self.settings.s3_bucket, Key=clean_key)
                return resp["Body"].read()
            except Exception as exc:
                raise StorageError("Failed to read object from configured object storage") from exc
        target = self._resolve_local(clean_key)
        if not target.exists():
            raise FileNotFoundError(f"Storage object not found: {clean_key}")
        return target.read_bytes()

    def delete(self, key: str) -> None:
        clean_key = self._validate_key(key)
        if self._s3 is not None:
            try:
                self._s3.delete_object(Bucket=self.settings.s3_bucket, Key=clean_key)
            except Exception as exc:
                raise StorageError("Failed to delete object from configured object storage") from exc
            return
        target = self._resolve_local(clean_key)
        if target.exists():
            target.unlink()
