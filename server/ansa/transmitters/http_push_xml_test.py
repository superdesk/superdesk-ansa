import hmac
import json
import unittest
from unittest import mock

import aiohttp
import quart
from aiohttp import web
from superdesk.publish import registered_transmitters, registered_transmitters_list

from ansa.transmitters import ANSAHTTPPushService

XML = '<?xml version="1.0" encoding="UTF-8"?>\n<newsMessage xmlns="http://iptc.org/std/nar/2006-10-01/"/>'


def make_queue_item(formatted_item, **config):
    destination = {"delivery_type": "http_push", "config": {"resource_url": "http://example.com/push", **config}}
    return {
        "formatted_item": formatted_item,
        "encoded_item": formatted_item.encode("utf-8"),
        "item_id": "urn:test",
        "item_version": 2,
        "destination": destination,
    }


class ANSAHTTPPushTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = quart.Quart(__name__)
        self.ctx = self.app.app_context()
        await self.ctx.push()
        self.service = ANSAHTTPPushService()
        self.post_patcher = mock.patch.object(self.service, "_post")
        self.post = self.post_patcher.start()
        self.addCleanup(self.post_patcher.stop)

    async def asyncTearDown(self):
        await self.ctx.pop()

    def test_replaces_core_transmitter(self):
        self.assertIsInstance(registered_transmitters["http_push"], ANSAHTTPPushService)
        self.assertEqual(1, len([t for t in registered_transmitters_list if t["type"] == "http_push"]))

    async def test_push_xml_signed(self):
        await self.service._transmit(make_queue_item(XML, secret_token="foo"), {})
        self.post.assert_called_once()
        destination, url, headers, data = self.post.call_args.args
        self.assertEqual("http://example.com/push", url)
        self.assertEqual(XML.encode("utf-8"), data)
        self.assertEqual("application/xml; charset=utf-8", headers["Content-type"])
        expected = "sha1=" + hmac.new(b"foo", XML.encode("utf-8"), "sha1").hexdigest()
        self.assertEqual(expected, headers["x-superdesk-signature"])

    async def test_custom_content_type(self):
        self.app.config["HTTP_PUSH_XML_CONTENT_TYPE"] = "application/vnd.iptc.g2.newsmessage+xml"
        await self.service._transmit(make_queue_item(XML), {})
        headers = self.post.call_args.args[2]
        self.assertEqual("application/vnd.iptc.g2.newsmessage+xml; charset=utf-8", headers["Content-type"])
        self.assertNotIn("x-superdesk-signature", headers)

    async def test_xml_skipped_when_packaged(self):
        queue_item = make_queue_item(XML, packaged=True)
        queue_item["published_in_package"] = "pkg"
        await self.service._transmit(queue_item, {})
        self.post.assert_not_called()

    async def test_xml_copies_media_when_assets_url_set(self):
        item = {"guid": "urn:test", "renditions": {}}
        with (
            mock.patch.object(self.service, "_get_published_item", return_value=item) as get_item,
            mock.patch.object(self.service, "_copy_published_media_files") as copy_media,
        ):
            await self.service._transmit(make_queue_item(XML, assets_url="http://example.com/assets"), {})
        get_item.assert_awaited_once()
        copy_media.assert_awaited_once_with(item, mock.ANY)
        self.post.assert_called_once()

    async def test_xml_skips_empty_renditions(self):
        """Core sets a crop to None when the picture is replaced, it must not break the push."""
        item = {
            "guid": "urn:test",
            "type": "text",
            "associations": {
                "featuremedia": {
                    "guid": "urn:picture",
                    "type": "picture",
                    "renditions": {
                        "original": {"media": "orig", "mimetype": "image/jpeg"},
                        "4-3": None,
                    },
                    "associations": {"nested": {"guid": "urn:nested", "renditions": {"original": None}}},
                },
                "photoGallery--1": None,
            },
        }
        with (
            mock.patch.object(self.service, "_get_published_item", return_value=item),
            mock.patch.object(self.service, "_media_exists", return_value=True) as media_exists,
        ):
            # _copy_published_media_files is not mocked here, core file providers get the item
            await self.service._transmit(make_queue_item(XML, assets_url="http://example.com/assets"), {})
        media_exists.assert_awaited_once_with("orig", mock.ANY)
        self.post.assert_called_once()
        # published item is not modified
        self.assertIn("4-3", item["associations"]["featuremedia"]["renditions"])

    async def test_xml_no_media_lookup_without_assets_url(self):
        with mock.patch.object(self.service, "_get_published_item") as get_item:
            await self.service._transmit(make_queue_item(XML), {})
        get_item.assert_not_awaited()

    async def test_missing_published_item_fails(self):
        with mock.patch.object(self.service, "_get_published_item", return_value=None):
            with self.assertRaises(LookupError):
                await self.service._transmit(make_queue_item(XML, assets_url="http://example.com/assets"), {})
        self.post.assert_not_called()

    async def test_xml_posts_and_propagates_http_errors(self):
        self.post_patcher.stop()
        received = []

        async def handler(request):
            received.append((await request.read(), request.headers["Content-Type"]))
            return web.Response(status=201 if len(received) == 1 else 400)

        app = web.Application()
        app.router.add_post("/push", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = runner.addresses[0][1]
        item = make_queue_item(XML, resource_url=f"http://127.0.0.1:{port}/push")

        async with aiohttp.ClientSession() as session:
            with (
                mock.patch.object(self.service, "http_session", return_value=session),
                mock.patch.object(
                    self.service, "_raise_publish_error", side_effect=RuntimeError("push failed")
                ) as error,
            ):
                await self.service._transmit(item, {})
                with self.assertRaisesRegex(RuntimeError, "push failed"):
                    await self.service._transmit(item, {})

        self.assertEqual([(XML.encode("utf-8"), "application/xml; charset=utf-8")] * 2, received)
        self.assertEqual(400, error.await_args.args[0])

    async def test_json_uses_core_behaviour(self):
        with mock.patch("superdesk.publish.transmitters.http_push.HTTPPushService._transmit") as core_transmit:
            await self.service._transmit(make_queue_item(json.dumps({"guid": "x"})), {})
        core_transmit.assert_awaited_once()
