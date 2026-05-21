"""
Alt Print – S3 / Cloudflare R2 Storage Service
Handles encrypted file uploads and secure presigned download URLs.
Files are AES-256 encrypted before upload – no plaintext ever reaches S3.
Public URLs are never generated; all access is via short-lived presigned URLs.
"""

import io
import boto3
from botocore.exceptions import ClientError
from botocore.config import Config
from fastapi import HTTPException

from app.config.settings import get_settings
from app.utils.encryption import encrypt_bytes, decrypt_bytes, generate_secure_filename

settings = get_settings()


def _get_s3_client():
    """
    Returns a boto3 S3 client.
    Works for both AWS S3 and Cloudflare R2 (S3-compatible).
    Set S3_ENDPOINT_URL in .env for R2; leave blank for AWS S3.
    """
    kwargs = dict(
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_REGION,
        config=Config(signature_version="s3v4"),
    )
    if settings.S3_ENDPOINT_URL:
        kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL
    return boto3.client("s3", **kwargs)


async def upload_encrypted_file(
    file_bytes: bytes,
    original_filename: str,
    user_id: str,
    mime_type: str,
) -> dict:
    """
    Encrypt file with AES-256 then upload to S3/R2.

    Returns:
        {
            "s3_key": "hashed_filename.enc",
            "encrypted_filename": "hashed_filename.enc",
        }
    """
    # 1. Generate a secure, non-guessable filename
    secure_name = generate_secure_filename(original_filename, user_id)

    # 2. Encrypt the file bytes
    encrypted_data = encrypt_bytes(file_bytes)

    # 3. Upload to S3 (no public ACL, no public URL)
    s3 = _get_s3_client()
    try:
        s3.upload_fileobj(
            io.BytesIO(encrypted_data),
            settings.S3_BUCKET_NAME,
            secure_name,
            ExtraArgs={
                "ContentType": "application/octet-stream",  # never expose real mime
                "Metadata": {
                    "original-user": user_id,
                    "encrypted": "aes-256-cbc",
                },
                # No ACL – bucket must be private
            },
        )
    except ClientError as e:
        raise HTTPException(status_code=500, detail=f"File upload failed: {e.response['Error']['Message']}")

    return {
        "s3_key": secure_name,
        "encrypted_filename": secure_name,
    }


async def download_and_decrypt_file(s3_key: str) -> bytes:
    """
    Download encrypted file from S3 and decrypt it.
    Used internally for printing / admin preview.
    """
    s3 = _get_s3_client()
    try:
        response = s3.get_object(Bucket=settings.S3_BUCKET_NAME, Key=s3_key)
        encrypted_data = response["Body"].read()
    except ClientError as e:
        raise HTTPException(status_code=404, detail=f"File not found: {e.response['Error']['Message']}")

    return decrypt_bytes(encrypted_data)


async def generate_presigned_download_url(s3_key: str, expiry_seconds: int = None) -> str:
    """
    Generate a short-lived presigned URL for secure file access.
    The URL expires after expiry_seconds (default: 1 hour).
    NOTE: This URL gives access to the encrypted file, not plaintext.
    For internal use only (print shop access).
    """
    expiry = expiry_seconds or settings.PRESIGNED_URL_EXPIRY
    s3 = _get_s3_client()
    try:
        url = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.S3_BUCKET_NAME, "Key": s3_key},
            ExpiresIn=expiry,
        )
        return url
    except ClientError as e:
        raise HTTPException(status_code=500, detail=f"Could not generate URL: {e}")


async def delete_file_from_s3(s3_key: str) -> bool:
    """Permanently delete a file from S3/R2."""
    s3 = _get_s3_client()
    try:
        s3.delete_object(Bucket=settings.S3_BUCKET_NAME, Key=s3_key)
        return True
    except ClientError:
        return False
