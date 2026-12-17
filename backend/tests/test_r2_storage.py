"""Check the R2 adapter against the S3 SDK request and response models."""

from io import BytesIO

import pytest
from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from botocore.stub import Stubber
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.providers import R2Storage


def test_r2_stores_and_reads_private_media() -> None:
    adapter = R2Storage(
        Settings(
            storage_mode="r2",
            r2_account_id="a" * 32,
            r2_access_key_id="test-access-key",
            r2_secret_access_key=SecretStr("test-secret-key"),
            r2_bucket="test-media",
        )
    )
    key = "crop_photo/farmer/photo.png"
    data = b"photo bytes"
    params = {"Bucket": "test-media", "Key": key}
    with Stubber(adapter.client) as stub:
        stub.add_response("put_object", {}, {**params, "Body": data, "ContentType": "image/png"})
        stub.add_response("head_object", {}, params)
        stub.add_response(
            "get_object", {"Body": StreamingBody(BytesIO(data), len(data))}, params
        )
        stub.add_client_error("head_object", service_error_code="404", expected_params=params)
        stub.add_client_error("get_object", service_error_code="NoSuchKey", expected_params=params)
        stub.add_client_error("head_object", service_error_code="403", expected_params=params)

        adapter.put(key, data, "image/png")
        assert adapter.exists(key)
        assert adapter.get(key) == data
        assert not adapter.exists(key)
        with pytest.raises(FileNotFoundError):
            adapter.get(key)
        with pytest.raises(ClientError):
            adapter.exists(key)
        stub.assert_no_pending_responses()
