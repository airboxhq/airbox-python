# Airbox Python SDK

Send WhatsApp and Instagram messages with [Airbox](https://airboxhq.dev) from Python: one REST API for both.

The [docs](https://airboxhq.dev/docs) cover the API, [this SDK's page](https://airboxhq.dev/docs/sdks/python) shows every call in it with its endpoint, and [llms-full.txt](https://airboxhq.dev/llms-full.txt) gives a coding agent the whole API in one file.

Every call of the API, grouped by resource: messages, templates, media, contacts, channels, test and webhooks.

Start with the [quickstart](https://airboxhq.dev/docs/quickstart), test it on the simulator with [test mode](https://airboxhq.dev/docs/test-mode), and read [going live](https://airboxhq.dev/docs/going-live) before a client sends real messages.

## Install

```bash
pip install airboxhq
```

Python 3.9 or newer. No dependencies.

## Make the client

```python
import os

from airboxhq import Airbox

client = Airbox(api_key=os.environ["AIRBOX_API_KEY"])
```

The key falls back to `AIRBOX_API_KEY` when you leave it out. A test key sends to the simulator, so you can try every call before connecting a number.

## Messages

See [Sending messages](https://airboxhq.dev/docs/sending).

```python
data = client.messages.send_text(
    to="+77011234567",
    body="Your order is ready",
    idempotency_key="order-1042",
)

print(data)
```

`channel` defaults to `"auto"`, which replies on the channel the customer last wrote on. The same `idempotency_key` within 24 hours never sends twice.

`to` takes a phone in E.164, a WhatsApp `user_id` such as `KZ.13491208655302741918` or an Instagram id. A WhatsApp customer who shares no number has `from` as `None` on their message and a `user_id` to answer by:

```python
client.messages.send_text(to=message["user_id"], body="Thanks, we got it")
```

A `user_id` that has not written yet gets `recipient_unknown`, and a message that needs a phone, such as an authentication template, gets `phone_required`.

Images, video, audio, voice and documents take a `url` or the `media_id` of an upload. Images, video and documents take a `caption` too, and a document a `filename`.

```python
client.messages.send_image(to="+77011234567", url="https://example.com/receipt.jpg", caption="Your receipt")
client.messages.send_video(to="+77011234567", media_id="med_123")
client.messages.send_audio(to="+77011234567", url="https://example.com/song.mp3")
client.messages.send_voice(to="+77011234567", media_id="med_456")
client.messages.send_document(to="+77011234567", url="https://example.com/1042.pdf", filename="invoice-1042.pdf")
```

`send_buttons`, `send_list` and `send_location` send reply buttons, a list to choose from and a point on the map. Lists and locations go on WhatsApp only.

```python
client.messages.send_buttons(
    to="+77011234567",
    body="Your order is ready. When will you pick it up?",
    options=[{"id": "pickup-today", "title": "Today"}, {"id": "pickup-tomorrow", "title": "Tomorrow"}],
)
```

A tap comes back in `message.received` as `button_reply`, with your `id` and the message it answers in `reply_to`. A choice in a list comes back as `list_reply`.

`messages.send(**params)` still takes the body of `POST /v1/messages` as it is. Read a message back with its status:

```python
message = client.messages.get(data["id"])
print(message["status"])
```

## Templates

See [Templates](https://airboxhq.dev/docs/templates).

A template is how you write first, outside the 24 hour window.

```python
templates = client.templates.list()

client.templates.send(
    "order_ready",
    to="+77011234567",
    language="ru",
    parameters=["1042"],
)
```

`parameters` is a list for positional placeholders or a dict for named ones. `channel` defaults to `"whatsapp"`.

## Media

See [Media](https://airboxhq.dev/docs/media).

```python
uploaded = client.media.upload("receipt.pdf")
client.messages.send_image(to="+77011234567", media_id=uploaded["id"])

data = client.media.download("med_123")
with open("photo.jpg", "wb") as file:
    file.write(data)
```

`upload` takes bytes, a path or a binary file object. Pass `filename` and `content_type` when they cannot be guessed. `download` returns the raw bytes.

## Webhooks

See [Webhooks](https://airboxhq.dev/docs/webhooks).

Airbox calls your webhook when a customer writes, a message changes status or a channel changes. Check each call
before you trust it. `verify_webhook` needs no API key, only the signing secret of the webhook, which starts with
`whsec_`. Set it as `AIRBOX_WEBHOOK_SECRET` or pass it as the third argument.

```python
from flask import Flask, request

from airboxhq import MessageReceivedEvent, WebhookVerificationError, verify_webhook

app = Flask(__name__)


@app.post("/airbox/webhook")
def airbox_webhook():
    try:
        event = verify_webhook(request.get_data(), request.headers)
    except WebhookVerificationError:
        return "", 400

    if isinstance(event, MessageReceivedEvent):
        print(event.data["from"], event.data["text"]["body"])

    return "", 200
```

Pass the raw body exactly as it arrived, `request.get_data()` here. A body parsed and written again as JSON no longer
matches the signature. `payload` is bytes or a string and `headers` is any mapping. `client.webhooks.verify(...)`
takes the same arguments.

A webhook that does not verify raises `WebhookVerificationError`, so answer 400. A missing or invalid secret raises
`ValueError`, because that is a mistake in your setup. A timestamp more than 300 seconds from your clock is refused.
Pass `tolerance=600` to change it.

The event has `id`, `type`, `mode`, `timestamp`, `workspace` and `data`. `id` is the `webhook-id` header, the same on
every retry, so skip an id you have handled. `mode` is `"test"` for the simulator and the test event, `"live"` for real
channels, so one address can hear both, and `None` on events sent before 12 December 2026.
`data` is a dict as the API sends it. The classes:

- `MessageReceivedEvent` for `message.received`, with an `InboundMessage` in `data`.
- `MessageReactionEvent` for `message.reaction`, with a `Reaction` in `data`.
- `MessageEditedEvent` for `message.edited`, with an `Edit` in `data`.
- `MessageStatusEvent` and `MessageRefusedEvent` for `message.status` and `message.refused`, with a `Message`.
- `ChannelUpdatedEvent` for `channel.updated`, with a `Channel`.
- `WebhookTestEvent` for `webhook.test`, with `{"message": ...}`.

A type this version does not know comes back as a plain `WebhookEvent`, with `data` untouched, so a new event never
breaks your receiver. The [webhook docs](https://airboxhq.dev/docs/webhooks) list every event.

To try a receiver on your computer, the [Airbox CLI](https://github.com/airboxhq/cli) forwards your workspace's test
events to it, signed as Airbox signs them. It takes a test key from `AIRBOX_API_KEY` and saves the listen secret as
`AIRBOX_WEBHOOK_SECRET` in `.env`:

```bash
npx -y @airboxhq/cli webhooks listen --forward-to http://localhost:5000/airbox/webhook
```

## Contacts

```python
page = client.contacts.list(phone="+77011234567")
print(page["data"], page["has_more"])

contact = client.contacts.get(page["data"][0]["id"])

conversation = client.contacts.list_messages(contact["id"], limit=50)
print([message["direction"] for message in conversation["data"]])

client.contacts.grant_consent("+77011234567")
client.contacts.withdraw_consent("+77011234567")
```

`list` and `list_messages` return a page, `{"data": [...], "has_more": ...}`, newest first for messages. Pass the `id` of the last item as `after` to get the next page, and `limit` (1 to 100) to size it. Params you leave out are not sent.

## Channels

See [Channels](https://airboxhq.dev/docs/channels).

On a WhatsApp number, `health.free_replies` holds the month's free replies: `used`, `limit`, `month`, `runs_out_on` and `as_of`. It is `None` until Meta has sent the month's figures.

```python
for channel in client.channels.list():
    print(channel)
```

## Test

See [Test mode](https://airboxhq.dev/docs/test-mode).

Simulate a customer writing to you. Only a test key may call it, otherwise the API answers `test_key_required`.

```python
client.test.inbound(from_="+77011234567", text={"body": "Hello"}, name="Aida")
```

With `type="button_reply"` and `button_reply={"id": ..., "title": ...}` it taps the last buttons the test key sent that number. `list_reply` and `location` work the same way. `type="reaction"` with `reaction={"message_id": ..., "emoji": ..., "action": "added"}` answers a reaction, `type="edit"` with `edit={"message_id": ..., "text": ...}` an edit, and `reply_to={"type": "story", "id": ..., "url": ...}` on a text makes it a story reply.

A message from Instagram can answer a story, so `reply_to` on an `InboundMessage` is `{"type": "story", "id": ..., "url": ...}` or `None`, and `edited_at` is when the customer last edited it, `None` when they never did.

## Connect link

See [Connecting a client](https://airboxhq.dev/docs/connecting).

```python
link = client.connect_link.create(
    language="en",
    phone={"display_name": "Smile Clinic", "category": "HEALTH", "description": "Dental clinic in Almaty"},
    business={"name": "Smile Clinic LLP", "email": "hello@smile.kz", "website": "https://smile.kz", "country": "KZ"},
    idempotency_key="client-1042",
)
print(link["url"], link["expires_at"], link["connected_channels"])

open_link = client.connect_link.get()
client.connect_link.revoke()
```

Send the `url` to your client. They connect WhatsApp and Instagram on that page, and `channel.updated` tells you when a channel connects. The link works for 7 days and replaces the open one. It needs a live key. `get` raises `not_found` when no link is open, and `revoke` returns `None`. The same `idempotency_key` within 24 hours returns the first link. Meta takes `phone["display_name"]`, `phone["category"]` and `phone["description"]` together, so send all three or none.

## Workspace

See [Clients and workspaces](https://airboxhq.dev/docs/workspaces).

```python
current = client.workspace.get()
print(current["workspace"]["name"], current["live"], [s for s in current["to_go_live"] if not s["done"]])
```

The workspace the key works in and the steps left before it goes live.

## Account key

An account key, `abx_acct_...`, sets up workspaces and their connect links for your clients. It sends no messages. `AirboxAccount` takes it and `Airbox` refuses it, the other way round for a workspace key. The key defaults to `AIRBOX_ACCOUNT_KEY`.

While the wallet is on, `get()` also returns `balance`: `amount` in the currency's minor units, and `currency`, such as `KZT`. Without the wallet it is absent or `None`.

```python
import os

from airboxhq import AirboxAccount

account = AirboxAccount(os.environ["AIRBOX_ACCOUNT_KEY"])

me = account.get()
workspaces = account.workspaces.list()
workspace = account.workspaces.get(workspaces[0]["id"])

created = account.workspaces.create("Smile Clinic", idempotency_key="client-1042")
print(created["keys"]["live"]["key"], created["keys"]["test"]["key"])

link = account.connect_link.create(created["id"], language="en", idempotency_key="client-1042")
account.connect_link.get(created["id"])
account.connect_link.revoke(created["id"])
```

`keys` holds the workspace's live and test keys, shown this once. A retry with the same `idempotency_key` and name makes no second workspace and answers it without `keys`, so keep the keys from the first answer. The connect link takes the same params and returns the same `ConnectLink` as the workspace client, with no live key needed first. `AsyncAirboxAccount` is the same for asyncio.

## With asyncio

```python
import asyncio
import os

from airboxhq import AsyncAirbox


async def main():
    async with AsyncAirbox(api_key=os.environ["AIRBOX_API_KEY"]) as client:
        data = await client.messages.send_text(to="+77011234567", body="Hi")
        print(data)


asyncio.run(main())
```

Every resource and call is here, awaited: `await client.templates.list()`.

## Errors

See [Errors and retries](https://airboxhq.dev/docs/errors-retries).

A refused request raises `airboxhq.AirboxError` with the API's own code and the request id:

```python
from airboxhq import AirboxError

try:
    client.messages.send_text(to="+77011234567", body="Hi")
except AirboxError as error:
    print(error.code, error.request_id)
```

A workspace key on an account call raises `account_key_required`, and an account key on a workspace call `workspace_key_required`.

## License

MIT
