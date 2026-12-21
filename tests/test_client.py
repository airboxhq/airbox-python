import asyncio
import inspect
import io
import json
import os
import pathlib
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import airboxhq
from airboxhq import Airbox, AirboxAccount, AirboxError, AsyncAirbox, AsyncAirboxAccount
from airboxhq import _client


class Handler(BaseHTTPRequestHandler):
    seen = []
    answer = (200, "application/json", b"{}")

    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        Handler.seen.append(
            {
                "method": self.command,
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": self.rfile.read(length),
            }
        )
        status, kind, body = Handler.answer
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_DELETE = _handle

    def log_message(self, *args):
        pass


def reply(status=200, data=None, kind="application/json"):
    body = data if isinstance(data, bytes) else json.dumps(data if data is not None else {}).encode()
    Handler.answer = (status, kind, body)


LINK = {
    "url": "https://connect.test/c/abc",
    "expires_at": "2026-12-26T10:00:00+00:00",
    "connected_channels": ["whatsapp"],
    "created_at": "2026-12-19T10:00:00+00:00",
}
PARAMS = {
    "language": "ru",
    "phone": {"display_name": "Smile", "category": "HEALTH", "description": "Dental clinic"},
    "business": {"name": "Smile LLP", "email": "a@b.kz", "website": "https://b.kz", "country": "KZ"},
}


class ClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d/api/v1" % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.seen = []
        reply(200, {})
        self.client = Airbox("key_test", base_url=self.url)

    def last(self):
        return Handler.seen[-1]

    def json_body(self):
        return json.loads(self.last()["body"])

    def check_json_call(self, method, path):
        seen = self.last()
        self.assertEqual(seen["method"], method)
        self.assertEqual(seen["path"], "/api/v1" + path)
        self.assertEqual(seen["headers"]["authorization"], "Bearer key_test")
        self.assertEqual(seen["headers"]["accept"], "application/json")
        self.assertEqual(seen["headers"]["user-agent"], "airbox-python/0.12.0")

    def test_version(self):
        self.assertEqual(airboxhq.__version__, "0.12.0")
        self.assertEqual(_client.VERSION, "0.12.0")

    def test_send_unchanged(self):
        reply(201, {"id": "m1"})
        out = self.client.messages.send(
            to="+77011234567", channel="whatsapp", type="text", text={"body": "Hi"}, idempotency_key="k1"
        )
        self.assertEqual(out, {"id": "m1"})
        self.check_json_call("POST", "/messages")
        self.assertEqual(self.last()["headers"]["idempotency-key"], "k1")
        self.assertEqual(self.last()["headers"]["content-type"], "application/json")
        self.assertEqual(self.json_body()["text"], {"body": "Hi"})

    def test_get(self):
        reply(200, {"id": "m 1", "status": "sent"})
        self.assertEqual(self.client.messages.get("m 1")["status"], "sent")
        self.check_json_call("GET", "/messages/m%201")
        self.assertNotIn("content-type", self.last()["headers"])

    def test_send_text(self):
        reply(201, {"id": "m2"})
        out = self.client.messages.send_text(to="+7701", body="Hello", idempotency_key="k2")
        self.assertEqual(out, {"id": "m2"})
        self.check_json_call("POST", "/messages")
        self.assertEqual(self.last()["headers"]["idempotency-key"], "k2")
        self.assertEqual(self.last()["headers"]["content-type"], "application/json")
        self.assertEqual(
            self.json_body(), {"to": "+7701", "channel": "auto", "type": "text", "text": {"body": "Hello"}}
        )

    def test_a_whatsapp_user_id_goes_in_to_as_given_and_test_inbound_takes_one(self):
        reply(201, {"id": "m3", "user_id": "KZ.13491208655302741918", "username": None})
        out = self.client.messages.send_text(to="KZ.13491208655302741918", body="Hi")
        self.assertEqual(self.json_body()["to"], "KZ.13491208655302741918")
        self.assertEqual(out["user_id"], "KZ.13491208655302741918")
        self.assertIsNone(out["username"])
        reply(201, {"id": "i1"})
        self.client.test.inbound(from_="KZ.13491208655302741918", text={"body": "Hello"})
        self.check_json_call("POST", "/test/inbound")
        self.assertEqual(self.json_body()["from"], "KZ.13491208655302741918")

    def test_send_text_without_key_has_no_header(self):
        self.client.messages.send_text(to="+7701", body="Hi", channel="instagram")
        self.assertNotIn("idempotency-key", self.last()["headers"])
        self.assertEqual(self.json_body()["channel"], "instagram")

    def test_send_image_with_url_and_caption(self):
        self.client.messages.send_image(to="+7701", url="https://x.test/a.jpg", caption="Look")
        self.assertEqual(
            self.json_body(),
            {
                "to": "+7701",
                "channel": "auto",
                "type": "image",
                "image": {"url": "https://x.test/a.jpg", "caption": "Look"},
            },
        )

    def test_send_image_with_media_id_leaves_out_caption(self):
        self.client.messages.send_image(to="+7701", media_id="med_1")
        self.assertEqual(self.json_body()["image"], {"media_id": "med_1"})

    def test_send_video(self):
        self.client.messages.send_video(to="+7701", media_id="med_2", caption="Clip", channel="whatsapp")
        body = self.json_body()
        self.assertEqual(body["type"], "video")
        self.assertEqual(body["channel"], "whatsapp")
        self.assertEqual(body["video"], {"media_id": "med_2", "caption": "Clip"})

    def test_send_audio(self):
        self.client.messages.send_audio(to="+7701", url="https://x.test/a.mp3")
        body = self.json_body()
        self.assertEqual(body["type"], "audio")
        self.assertEqual(body["audio"], {"url": "https://x.test/a.mp3"})

    def test_send_document_with_its_filename(self):
        self.client.messages.send_document(to="+7701", url="https://x.test/1042.pdf", filename="invoice-1042.pdf")
        body = self.json_body()
        self.assertEqual(body["type"], "document")
        self.assertEqual(body["document"], {"url": "https://x.test/1042.pdf", "filename": "invoice-1042.pdf"})

    def test_send_buttons_list_and_location_leave_out_what_is_not_given(self):
        options = [{"id": "pickup-today", "title": "Today"}, {"id": "pickup-tomorrow", "title": "Tomorrow"}]
        self.client.messages.send_buttons(to="+7701", body="When?", options=options, idempotency_key="b1")
        self.assertEqual(self.json_body()["buttons"], {"body": "When?", "options": options})
        self.assertEqual(self.last()["headers"]["idempotency-key"], "b1")

        sections = [{"title": "Today", "rows": [{"id": "today-18", "title": "18:00 to 20:00"}]}]
        self.client.messages.send_list(to="+7701", body="When?", button="Pick", sections=sections, channel="whatsapp")
        self.assertEqual(
            self.json_body(),
            {"to": "+7701", "channel": "whatsapp", "type": "list", "list": {"body": "When?", "button": "Pick", "sections": sections}},
        )

        self.client.messages.send_location(to="+7701", latitude=43.238949, longitude=76.889709, name="Pickup point")
        self.assertEqual(self.json_body()["location"], {"latitude": 43.238949, "longitude": 76.889709, "name": "Pickup point"})

    def test_send_voice(self):
        self.client.messages.send_voice(to="+7701", media_id="med_3", idempotency_key="v1")
        body = self.json_body()
        self.assertEqual(body["type"], "voice")
        self.assertEqual(body["voice"], {"media_id": "med_3"})
        self.assertEqual(self.last()["headers"]["idempotency-key"], "v1")

    def test_media_source_needs_exactly_one(self):
        with self.assertRaises(ValueError):
            self.client.messages.send_image(to="+7701")
        with self.assertRaises(ValueError):
            self.client.messages.send_voice(to="+7701", url="u", media_id="m")
        self.assertEqual(Handler.seen, [])

    def test_templates_list_returns_data(self):
        reply(200, {"data": [{"name": "order_ready"}]})
        self.assertEqual(self.client.templates.list(), [{"name": "order_ready"}])
        self.check_json_call("GET", "/templates")

    def test_templates_send_positional(self):
        reply(201, {"id": "m3"})
        out = self.client.templates.send(
            "order_ready", to="+7701", language="ru", parameters=["1042"], idempotency_key="t1"
        )
        self.assertEqual(out, {"id": "m3"})
        self.check_json_call("POST", "/messages")
        self.assertEqual(self.last()["headers"]["idempotency-key"], "t1")
        self.assertEqual(self.last()["headers"]["content-type"], "application/json")
        self.assertEqual(
            self.json_body(),
            {
                "to": "+7701",
                "channel": "whatsapp",
                "type": "template",
                "template": {"name": "order_ready", "language": "ru", "parameters": ["1042"]},
            },
        )

    def test_templates_send_named_and_without_parameters(self):
        self.client.templates.send("a", to="+7701", language="en", parameters={"order": "1"})
        self.assertEqual(self.json_body()["template"]["parameters"], {"order": "1"})
        self.client.templates.send("a", to="+7701", language="en")
        self.assertEqual(self.json_body()["template"], {"name": "a", "language": "en"})

    def multipart_parts(self):
        seen = self.last()
        kind = seen["headers"]["content-type"]
        self.assertTrue(kind.startswith("multipart/form-data; boundary="))
        boundary = kind.split("boundary=")[1]
        raw = seen["body"].split(("--" + boundary).encode())
        self.assertEqual(raw[0], b"")
        self.assertEqual(raw[-1], b"--\r\n")
        parts = {}
        for part in raw[1:-1]:
            head, content = part.split(b"\r\n\r\n", 1)
            lines = head.strip(b"\r\n").decode().split("\r\n")
            name = lines[0].split('name="')[1].split('"')[0]
            parts[name] = (lines, content[:-2])
        return parts

    def test_upload_bytes(self):
        reply(201, {"id": "med_9"})
        out = self.client.media.upload(b"\x89PNG\r\n", filename="logo.png")
        self.assertEqual(out, {"id": "med_9"})
        self.assertEqual(self.last()["method"], "POST")
        self.assertEqual(self.last()["path"], "/api/v1/media")
        self.assertEqual(self.last()["headers"]["authorization"], "Bearer key_test")
        self.assertEqual(self.last()["headers"]["accept"], "application/json")
        parts = self.multipart_parts()
        self.assertEqual(parts["channel"][1], b"whatsapp")
        lines, content = parts["file"]
        self.assertIn('filename="logo.png"', lines[0])
        self.assertEqual(lines[1], "Content-Type: image/png")
        self.assertEqual(content, b"\x89PNG\r\n")

    def test_upload_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "note.pdf")
            with open(path, "wb") as handle:
                handle.write(b"%PDF")
            self.client.media.upload(path, channel="instagram")
            parts = self.multipart_parts()
            self.assertEqual(parts["channel"][1], b"instagram")
            self.assertIn('filename="note.pdf"', parts["file"][0][0])
            self.assertEqual(parts["file"][0][1], "Content-Type: application/pdf")
            self.assertEqual(parts["file"][1], b"%PDF")
            self.client.media.upload(pathlib.Path(path))
            self.assertIn('filename="note.pdf"', self.multipart_parts()["file"][0][0])

    def test_upload_file_object_and_defaults(self):
        self.client.media.upload(io.BytesIO(b"abc"))
        lines, content = self.multipart_parts()["file"]
        self.assertIn('filename="file"', lines[0])
        self.assertEqual(lines[1], "Content-Type: application/octet-stream")
        self.assertEqual(content, b"abc")
        self.client.media.upload(io.BytesIO(b"abc"), filename="a.bin", content_type="audio/ogg")
        lines, _ = self.multipart_parts()["file"]
        self.assertEqual(lines[1], "Content-Type: audio/ogg")

    def test_upload_file_object_takes_name_from_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "clip.mp4")
            with open(path, "wb") as handle:
                handle.write(b"vid")
            with open(path, "rb") as handle:
                self.client.media.upload(handle)
            lines, content = self.multipart_parts()["file"]
            self.assertIn('filename="clip.mp4"', lines[0])
            self.assertEqual(lines[1], "Content-Type: video/mp4")
            self.assertEqual(content, b"vid")

    def test_download_returns_bytes(self):
        payload = bytes(range(256))
        reply(200, payload, "image/png")
        self.assertEqual(self.client.media.download("med/1"), payload)
        seen = self.last()
        self.assertEqual(seen["method"], "GET")
        self.assertEqual(seen["path"], "/api/v1/media/med%2F1")
        self.assertEqual(seen["headers"]["accept"], "*/*")
        self.assertEqual(seen["headers"]["authorization"], "Bearer key_test")

    def test_download_error_is_decoded(self):
        reply(404, {"error": {"code": "not_found", "message": "No such media.", "request_id": "req_2"}})
        with self.assertRaises(AirboxError) as caught:
            self.client.media.download("nope")
        self.assertEqual((caught.exception.code, caught.exception.status), ("not_found", 404))
        self.assertEqual(caught.exception.request_id, "req_2")

    def test_grant_consent(self):
        reply(201, {"phone": "+77011234567", "consent": True})
        out = self.client.contacts.grant_consent("+77011234567")
        self.assertEqual(out["consent"], True)
        self.check_json_call("POST", "/contacts/%2B77011234567/consent")
        self.assertEqual(self.last()["body"], b"")
        self.assertNotIn("content-type", self.last()["headers"])

    def test_withdraw_consent(self):
        self.client.contacts.withdraw_consent("+77011234567")
        self.check_json_call("DELETE", "/contacts/%2B77011234567/consent")
        self.assertEqual(self.last()["body"], b"")

    def test_contacts_list_sends_only_given_params_and_encodes_phone(self):
        page = {"data": [{"id": "c1", "phone": "+77011234567"}], "has_more": False}
        reply(200, page)
        out = self.client.contacts.list(phone="+77011234567", limit=50, after="c0")
        self.assertEqual(out, page)
        self.check_json_call("GET", "/contacts?phone=%2B77011234567&limit=50&after=c0")
        self.assertEqual(self.last()["body"], b"")
        self.assertNotIn("content-type", self.last()["headers"])
        self.client.contacts.list()
        self.assertEqual(self.last()["path"], "/api/v1/contacts")
        self.client.contacts.list(limit=5)
        self.assertEqual(self.last()["path"], "/api/v1/contacts?limit=5")

    def test_contacts_get_encodes_id(self):
        reply(200, {"id": "a/b", "name": "Asel", "phone": None})
        out = self.client.contacts.get("a/b")
        self.assertEqual(out["name"], "Asel")
        self.check_json_call("GET", "/contacts/a%2Fb")

    def test_contacts_list_messages_pages_with_direction(self):
        page = {
            "data": [
                {"direction": "outbound", "id": "m2", "to": "+77011234567", "status": "read"},
                {"direction": "inbound", "id": "m1", "from": "+77011234567"},
            ],
            "has_more": True,
        }
        reply(200, page)
        out = self.client.contacts.list_messages("c/1", limit=50, after="m0")
        self.assertEqual([m["direction"] for m in out["data"]], ["outbound", "inbound"])
        self.assertTrue(out["has_more"])
        self.check_json_call("GET", "/contacts/c%2F1/messages?limit=50&after=m0")
        self.client.contacts.list_messages("c1")
        self.assertEqual(self.last()["path"], "/api/v1/contacts/c1/messages")

    def test_contacts_get_not_found(self):
        reply(404, {"error": {"code": "not_found", "message": "No such contact.", "request_id": "req_3"}})
        with self.assertRaises(AirboxError) as caught:
            self.client.contacts.get("nope")
        self.assertEqual((caught.exception.code, caught.exception.status), ("not_found", 404))
        self.assertEqual(caught.exception.request_id, "req_3")

    def test_async_contacts_list_messages(self):
        async def run():
            reply(200, {"data": [{"direction": "inbound"}], "has_more": False})
            async with AsyncAirbox("key_test", base_url=self.url) as client:
                return await client.contacts.list_messages("c1", limit=1)

        out = asyncio.run(run())
        self.assertEqual(out["data"][0]["direction"], "inbound")
        self.assertEqual(self.last()["path"], "/api/v1/contacts/c1/messages?limit=1")

    def test_channels_list_hands_on_the_free_replies_and_none_without_them(self):
        free = {"used": 812, "limit": 1000, "month": "2026-12", "runs_out_on": "2026-12-27", "as_of": "2026-12-21T08:00:00+05:00"}
        reply(200, {"data": [{"channel": "whatsapp", "health": {"status": "available", "reasons": [], "free_replies": free}}]})
        self.assertEqual(self.client.channels.list()[0]["health"]["free_replies"], free)
        reply(200, {"data": [{"channel": "whatsapp", "health": {"status": "limited", "reasons": [{"part": "business", "status": "limited", "cause": "business_not_verified"}]}}]})
        health = self.client.channels.list()[0]["health"]
        self.assertIsNone(health.get("free_replies"))
        self.assertEqual(health["reasons"][0]["cause"], "business_not_verified")

    def test_channels_list(self):
        reply(200, {"data": [{"id": "ch_1", "type": "whatsapp"}]})
        self.assertEqual(self.client.channels.list(), [{"id": "ch_1", "type": "whatsapp"}])
        self.check_json_call("GET", "/channels")

    def test_test_inbound(self):
        reply(201, {"id": "in_1"})
        out = self.client.test.inbound(**{"from": "+7701"}, text={"body": "Hi"}, name="Aida")
        self.assertEqual(out, {"id": "in_1"})
        self.check_json_call("POST", "/test/inbound")
        self.assertEqual(self.last()["headers"]["content-type"], "application/json")
        self.assertEqual(self.json_body(), {"from": "+7701", "text": {"body": "Hi"}, "name": "Aida"})

    def test_test_inbound_from_underscore(self):
        self.client.test.inbound(from_="+7701", text={"body": "Hi"})
        self.assertEqual(self.json_body(), {"from": "+7701", "text": {"body": "Hi"}})

    def test_test_inbound_reaction_edit_and_story_reply(self):
        reply(201, {"message_id": "m1", "action": "added"})
        out = self.client.test.inbound(
            from_="+7701", type="reaction", reaction={"message_id": "m1", "emoji": "x", "action": "added"}
        )
        self.assertEqual(out["action"], "added")
        self.assertEqual(
            self.json_body(),
            {"from": "+7701", "type": "reaction", "reaction": {"message_id": "m1", "emoji": "x", "action": "added"}},
        )
        reply(201, {"id": "m1", "edit_count": 1})
        self.client.test.inbound(from_="+7701", type="edit", edit={"message_id": "m1", "text": "New"})
        self.assertEqual(
            self.json_body(), {"from": "+7701", "type": "edit", "edit": {"message_id": "m1", "text": "New"}}
        )
        reply(201, {"id": "m2", "reply_to": {"type": "story", "id": "s1", "url": None}})
        self.client.test.inbound(from_="+7701", text={"body": "Hi"}, reply_to={"type": "story", "id": "s1"})
        self.assertEqual(
            self.json_body(), {"from": "+7701", "text": {"body": "Hi"}, "reply_to": {"type": "story", "id": "s1"}}
        )

    def test_error_answer(self):
        reply(422, {"error": {"code": "outside_window", "message": "Use a template.", "request_id": "req_1"}})
        with self.assertRaises(AirboxError) as caught:
            self.client.messages.send_text(to="+7701", body="Hi")
        error = caught.exception
        self.assertEqual((error.code, error.status, error.request_id), ("outside_window", 422, "req_1"))
        self.assertEqual(str(error), "outside_window: Use a template. (req_1)")

    def test_error_answer_without_json(self):
        reply(502, b"<html>", "text/html")
        with self.assertRaises(AirboxError) as caught:
            self.client.channels.list()
        self.assertEqual((caught.exception.code, caught.exception.status), ("http_502", 502))

    def test_network_error(self):
        with self.assertRaises(AirboxError) as caught:
            Airbox("k", base_url="http://127.0.0.1:1").channels.list()
        self.assertEqual(caught.exception.code, "network_error")

    def test_async_mirrors_every_call(self):
        async_client = AsyncAirbox("key_test", base_url=self.url)
        for resource in ("messages", "templates", "media", "contacts", "channels", "connect_link", "workspace", "test"):
            public = [n for n in dir(getattr(self.client, resource)) if not n.startswith("_")]
            self.assertTrue(public)
            for name in public:
                method = getattr(getattr(async_client, resource), name)
                self.assertTrue(inspect.iscoroutinefunction(method), f"{resource}.{name}")

    def test_async_calls(self):
        async def run():
            async with AsyncAirbox("key_test", base_url=self.url) as client:
                reply(200, {"data": [{"name": "t"}]})
                templates = await client.templates.list()
                reply(201, {"id": "m5"})
                sent = await client.messages.send_text(to="+7701", body="Hi", idempotency_key="a1")
                reply(200, b"bytes", "application/octet-stream")
                data = await client.media.download("m")
                return templates, sent, data

        templates, sent, data = asyncio.run(run())
        self.assertEqual(templates, [{"name": "t"}])
        self.assertEqual(sent, {"id": "m5"})
        self.assertEqual(data, b"bytes")
        self.assertEqual(Handler.seen[1]["headers"]["idempotency-key"], "a1")

    def test_async_error(self):
        async def run():
            reply(401, {"error": {"code": "unauthorized", "message": "Bad key."}})
            await AsyncAirbox("key_test", base_url=self.url).channels.list()

        with self.assertRaises(AirboxError):
            asyncio.run(run())


    def test_connect_link_create(self):
        reply(201, LINK)
        out = self.client.connect_link.create(**PARAMS, idempotency_key="client-1042")
        self.assertEqual(out, LINK)
        self.assertEqual(out["connected_channels"], ["whatsapp"])
        self.check_json_call("POST", "/connect_link")
        self.assertEqual(self.last()["headers"]["idempotency-key"], "client-1042")
        self.assertEqual(self.last()["headers"]["content-type"], "application/json")
        self.assertEqual(self.json_body(), PARAMS)

    def test_connect_link_create_without_params(self):
        reply(201, LINK)
        self.client.connect_link.create()
        self.assertEqual(self.json_body(), {})
        self.assertNotIn("idempotency-key", self.last()["headers"])

    def test_connect_link_get_and_revoke(self):
        reply(200, LINK)
        self.assertEqual(self.client.connect_link.get()["url"], LINK["url"])
        self.check_json_call("GET", "/connect_link")
        reply(204, b"")
        self.assertIsNone(self.client.connect_link.revoke())
        self.assertEqual(self.last()["method"], "DELETE")
        self.assertEqual(self.last()["path"], "/api/v1/connect_link")

    def test_workspace_get(self):
        body = {
            "workspace": {"id": "w1", "name": "Smile Clinic"},
            "claim_by": None,
            "live": False,
            "to_go_live": [{"step": "webhook", "by": "person", "done": True, "title": "Set", "description": "Set it."}],
        }
        reply(200, body)
        out = self.client.workspace.get()
        self.assertEqual(out["workspace"]["name"], "Smile Clinic")
        self.assertIsNone(out["claim_by"])
        self.assertEqual(out["to_go_live"][0]["step"], "webhook")
        self.check_json_call("GET", "/workspace")

    def test_workspace_client_refuses_an_account_key(self):
        with self.assertRaisesRegex(ValueError, "Use AirboxAccount for an account key"):
            Airbox("abx_acct_1")

    def test_async_connect_link_and_workspace(self):
        async def run():
            async with AsyncAirbox("key_test", base_url=self.url) as client:
                reply(201, LINK)
                link = await client.connect_link.create(language="en", idempotency_key="a1")
                reply(200, {"workspace": {"id": "w1", "name": "X"}, "claim_by": None, "live": False, "to_go_live": []})
                return link, await client.workspace.get()

        link, current = asyncio.run(run())
        self.assertEqual(link["url"], LINK["url"])
        self.assertEqual(current["workspace"]["id"], "w1")


class AccountTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d/api/v1" % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.seen = []
        reply(200, {})
        self.account = AirboxAccount("abx_acct_1", base_url=self.url)

    def last(self):
        return Handler.seen[-1]

    def json_body(self):
        return json.loads(self.last()["body"])

    def check_call(self, method, path):
        seen = self.last()
        self.assertEqual(seen["method"], method)
        self.assertEqual(seen["path"], "/api/v1" + path)
        self.assertEqual(seen["headers"]["authorization"], "Bearer abx_acct_1")
        self.assertEqual(seen["headers"]["accept"], "application/json")
        self.assertEqual(seen["headers"]["user-agent"], "airbox-python/0.12.0")

    def test_account_get(self):
        body = {"id": "a1", "name": "Zerno", "created_at": "2026-10-09T09:30:00+00:00", "workspaces": 2, "webhook": {"url": None, "events": []}}
        reply(200, body)
        out = self.account.get()
        self.assertEqual(out["workspaces"], 2)
        self.assertIsNone(out["webhook"]["url"])
        self.check_call("GET", "/account")

    def test_account_get_with_and_without_a_balance(self):
        body = {"id": "a1", "name": "Zerno", "created_at": "2026-10-09T09:30:00+00:00", "workspaces": 2, "webhook": {"url": None, "events": []}}
        reply(200, body)
        self.assertIsNone(self.account.get().get("balance"))
        reply(200, {**body, "balance": {"amount": 499000, "currency": "KZT"}})
        out = self.account.get()
        self.assertEqual(out["balance"]["amount"], 499000)
        self.assertEqual(out["balance"]["currency"], "KZT")

    def test_workspaces_list_and_get(self):
        state = {"id": "w1", "name": "Smile", "live": False, "to_go_live": []}
        reply(200, {"data": [state]})
        self.assertEqual(self.account.workspaces.list(), [state])
        self.check_call("GET", "/account/workspaces")
        reply(200, {**state, "channels": []})
        out = self.account.workspaces.get("a/b")
        self.assertEqual(out["channels"], [])
        self.check_call("GET", "/account/workspaces/a%2Fb")

    def test_workspaces_create_shows_the_keys_once(self):
        def key(mode):
            return {"id": "k_" + mode, "name": mode, "mode": mode, "key": f"abx_{mode}_secret", "created_at": "2026-12-19T10:00:00+00:00"}

        reply(201, {"id": "w1", "name": "Smile", "live": False, "to_go_live": [], "keys": {"live": key("live"), "test": key("test")}})
        created = self.account.workspaces.create("Smile", idempotency_key="client-1042")
        self.check_call("POST", "/account/workspaces")
        self.assertEqual(self.last()["headers"]["idempotency-key"], "client-1042")
        self.assertEqual(self.last()["headers"]["content-type"], "application/json")
        self.assertEqual(self.json_body(), {"name": "Smile"})
        self.assertEqual(created["keys"]["live"]["key"], "abx_live_secret")
        self.assertEqual(created["keys"]["test"]["mode"], "test")
        reply(201, {"id": "w1", "name": "Smile", "live": False, "to_go_live": []})
        replayed = self.account.workspaces.create("Smile", idempotency_key="client-1042")
        self.assertNotIn("keys", replayed)

    def test_connect_link_by_workspace(self):
        reply(201, LINK)
        out = self.account.connect_link.create("w/1", language="en", phone=PARAMS["phone"], idempotency_key="k9")
        self.assertEqual(out["expires_at"], LINK["expires_at"])
        self.check_call("POST", "/account/workspaces/w%2F1/connect_link")
        self.assertEqual(self.last()["headers"]["idempotency-key"], "k9")
        self.assertEqual(self.json_body(), {"language": "en", "phone": PARAMS["phone"]})
        reply(200, LINK)
        self.account.connect_link.get("w/1")
        self.check_call("GET", "/account/workspaces/w%2F1/connect_link")
        reply(204, b"")
        self.assertIsNone(self.account.connect_link.revoke("w/1"))
        self.check_call("DELETE", "/account/workspaces/w%2F1/connect_link")

    def test_constructor_refusals(self):
        for key in ("abx_live_1", "abx_test_1"):
            with self.assertRaisesRegex(ValueError, "Use Airbox for a workspace key"):
                AirboxAccount(key)
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "An account key is required"):
                AirboxAccount()

    def test_key_from_the_environment(self):
        with mock.patch.dict(os.environ, {"AIRBOX_ACCOUNT_KEY": "abx_acct_env"}):
            AirboxAccount(base_url=self.url).get()
        self.assertEqual(self.last()["headers"]["authorization"], "Bearer abx_acct_env")

    def test_wrong_key_codes_are_readable(self):
        reply(403, {"error": {"code": "account_key_required", "message": "Use an account key.", "request_id": "req_2"}})
        with self.assertRaises(AirboxError) as caught:
            Airbox("key_test", base_url=self.url).request("GET", "/account")
        self.assertEqual((caught.exception.code, caught.exception.status), ("account_key_required", 403))
        reply(403, {"error": {"code": "workspace_key_required", "message": "Use a workspace key.", "request_id": "req_3"}})
        with self.assertRaises(AirboxError) as caught:
            self.account.get()
        self.assertEqual(caught.exception.code, "workspace_key_required")
        self.assertEqual(caught.exception.request_id, "req_3")

    def test_async_mirrors_every_call(self):
        async_account = AsyncAirboxAccount("abx_acct_1", base_url=self.url)
        self.assertTrue(inspect.iscoroutinefunction(async_account.get))
        for resource in ("workspaces", "connect_link"):
            public = [n for n in dir(getattr(self.account, resource)) if not n.startswith("_")]
            self.assertTrue(public)
            for name in public:
                self.assertTrue(inspect.iscoroutinefunction(getattr(getattr(async_account, resource), name)), f"{resource}.{name}")

    def test_async_calls(self):
        async def run():
            async with AsyncAirboxAccount("abx_acct_1", base_url=self.url) as account:
                reply(200, {"data": [{"id": "w1"}]})
                listed = await account.workspaces.list()
                reply(204, b"")
                await account.connect_link.revoke("w1")
                return listed

        self.assertEqual(asyncio.run(run()), [{"id": "w1"}])
        self.assertEqual(self.last()["method"], "DELETE")


if __name__ == "__main__":
    unittest.main()
