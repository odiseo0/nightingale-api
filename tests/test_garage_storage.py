import hashlib
import hmac
import unittest
from datetime import UTC, datetime

import httpx

from src.core.services.garage_storage import (
    _EMPTY_PAYLOAD_SHA256,
    GarageStorageClient,
    sign_sigv4_headers,
)
from src.core.services.report_storage import StorageError, StorageNotFoundError


class GarageStorageTests(unittest.IsolatedAsyncioTestCase):
    def test_sign_sigv4_headers_deterministic_and_non_default_port(self) -> None:
        now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)
        payload = b"hello garage"
        payload_hash = hashlib.sha256(payload).hexdigest()

        headers = sign_sigv4_headers(
            method="PUT",
            endpoint="http://127.0.0.1:3900",
            bucket="nightingale-private",
            key="acct 1/obj+2.bin",
            region="garage",
            access_key="GKTESTKEY",
            secret_key="TESTSECRET",
            payload_sha256=payload_hash,
            content_type="application/pdf",
            now=now,
        )

        self.assertEqual(headers["Host"], "127.0.0.1:3900")
        self.assertEqual(headers["x-amz-date"], "20261230T120000Z")
        self.assertEqual(headers["x-amz-content-sha256"], payload_hash)
        self.assertEqual(headers["Content-Type"], "application/pdf")

        canonical_request = (
            "PUT\n"
            "/nightingale-private/acct%201/obj%2B2.bin\n"
            "\n"
            "content-type:application/pdf\n"
            "host:127.0.0.1:3900\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            "x-amz-date:20261230T120000Z\n"
            "\n"
            "content-type;host;x-amz-content-sha256;x-amz-date\n"
            f"{payload_hash}"
        )
        scope = "20261230/garage/s3/aws4_request"
        string_to_sign = (
            "AWS4-HMAC-SHA256\n"
            "20261230T120000Z\n"
            f"{scope}\n"
            f"{hashlib.sha256(canonical_request.encode()).hexdigest()}"
        )
        k_date = hmac.new(b"AWS4TESTSECRET", b"20261230", hashlib.sha256).digest()
        k_region = hmac.new(k_date, b"garage", hashlib.sha256).digest()
        k_service = hmac.new(k_region, b"s3", hashlib.sha256).digest()
        k_signing = hmac.new(k_service, b"aws4_request", hashlib.sha256).digest()
        expected_sig = hmac.new(
            k_signing, string_to_sign.encode(), hashlib.sha256
        ).hexdigest()

        self.assertEqual(
            headers["Authorization"],
            f"AWS4-HMAC-SHA256 Credential=GKTESTKEY/{scope}, "
            f"SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date, "
            f"Signature={expected_sig}",
        )

        # Default port 443 must be omitted from Host.
        https_headers = sign_sigv4_headers(
            method="GET",
            endpoint="https://storage.example.com:443",
            bucket="nightingale-private",
            key="a/b",
            region="garage",
            access_key="GKTESTKEY",
            secret_key="TESTSECRET",
            payload_sha256=_EMPTY_PAYLOAD_SHA256,
            now=now,
        )
        self.assertEqual(https_headers["Host"], "storage.example.com")
        self.assertEqual(https_headers["x-amz-content-sha256"], _EMPTY_PAYLOAD_SHA256)

    async def test_put_get_head_delete_and_check_ready(self) -> None:
        store: dict[str, tuple[bytes, str]] = {}
        seen_requests: list[tuple[str, str, str | None]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_requests.append(
                (request.method, request.url.path, request.headers.get("x-amz-content-sha256"))
            )
            if request.method == "PUT":
                store[request.url.path] = (
                    request.content,
                    request.headers.get("content-type", "application/octet-stream"),
                )
                return httpx.Response(200, headers={"etag": '"abc123"'})
            if request.method == "GET":
                entry = store.get(request.url.path)
                if entry is None:
                    return httpx.Response(
                        404,
                        content=b"<Error><Code>NoSuchKey</Code></Error>",
                    )
                return httpx.Response(200, content=entry[0])
            if request.method == "HEAD":
                if request.url.path == "/nightingale-private":
                    return httpx.Response(200)
                entry = store.get(request.url.path)
                if entry is None:
                    return httpx.Response(404)
                return httpx.Response(
                    200,
                    headers={
                        "content-length": str(len(entry[0])),
                        "content-type": entry[1],
                        "etag": '"abc123"',
                    },
                )
            if request.method == "DELETE":
                store.pop(request.url.path, None)
                return httpx.Response(204)
            return httpx.Response(405)

        client = GarageStorageClient(
            endpoint="http://garage:3900",
            region="garage",
            access_key="GKKEY",
            secret_key="SUPERSECRETVALUE",
            default_bucket="nightingale-private",
            transport=httpx.MockTransport(handler),
        )
        payload = b"%PDF-1.7 sample bytes"
        await client.put_object(
            "nightingale-private",
            "acc-1/obj-1",
            payload,
            content_type="application/pdf",
        )
        self.assertEqual(
            seen_requests[-1],
            ("PUT", "/nightingale-private/acc-1/obj-1", hashlib.sha256(payload).hexdigest()),
        )

        fetched = await client.get_object("nightingale-private", "acc-1/obj-1")
        self.assertEqual(fetched, payload)
        self.assertEqual(seen_requests[-1][2], _EMPTY_PAYLOAD_SHA256)

        meta = await client.head_object("nightingale-private", "acc-1/obj-1")
        self.assertEqual(meta.content_length, len(payload))
        self.assertEqual(meta.content_type, "application/pdf")
        self.assertEqual(meta.etag, '"abc123"')

        self.assertTrue(await client.check_ready())

        await client.delete_object("nightingale-private", "acc-1/obj-1")
        # Idempotent delete on missing object
        await client.delete_object("nightingale-private", "acc-1/obj-1")

        with self.assertRaises(StorageNotFoundError):
            await client.get_object("nightingale-private", "acc-1/obj-1")

        with self.assertRaises(StorageNotFoundError):
            await client.head_object("nightingale-private", "acc-1/obj-1")

    async def test_rejects_empty_keys_invalid_buckets_and_path_endpoint(self) -> None:
        with self.assertRaises(ValueError):
            GarageStorageClient(
                endpoint="http://garage:3900/s3",
                region="garage",
                access_key="GKKEY",
                secret_key="SUPERSECRETVALUE",
            )

        client = GarageStorageClient(
            endpoint="http://garage:3900",
            region="garage",
            access_key="GKKEY",
            secret_key="SUPERSECRETVALUE",
            default_bucket="nightingale-private",
            transport=httpx.MockTransport(lambda req: httpx.Response(200)),
        )
        for bad_key in ("", "/", "   ", "bad\nkey"):
            with self.assertRaises(ValueError):
                await client.put_object("nightingale-private", bad_key, b"data")
            with self.assertRaises(ValueError):
                await client.get_object("nightingale-private", bad_key)
            with self.assertRaises(ValueError):
                await client.head_object("nightingale-private", bad_key)
            with self.assertRaises(ValueError):
                await client.delete_object("nightingale-private", bad_key)

        for bad_bucket in ("", "bad/bucket", "bad bucket"):
            with self.assertRaises(ValueError):
                await client.put_object(bad_bucket, "acc-1/obj-1", b"data")

    async def test_200_xml_returns_bytes_while_error_no_such_key_maps_not_found(self) -> None:
        xml_bytes = b"<Error><Code>NoSuchKey</Code></Error>"

        ok_client = GarageStorageClient(
            endpoint="http://garage:3900",
            region="garage",
            access_key="GKKEY",
            secret_key="SUPERSECRETVALUE",
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, content=xml_bytes)
            ),
        )
        self.assertEqual(
            await ok_client.get_object("nightingale-private", "doc.xml"),
            xml_bytes,
        )

        not_found_client = GarageStorageClient(
            endpoint="http://garage:3900",
            region="garage",
            access_key="GKKEY",
            secret_key="SUPERSECRETVALUE",
            transport=httpx.MockTransport(
                lambda req: httpx.Response(400, content=xml_bytes)
            ),
        )
        with self.assertRaises(StorageNotFoundError):
            await not_found_client.get_object("nightingale-private", "missing")

        no_such_bucket_xml = b"<Error><Code>NoSuchBucket</Code></Error>"
        no_bucket_client = GarageStorageClient(
            endpoint="http://garage:3900",
            region="garage",
            access_key="GKKEY",
            secret_key="SUPERSECRETVALUE",
            transport=httpx.MockTransport(
                lambda req: httpx.Response(404, content=no_such_bucket_xml)
            ),
        )
        with self.assertRaises(StorageError) as bucket_ctx:
            await no_bucket_client.get_object("nightingale-private", "missing")
        self.assertNotIsInstance(bucket_ctx.exception, StorageNotFoundError)

        with self.assertRaises(ValueError):
            sign_sigv4_headers(
                method="GET",
                endpoint="http://127.0.0.1:3900",
                bucket="nightingale-private",
                key="a/b",
                region="garage",
                access_key="GKTESTKEY",
                secret_key="TESTSECRET",
                payload_sha256=_EMPTY_PAYLOAD_SHA256,
                now=datetime(2026, 12, 30, 12, 0, 0),
            )

        for bad_timeout in (float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                GarageStorageClient(
                    endpoint="http://garage:3900",
                    region="garage",
                    access_key="GKKEY",
                    secret_key="SUPERSECRETVALUE",
                    timeout_seconds=bad_timeout,
                )

    async def test_error_mapping_hides_secrets_urls_and_ca_paths(self) -> None:
        responses = (
            httpx.Response(403, content=b"Forbidden"),
            httpx.Response(500, content=b"Internal"),
            httpx.ReadTimeout("timed out"),
        )
        for item in responses:
            def handler(
                request: httpx.Request, resp: object = item
            ) -> httpx.Response:
                if isinstance(resp, Exception):
                    raise resp
                assert isinstance(resp, httpx.Response)
                return resp

            client = GarageStorageClient(
                endpoint="http://garage:3900",
                region="garage",
                access_key="GKKEY",
                secret_key="SUPERSECRETVALUE",
                default_bucket="nightingale-private",
                transport=httpx.MockTransport(handler),
            )
            with self.assertRaises(StorageError) as ctx:
                await client.get_object("nightingale-private", "missing")
            self.assertNotIn("SUPERSECRETVALUE", str(ctx.exception))
            self.assertNotIn("http://garage:3900", str(ctx.exception))

        # Missing TLS CA file raises StorageError cleanly without exposing path
        missing_ca_path = "/nonexistent/private/nightingale-ca.pem"
        ca_client = GarageStorageClient(
            endpoint="https://garage.internal:3900",
            region="garage",
            access_key="GKKEY",
            secret_key="SUPERSECRETVALUE",
            default_bucket="nightingale-private",
            tls_ca_file=missing_ca_path,
        )
        with self.assertRaises(StorageError) as ca_ctx:
            await ca_client.get_object("nightingale-private", "obj")
        self.assertNotIn(missing_ca_path, str(ca_ctx.exception))
        self.assertFalse(await ca_client.check_ready())

        # check_ready returns False on 503 or ConnectError without raising
        for fail in (httpx.Response(503), httpx.ConnectError("down")):
            def fail_handler(
                request: httpx.Request, resp: object = fail
            ) -> httpx.Response:
                if isinstance(resp, Exception):
                    raise resp
                assert isinstance(resp, httpx.Response)
                return resp

            client = GarageStorageClient(
                endpoint="http://garage:3900",
                region="garage",
                access_key="GKKEY",
                secret_key="SUPERSECRETVALUE",
                default_bucket="nightingale-private",
                transport=httpx.MockTransport(fail_handler),
            )
            self.assertFalse(await client.check_ready())


if __name__ == "__main__":
    unittest.main()
