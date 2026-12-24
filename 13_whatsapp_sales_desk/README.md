# D10 · WhatsApp sales desk

A customer writes on WhatsApp. n8n reads the message, scores the lead and drafts a reply. The sales team sees it in Slack, and nothing goes back to the customer until a person presses **Send on WhatsApp**.

The company, customers and messages are invented.

![A lead in Slack waiting for approval](docs/approval.png)

## Try it without any accounts

You need Docker. The demo runs the real n8n next to a local stand-in for WhatsApp and Slack, so nothing leaves your computer.

```bash
cd 13_whatsapp_sales_desk
docker compose up
```

Wait until `http://localhost:8088` shows the simulator (about a minute on the first start, plus the download). Pick a sample message, press **Send**, then approve it on the Slack side. To see the workflows, open `http://localhost:5678` and create a local n8n login.

`docker compose down -v` removes everything it created.

## The six workflows

| File in `workflows/` | What it does |
|---|---|
| `0-create-tables` | Creates the two n8n data tables. Publish it first. |
| `1-whatsapp-intake` | Receives messages, skips repeats, starts one run per message. Also reports replies WhatsApp could not deliver. |
| `2-score-approve-reply` | Scores the lead, posts it to Slack, waits for a decision, sends the reply. |
| `3-remind-waiting-leads` | Every 5 minutes: one reminder for hot leads after 15 minutes and others after 60. |
| `4-morning-summary` | 08:00 Dubai time: leads, replies and median time to reply. |
| `5-error-alert` | Tells Slack when a run fails. |

## The lead score

| Signal | Points |
|---|---|
| Names a product | 20 |
| Quantity: 20 or more / 5 to 19 / 1 to 4 | 30 / 20 / 10 |
| Names a city | 15 |
| Needed within a week / a month / later | 25 / 15 / 5 |
| Gives a budget | 10 |

70 or more is hot, 40 or more is warm. Slack shows the reason for every point. The rules read English and Arabic, and they live in `logic/`, not only inside n8n, so they can be tested.

## Safety rules

- Only people on the approver list can send. n8n checks Slack's signature on every click and Meta's signature on every message.
- The lead is read again just before sending. If the customer has asked to stop, or 24 hours have passed, nothing is sent.
- A reply counts as sent only when WhatsApp returns a message ID. Failures are posted in Slack.
- Drafts never state a price, a stock level or a delivery promise.
- Voice notes, order problems and job requests go to a person without a draft.

## What was tested, and what was not

| | Result |
|---|---|
| Rules (`node --test tests/*.test.js`) | 17 of 17 pass |
| Full runs through n8n 2.50.19 (`node tests/e2e.mjs`, with the demo running) | 16 of 16 pass |
| Fresh messages the rules had not seen (`node eval/run-eval.js`) | **11 of 20** fully right, 14 of 20 sent down the right path |

**Real:** n8n, its own WhatsApp and Slack nodes, the data tables, the pause for approval (it survives a restart of n8n), signatures and time limits.
**Simulated:** the WhatsApp and Slack services. This has not yet run against a live WhatsApp number or Slack workspace.

The first version of the rules got 16 of 30 messages fully right. Those 30 were then used to improve the rules, so the 30 of 30 they score now proves little. The 20 fresh messages are the fairer number. Two of the misses are ways of saying "stop" that the rules do not know ("Take me off your list"), which is one reason a person approves every reply. All 50 messages were written for this demo, not taken from customers. Details are in `outputs/eval.json`.

## Connect your own WhatsApp and Slack

You need an n8n that is reachable on a public HTTPS address: n8n Cloud, or your own server. Enter keys only in n8n under **Credentials**. Never put them in these files.

### 1. Slack

1. Open `slack-app-manifest.json` and replace `YOUR-N8N-ADDRESS`.
2. At [api.slack.com/apps](https://api.slack.com/apps), choose **Create New App**, then **From a manifest**, and paste the file. Install it to your workspace.
3. In n8n, create a **Slack API** credential. *Access Token* is the Bot User OAuth Token (starts with `xoxb-`). *Signature Secret* is the Signing Secret under **Basic Information**. Without the signing secret, the buttons appear but do nothing.
4. Create the channel `#sales-leads` and invite the bot: `/invite @Sales desk`.

### 2. WhatsApp

1. At [developers.facebook.com/apps](https://developers.facebook.com/apps), create an app with the WhatsApp use case. Meta gives you a test number to start with.
2. In n8n, create a **WhatsApp OAuth API** credential with the *App ID* and *App Secret* from **App settings → Basic**. The trigger uses it.
3. Create a **WhatsApp API** credential with an access token and the *WhatsApp Business Account ID* from **API Setup**. The token shown there expires quickly. For daily use, [create a system user token](https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started).
4. Add a payment method in Meta. [Since 1 October 2026](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages/) Meta charges for each reply, and without a payment method replies stop being delivered.

### 3. n8n

1. Import the six files from `workflows/`.
2. Open each WhatsApp and Slack node and choose your credential.
3. In workflow 2, open **Settings** and set the company name, channel and `approver_ids` (Slack member IDs, separated by commas). Empty means anyone in the channel can approve. If you change the channel, change it in every workflow's **Settings**.
4. Publish `0` first, then `5`, `2`, `1`, `3` and `4`. Publishing `1` registers the webhook with Meta for you.
5. Send a WhatsApp message to your number.

**No message arrives?** Meta also needs your app [subscribed to the WhatsApp account](https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/manage-webhooks/): send `POST /<WhatsApp Business Account ID>/subscribed_apps` once with your token. Also check that no other trigger uses the same Meta app, because each app has only one webhook.

## Limits

- Replies are text only. After 24 hours WhatsApp allows only approved templates, and this workflow does not send them.
- The draft cannot be edited in Slack. To say something else, press **I will reply myself**.
- **Open the chat** opens the salesperson's own WhatsApp, so that reply may come from a different number than the one the customer wrote to. Check this with the sales team before going live.
- Names, phone numbers and messages are stored in n8n's data tables and shown in Slack. Agree how long to keep them before using real customers.

## Change the rules

Edit the files in `logic/`, then run:

```bash
node scripts/build-workflows.mjs   # writes the workflow files again
node --test tests/*.test.js
```
