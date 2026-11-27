"""Cloudinary storage: uploads, deletes, and Django-compatible URL building."""

from dataclasses import dataclass
from enum import StrEnum
from io import BytesIO
from typing import Annotated, Protocol
from uuid import uuid4

import cloudinary
import cloudinary.uploader
from fastapi import Depends
from starlette.concurrency import run_in_threadpool

from app.config import settings


class ResourceType(StrEnum):
    IMAGE = "image"
    RAW = "raw"  # what django-cloudinary-storage used for the CV PDF


# Same folders django-cloudinary-storage used (MEDIA_URL prefix + upload_to).
class Folder(StrEnum):
    PROFILE_IMAGES = "media/profile/images"
    CV_FILES = "media/cv_files"
    PROJECT_IMAGES = "media/project/images"
    REWARD_IMAGES = "media/reward/images"


@dataclass(frozen=True)
class StoredFile:
    url: str
    public_id: str


def configure_cloudinary() -> None:
    cloudinary.config(
        cloud_name=settings.cloudinary_cloud_name,
        api_key=settings.cloudinary_api_key.get_secret_value(),
        api_secret=settings.cloudinary_api_secret.get_secret_value(),
        secure=True,
    )


def build_url(public_id: str, resource_type: ResourceType) -> str:
    """Build the delivery URL exactly like django-cloudinary-storage did.

    Django called ``CloudinaryResource(name, default_resource_type=...).url``
    with the stored name (the public_id), so the same SDK call gives
    byte-identical URLs.
    """
    return cloudinary.CloudinaryResource(
        public_id,
        default_resource_type=resource_type.value,
    ).url


class Storage(Protocol):
    async def upload(
        self,
        data: bytes,
        *,
        folder: Folder,
        resource_type: ResourceType,
        extension: str = "",
    ) -> StoredFile: ...

    async def delete(self, public_id: str, *, resource_type: ResourceType) -> None: ...


class CloudinaryStorage:
    async def upload(
        self,
        data: bytes,
        *,
        folder: Folder,
        resource_type: ResourceType,
        extension: str = "",
    ) -> StoredFile:
        # Random names: never trust or expose the client's filename.
        # Raw files keep their extension in the public_id (as Django did for the CV).
        public_id = uuid4().hex + (extension if resource_type is ResourceType.RAW else "")
        result = await run_in_threadpool(
            cloudinary.uploader.upload,
            BytesIO(data),
            public_id=public_id,
            folder=folder.value,
            resource_type=resource_type.value,
            overwrite=False,
            unique_filename=False,
        )
        return StoredFile(url=result["secure_url"], public_id=result["public_id"])

    async def delete(self, public_id: str, *, resource_type: ResourceType) -> None:
        await run_in_threadpool(
            cloudinary.uploader.destroy,
            public_id,
            invalidate=True,
            resource_type=resource_type.value,
        )


def get_storage() -> Storage:
    return CloudinaryStorage()


StorageDep = Annotated[Storage, Depends(get_storage)]
