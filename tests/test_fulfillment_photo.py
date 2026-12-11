"""Pure validation tests for the request-scoped TZ009 fulfillment photo."""
import base64

import pytest
from fastapi import HTTPException

import fulfillment_core


PNG_1X1 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x04\x00\x00\x00\xb5\x1c\x0c\x02\x00\x00\x00\x0bIDAT\x08\xd7c\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
).decode()


def test_fulfillment_photo_data_url_is_validated_without_persisting():
    decoded = fulfillment_core.decode_fulfillment_photo("data:image/png;base64," + PNG_1X1)
    assert decoded[1] == ".png"
    assert decoded[0].startswith(b"\x89PNG")


@pytest.mark.parametrize(
    "value",
    [
        "data:image/svg+xml;base64,PHN2Zy8+",
        "data:image/png;base64,not-base64",
        "data:image/png;base64," + base64.b64encode(b"not-a-png").decode(),
    ],
)
def test_fulfillment_photo_rejects_unsupported_or_mismatched_data(value):
    with pytest.raises(HTTPException) as exc:
        fulfillment_core.decode_fulfillment_photo(value)
    assert exc.value.status_code == 422
