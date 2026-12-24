from pathlib import Path

from app.core.config import get_settings


class StorageService:
    """Private object storage with local filesystem fallback for non-Docker dev."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._local_root = Path(self.settings.local_storage_dir)
        self._local_root.mkdir(parents=True, exist_ok=True)
        self._s3 = None
        if self.settings.s3_endpoint and self.settings.s3_access_key:
            try:
                import boto3

                self._s3 = boto3.client(
                    "s3",
                    endpoint_url=self.settings.s3_endpoint,
                    aws_access_key_id=self.settings.s3_access_key,
                    aws_secret_access_key=self.settings.s3_secret_key,
                    region_name=self.settings.s3_region,
                )
            except ImportError:
                self._s3 = None

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        clean_key = key.lstrip("/")
        if self._s3 is not None:
            try:
                self._s3.put_object(
                    Bucket=self.settings.s3_bucket,
                    Key=clean_key,
                    Body=data,
                    ContentType=content_type,
                )
                return clean_key
            except Exception:
                pass
        target = self._local_root / clean_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return clean_key

    def get_bytes(self, key: str) -> bytes:
        clean_key = key.lstrip("/")
        if self._s3 is not None:
            try:
                resp = self._s3.get_object(Bucket=self.settings.s3_bucket, Key=clean_key)
                return resp["Body"].read()
            except Exception:
                pass
        target = self._local_root / clean_key
        if not target.exists():
            raise FileNotFoundError(f"Storage object not found: {clean_key}")
        return target.read_bytes()
