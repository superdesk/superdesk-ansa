# -*- coding: utf-8; -*-
#
# This file is part of Superdesk.
#
# Copyright 2026 Sourcefabric z.u. and contributors.
#
# For the full copyright and license information, please see the
# AUTHORS and LICENSE files distributed with this source code, or
# at https://www.sourcefabric.org/superdesk/license

"""HTTP Push that also works with XML formats (eg. ANSA NewsML G2).

The core ``http_push`` transmitter assumes the formatted item is JSON
(it calls ``json.loads`` on it) so it fails with any XML formatter.

This transmitter replaces the core one under the same ``http_push`` type,
so the destination form in the UI (resource url, assets url, secret token,
packaged) keeps working:

* JSON formats (NINJS...) are handled exactly like before
* XML formats are POSTed as they are to the resource url, signed with
  ``x-superdesk-signature`` when a secret token is set. Media files are
  pushed to the assets url first (if configured), using the published item
  to find the renditions.

Settings:

* ``HTTP_PUSH_XML_CONTENT_TYPE`` - content type for XML items, default ``application/xml``
* ``HTTP_PUSH_TIMEOUT`` - (connect, read) timeout, same as core, default ``(5, 30)``
"""

import json
import superdesk

from flask import current_app as app
from superdesk.publish import PUBLISHED_IN_PACKAGE, register_transmitter, registered_transmitters_list
from superdesk.publish.transmitters.http_push import HTTPPushService, errors

DEFAULT_XML_CONTENT_TYPE = "application/xml"


def is_json(formatted_item) -> bool:
    if not isinstance(formatted_item, str):
        return False
    try:
        json.loads(formatted_item)
    except ValueError:
        return False
    return True


def without_empty_renditions(item):
    """Return a copy of the item without empty renditions, associations included.

    A published item can hold ``None`` renditions: core sets a custom crop to ``None``
    when the picture in an association is replaced by one which doesn't have it
    (``flush_renditions``). JSON formatters skip those, but here the item comes
    straight from the ``published`` collection and core file providers fail on them.
    """
    if not isinstance(item, dict):
        return item
    cleaned = dict(item)
    if isinstance(item.get("renditions"), dict):
        cleaned["renditions"] = {key: rendition for key, rendition in item["renditions"].items() if rendition}
    if isinstance(item.get("associations"), dict):
        cleaned["associations"] = {key: without_empty_renditions(assoc) for key, assoc in item["associations"].items()}
    return cleaned


class ANSAHTTPPushService(HTTPPushService):
    NAME = "HTTP Push"

    async def _transmit(self, queue_item, subscriber):
        if is_json(queue_item.get("formatted_item")):
            return await super()._transmit(queue_item, subscriber)
        return await self._transmit_xml(queue_item)

    async def _transmit_xml(self, queue_item):
        destination = queue_item.get("destination", {})

        assets_url = self._get_assets_url(destination)
        if isinstance(assets_url, str) and assets_url.strip():
            item = await self._get_published_item(queue_item)
            if item is None:
                raise LookupError(
                    "Published item not found: {} version {}".format(queue_item["item_id"], queue_item["item_version"])
                )
            await self._copy_published_media_files(without_empty_renditions(item), destination)

        packaged = destination.get("config", {}).get("packaged", False)
        if queue_item.get(PUBLISHED_IN_PACKAGE) and packaged:
            return

        data = self._get_body(queue_item)
        headers = await self._get_headers(data, destination, self._get_xml_headers(queue_item))
        resource_url = self._get_resource_url(destination)
        async with self._post(destination, resource_url, headers, data):
            pass

    def _get_body(self, queue_item) -> bytes:
        if queue_item.get("encoded_item"):
            return queue_item["encoded_item"]
        encoding = queue_item.get("item_encoding", "utf-8")
        return queue_item["formatted_item"].encode(encoding, errors="replace")

    def _get_xml_headers(self, queue_item):
        content_type = app.config.get("HTTP_PUSH_XML_CONTENT_TYPE") or DEFAULT_XML_CONTENT_TYPE
        charset = queue_item.get("item_encoding") or "utf-8"
        return {"Content-type": "{}; charset={}".format(content_type, charset), "Accept": "*/*"}

    async def _get_published_item(self, queue_item):
        return await superdesk.get_resource_service("published").find_one_async(
            req=None,
            item_id=queue_item["item_id"],
            _current_version=queue_item["item_version"],
        )


def register():
    # drop the core entry so the UI doesn't list "HTTP Push" twice
    registered_transmitters_list[:] = [t for t in registered_transmitters_list if t["type"] != "http_push"]
    register_transmitter("http_push", ANSAHTTPPushService(), errors)
