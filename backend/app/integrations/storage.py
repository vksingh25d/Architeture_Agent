"""Document storage: local filesystem (DEMO/local) or Azure Blob Storage with managed identity."""

import hashlib
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class StorageAdapter(Protocol):
    name: str

    async def put(self, key: str, data: bytes, content_type: str) -> str: ...
    async def get(self, uri: str) -> bytes: ...


class LocalStorage:
    name = "local-filesystem (LOCAL DEV)"

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not str(path).startswith(str(self.root.resolve())):
            raise ValueError("Invalid storage key")
        return path

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return f"local://{key}"

    async def get(self, uri: str) -> bytes:
        return self._path(uri.removeprefix("local://")).read_bytes()


class AzureBlobStorage:
    name = "azure-blob"

    def __init__(self, account_url: str, container: str):
        from azure.identity.aio import DefaultAzureCredential
        from azure.storage.blob.aio import BlobServiceClient

        self.client = BlobServiceClient(account_url, credential=DefaultAzureCredential())
        self.container = container

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        from azure.storage.blob import ContentSettings

        blob = self.client.get_blob_client(self.container, key)
        await blob.upload_blob(data, overwrite=True, content_settings=ContentSettings(content_type=content_type))
        return blob.url

    async def get(self, uri: str) -> bytes:
        key = uri.split(f"/{self.container}/", 1)[-1]
        stream = await self.client.get_blob_client(self.container, key).download_blob()
        return await stream.readall()


_storage: StorageAdapter | None = None


def get_storage() -> StorageAdapter:
    global _storage
    if _storage is None:
        s = get_settings()
        if s.storage_provider == "azure" and s.azure_storage_account_url:
            _storage = AzureBlobStorage(s.azure_storage_account_url, s.azure_storage_container)
        else:
            _storage = LocalStorage(s.data_dir / "blobs")
    return _storage


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
