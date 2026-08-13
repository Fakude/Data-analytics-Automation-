"""AWS S3 connector: pull CSV/Excel from S3, push processed data back."""
import io
import os

import boto3
import pandas as pd
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from services.file_upload import parse_file, validate_file

MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024  # 100 MB


class S3Error(Exception):
    """Raised when an S3 operation fails."""
    def __init__(self, error: str, action: str):
        self.error = error
        self.action = action
        super().__init__(error)


def pull_file(
    access_key_id: str,
    secret_access_key: str,
    bucket_name: str,
    object_key: str,
    region: str = "us-east-1",
) -> pd.DataFrame:
    """Download a CSV/Excel object from S3 and return as a DataFrame."""
    client = _build_client(access_key_id, secret_access_key, region)

    try:
        response = client.get_object(Bucket=bucket_name, Key=object_key)
        content_length = int(response.get("ContentLength", 0))
        if content_length > MAX_DOWNLOAD_BYTES:
            raise S3Error(
                error=f"The S3 object is too large ({content_length / 1024 / 1024:.1f} MB). Maximum is 100 MB.",
                action="Use a smaller file or split the data into multiple objects.",
            )
        content = response["Body"].read()
    except S3Error:
        raise
    except ClientError as exc:
        _raise_client_error(exc, "download")
    except (BotoCoreError, Exception) as exc:
        raise S3Error(
            error="Failed to connect to AWS S3.",
            action="Check your Access Key ID, Secret Access Key, bucket name, and region.",
        ) from exc

    filename = os.path.basename(object_key)
    validate_file(filename, content)
    df = parse_file(filename, content)
    return df


def push_file(
    access_key_id: str,
    secret_access_key: str,
    bucket_name: str,
    object_key: str,
    df: pd.DataFrame,
    region: str = "us-east-1",
) -> int:
    """Upload a DataFrame as CSV to the specified S3 location. Returns row count."""
    client = _build_client(access_key_id, secret_access_key, region)

    csv_buf = io.StringIO()
    df.to_csv(csv_buf, index=False)
    csv_bytes = csv_buf.getvalue().encode("utf-8")

    try:
        client.put_object(
            Bucket=bucket_name,
            Key=object_key,
            Body=csv_bytes,
            ContentType="text/csv",
        )
    except ClientError as exc:
        _raise_client_error(exc, "upload")
    except (BotoCoreError, Exception) as exc:
        raise S3Error(
            error="Failed to upload data to AWS S3.",
            action="Check your credentials and ensure you have write access to the bucket.",
        ) from exc

    return len(df)


# ── Internal helpers ──────────────────────────────────────────────────────────

def _build_client(access_key_id: str, secret_access_key: str, region: str):
    try:
        return boto3.client(
            "s3",
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region,
        )
    except NoCredentialsError as exc:
        raise S3Error(
            error="AWS credentials are missing or invalid.",
            action="Provide a valid Access Key ID and Secret Access Key.",
        ) from exc


def _raise_client_error(exc: ClientError, operation: str) -> None:
    code = exc.response["Error"]["Code"] if exc.response else "Unknown"
    messages = {
        "NoSuchBucket": ("S3 bucket not found.", "Check the bucket name and region."),
        "NoSuchKey": ("The specified object does not exist in the bucket.", "Verify the object key (file path) is correct."),
        "AccessDenied": ("Access denied to the S3 bucket or object.", "Ensure your IAM user has s3:GetObject and s3:PutObject permissions."),
        "InvalidAccessKeyId": ("The AWS Access Key ID is invalid.", "Check your Access Key ID and try again."),
        "SignatureDoesNotMatch": ("The AWS Secret Access Key is incorrect.", "Double-check your Secret Access Key."),
        "PermanentRedirect": ("The bucket is in a different AWS region.", "Update the region setting to match the bucket's region."),
    }
    error, action = messages.get(
        code,
        (f"AWS S3 error during {operation}: {code}.", "Check your credentials and bucket configuration."),
    )
    raise S3Error(error=error, action=action) from exc
