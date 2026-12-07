import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from ansa.move_picture_to_desk import _move_associated_picture, _set_picture_stage


class PictureExpiryTestCase(unittest.TestCase):
    @patch("ansa.move_picture_to_desk.push_content_notification")
    @patch("apps.archive.common.get_expiry_date")
    @patch("apps.archive.common.get_app_config", return_value=120)
    @patch("ansa.move_picture_to_desk.get_resource_service")
    @patch("ansa.move_picture_to_desk.find_stage_by_name")
    @patch("ansa.move_picture_to_desk.get_picture_stage_name", return_value="photo")
    def test_expiry_is_calculated_for_new_and_existing_pictures(
        self, stage_name, find_stage, get_service, get_config, get_expiry_date, notify
    ):
        desk = {"_id": "desk", "content_expiry": 30}
        stage = {"_id": "stage", "content_expiry": 60}
        picture = {"_id": "picture", "task": {"stage": "old"}}
        expiry = datetime(2026, 1, 1, tzinfo=timezone.utc)
        find_stage.return_value = stage
        get_service.return_value.find_one.side_effect = lambda req, _id: desk if _id == "desk" else picture
        get_expiry_date.return_value = expiry

        new_picture = {"task": {"desk": "desk"}}
        _set_picture_stage(new_picture, "desk")
        _move_associated_picture({"_id": "picture"}, "desk")

        self.assertEqual(expiry, new_picture["expiry"])
        self.assertEqual(2, get_expiry_date.call_count)
        get_expiry_date.assert_called_with(60, offset=None)
        get_service.return_value.system_update.assert_called_once_with(
            "picture", {"task": {"desk": "desk", "stage": "stage"}, "expiry": expiry}, picture
        )
