import base64
import hashlib
import hmac
import json
import os
import time
import unittest
from unittest import mock

import airboxhq
from airboxhq import (
    Airbox,
    AsyncAirbox,
    ChannelUpdatedEvent,
    MessageEditedEvent,
    MessageReactionEvent,
    MessageReceivedEvent,
    MessageRefusedEvent,
    MessageStatusEvent,
    WebhookEvent,
    WebhookTestEvent,
    WebhookVerificationError,
    verify_webhook,
)

SECRET = "whsec_YWlyYm94LXNkay10ZXN0LXNlY3JldC0zMi1ieXRlcyE="
VECTOR_BODY = (
    '{"type":"webhook.test","timestamp":"2026-10-09T09:30:00+00:00","workspace":{"id":"0199c5e2-0d4b-7e21-a3f6-8c2b1e7d9a40",'
    '"name":"Smile Clinic"},"data":{"message":"Checking the webhook address. If this event arrived, everything is set up."}}'
)
VECTOR_SIGNATURE = "v1,6olGQmjZo1MmlZQTg8z4rjCca/jJazwp8JlQuAUA1ww="
WORKSPACE = {"id": "ws_1", "name": "Smile Clinic"}


def sign(id_, timestamp, body, secret=SECRET):
    key = base64.b64decode(secret.replace("whsec_", "", 1))
    mac = hmac.new(key, f"{id_}.{timestamp}.".encode() + body, hashlib.sha256).digest()
    return "v1," + base64.b64encode(mac).decode()


def signed(event, timestamp=None, secret=SECRET):
    timestamp = int(time.time()) if timestamp is None else timestamp
    body = json.dumps(event, ensure_ascii=False).encode()
    headers = {
        "webhook-id": "msg_1",
        "webhook-timestamp": str(timestamp),
        "webhook-signature": sign("msg_1", timestamp, body, secret),
    }
    return body, headers


def event(kind, data):
    return {"type": kind, "mode": "live", "timestamp": "2026-10-09T09:30:00+00:00", "workspace": WORKSPACE, "data": data}


class WebhooksTest(unittest.TestCase):
    def refused(self, *args, **kwargs):
        with self.assertRaises(WebhookVerificationError):
            verify_webhook(*args, **kwargs)

    def test_the_fixed_vector_from_crm_ai_verifies(self):
        headers = {"webhook-id": "msg_test_1", "webhook-timestamp": "1760002200", "webhook-signature": VECTOR_SIGNATURE}
        result = verify_webhook(VECTOR_BODY, headers, SECRET, tolerance=10**9)

        self.assertIsInstance(result, WebhookTestEvent)
        self.assertEqual(result.type, "webhook.test")
        self.assertEqual(result.id, "msg_test_1")
        self.assertIsNone(result.mode)
        self.assertEqual(result.data["message"], "Checking the webhook address. If this event arrived, everything is set up.")
        self.assertEqual(result.workspace, {"id": "0199c5e2-0d4b-7e21-a3f6-8c2b1e7d9a40", "name": "Smile Clinic"})
        self.refused(VECTOR_BODY, headers, SECRET)

    def test_each_typed_event_parses_to_its_type(self):
        cases = {
            "message.received": (MessageReceivedEvent, {"id": "m1", "from": "+7701", "text": {"body": "Hi"}}),
            "message.reaction": (
                MessageReactionEvent,
                {"message_id": "m1", "contact_id": "c1", "from": "+7701", "emoji": "x", "action": "added", "reacted_at": "t"},
            ),
            "message.edited": (
                MessageEditedEvent,
                {"id": "m1", "contact_id": "c1", "from": "+7701", "text": "New", "edit_count": 1, "edited_at": "t"},
            ),
            "message.status": (MessageStatusEvent, {"id": "m2", "status": "delivered", "channel": "whatsapp"}),
            "message.refused": (MessageRefusedEvent, {"id": "m3", "status": "refused", "channel": "whatsapp"}),
            "channel.updated": (ChannelUpdatedEvent, {"channel": "whatsapp", "status": "connected"}),
            "webhook.test": (WebhookTestEvent, {"message": "Hello"}),
        }
        for kind, (cls, data) in cases.items():
            body, headers = signed(event(kind, data))
            result = verify_webhook(body, headers, SECRET)
            self.assertIs(type(result), cls)
            self.assertEqual(result.type, kind)
            self.assertEqual(result.id, "msg_1")
            self.assertEqual(result.mode, "live")
            self.assertEqual(result.data, data)
            self.assertEqual(result.workspace, WORKSPACE)
            self.assertEqual(result.timestamp, "2026-10-09T09:30:00+00:00")

    def test_a_story_reply_and_an_edited_message_keep_reply_to_and_edited_at_as_sent(self):
        data = {"id": "m1", "reply_to": {"type": "story", "id": "s1", "url": None}, "edited_at": "2026-10-09T09:31:00+00:00"}
        body, headers = signed(event("message.received", data))
        result = verify_webhook(body, headers, SECRET)

        self.assertEqual(result.data["reply_to"], {"type": "story", "id": "s1", "url": None})
        self.assertEqual(result.data["edited_at"], "2026-10-09T09:31:00+00:00")

    def test_an_unknown_type_gives_the_generic_event(self):
        body, headers = signed(event("invoice.paid", {"amount": 5}))
        result = verify_webhook(body, headers, SECRET)

        self.assertIs(type(result), WebhookEvent)
        self.assertEqual(result.type, "invoice.paid")
        self.assertEqual(result.data, {"amount": 5})

    def test_a_changed_body_a_wrong_secret_and_a_wrong_signature_are_refused(self):
        body, headers = signed(event("webhook.test", {"message": "Hi"}))

        self.refused(body.replace(b"Hi", b"Ho"), headers, SECRET)
        self.refused(body, headers, "whsec_" + base64.b64encode(b"another-secret-another-secret-1234").decode())
        self.refused(body, {**headers, "webhook-signature": "v1,AAAA"}, SECRET)
        self.refused(body, {**headers, "webhook-signature": "v1"}, SECRET)
        self.refused(body, {**headers, "webhook-id": "msg_2"}, SECRET)

    def test_a_timestamp_301_seconds_old_or_ahead_is_refused(self):
        for offset in (-301, 301):
            body, headers = signed(event("webhook.test", {"message": "Hi"}), int(time.time()) + offset)
            self.refused(body, headers, SECRET)

        body, headers = signed(event("webhook.test", {"message": "Hi"}), int(time.time()) - 299)
        self.assertEqual(verify_webhook(body, headers, SECRET).type, "webhook.test")

        body, headers = signed(event("webhook.test", {"message": "Hi"}), int(time.time()) - 600)
        self.assertEqual(verify_webhook(body, headers, SECRET, tolerance=900).type, "webhook.test")

    def test_missing_or_malformed_headers_are_refused(self):
        body, headers = signed(event("webhook.test", {"message": "Hi"}))

        for name in headers:
            self.refused(body, {k: v for k, v in headers.items() if k != name}, SECRET)
            self.refused(body, {**headers, name: ""}, SECRET)
        self.refused(body, {}, SECRET)
        self.refused(body, {**headers, "webhook-timestamp": f"{int(time.time())}x"}, SECRET)
        self.refused(body, {**headers, "webhook-timestamp": "-5"}, SECRET)
        self.refused(body, {**headers, "webhook-timestamp": "١٢"}, SECRET)

    def test_only_v2_signatures_are_refused_and_v1_among_bad_ones_passes(self):
        body, headers = signed(event("webhook.test", {"message": "Hi"}))
        right = headers["webhook-signature"]

        self.refused(body, {**headers, "webhook-signature": right.replace("v1,", "v2,")}, SECRET)
        self.refused(body, {**headers, "webhook-signature": "v2," + right[3:] + " v3,abc"}, SECRET)
        for signature in ("v1,wrong " + right, "v2," + right[3:] + " " + right, right + " v1,wrong"):
            self.assertEqual(verify_webhook(body, {**headers, "webhook-signature": signature}, SECRET).type, "webhook.test")

    def test_header_names_in_any_case_and_other_mappings_pass(self):
        body, headers = signed(event("webhook.test", {"message": "Hi"}))
        shouting = {
            "Webhook-Id": headers["webhook-id"],
            "WEBHOOK-TIMESTAMP": headers["webhook-timestamp"],
            "Webhook-Signature": [headers["webhook-signature"]],
        }
        for given in (shouting, dict(headers), mock.MagicMock(items=lambda: headers.items())):
            self.assertEqual(verify_webhook(body, given, SECRET).type, "webhook.test")

    def test_the_payload_is_checked_as_bytes_and_may_be_str_or_bytes(self):
        body, headers = signed(event("webhook.test", {"message": "Привет"}))

        for payload in (body, body.decode(), bytearray(body)):
            self.assertEqual(verify_webhook(payload, headers, SECRET).data["message"], "Привет")
        self.refused(json.dumps(json.loads(body), indent=2), headers, SECRET)

    def test_a_secret_without_whsec_passes(self):
        body, headers = signed(event("webhook.test", {"message": "Hi"}))

        self.assertEqual(verify_webhook(body, headers, SECRET[6:]).type, "webhook.test")

    def test_the_secret_falls_back_to_the_environment(self):
        body, headers = signed(event("webhook.test", {"message": "Hi"}))

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AIRBOX_WEBHOOK_SECRET", None)
            with self.assertRaisesRegex(ValueError, "AIRBOX_WEBHOOK_SECRET"):
                verify_webhook(body, headers)
            os.environ["AIRBOX_WEBHOOK_SECRET"] = SECRET
            self.assertEqual(verify_webhook(body, headers).type, "webhook.test")

    def test_a_missing_empty_or_invalid_secret_is_a_configuration_error_not_a_refusal(self):
        body, headers = signed(event("webhook.test", {"message": "Hi"}))

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AIRBOX_WEBHOOK_SECRET", None)
            for secret in ("", "whsec_", "whsec_not base64!", None):
                with self.assertRaises(ValueError) as caught:
                    verify_webhook(body, headers, secret)
                self.assertNotIsInstance(caught.exception, WebhookVerificationError)

    def test_a_body_that_is_not_json_is_refused_after_the_signature_checks_out(self):
        body = b"not json"
        now = int(time.time())
        headers = {"webhook-id": "msg_1", "webhook-timestamp": str(now), "webhook-signature": sign("msg_1", now, body)}

        self.refused(body, headers, SECRET)

    def test_the_client_has_webhooks_verify_without_a_network(self):
        body, headers = signed(event("message.status", {"id": "m1", "status": "read"}))

        self.assertEqual(Airbox("key_test").webhooks.verify(body, headers, SECRET).type, "message.status")
        self.assertEqual(AsyncAirbox("key_test").webhooks.verify(body, headers, SECRET).type, "message.status")
        self.assertIs(airboxhq.verify_webhook, verify_webhook)


if __name__ == "__main__":
    unittest.main()
