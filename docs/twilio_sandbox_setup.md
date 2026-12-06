# Twilio WhatsApp Sandbox Development & Testing Guide

This guide details how to develop and test **LeadFlow AI** locally using the Twilio WhatsApp Sandbox without touching or migrating your production WhatsApp number.

---

## 1. What is the Twilio WhatsApp Sandbox?

The Twilio WhatsApp Sandbox allows developers to prototype WhatsApp messaging with Twilio Programmable Messaging immediately without waiting for Meta Business Verification or production number approval.

- **Sandbox Number**: Twilio provides a shared business number, typically `whatsapp:+14155238886`.
- **Sandbox Keyword**: Twilio assigns your account a unique join phrase, e.g., `join <unique-code>`.
- **Opt-in Lifetime**: Active session between your test phone and the sandbox lasts for 72 hours (or until session renewal).

---

## 2. Step-by-Step Setup

### Step 1: Create or Access Your Twilio Account
1. Log in to [Twilio Console](https://console.twilio.com/).
2. Locate your **Account SID** and **Auth Token** on the dashboard.
3. Add these to `backend/.env`:
   ```env
   TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   TWILIO_AUTH_TOKEN=your_twilio_auth_token
   TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
   TWILIO_USE_SANDBOX=true
   ```

---

### Step 2: Access the WhatsApp Sandbox
1. In the Twilio Console, navigate to:
   **Messaging** &rarr; **Try it out** &rarr; **Send a WhatsApp message**.
2. You will see:
   - The WhatsApp Sandbox phone number (e.g., `+1 415 523 8886`).
   - Your account's join command (e.g., `join brave-otter`).

---

### Step 3: Join the Sandbox from a Test Phone
1. Open WhatsApp on your personal test smartphone.
2. Send a WhatsApp message to the Sandbox number (`+1 415 523 8886`) with your join command:
   ```text
   join <your-sandbox-keyword>
   ```
3. Twilio will reply:
   > *"You are all set! The sandbox is now configured for your phone number."*

---

### Step 4: Expose Localhost via HTTPS Tunnel
Twilio requires a public HTTPS URL to deliver incoming message webhooks and status callbacks.

Start a tunnel to your local FastAPI backend (port `8000`):

```bash
# Using ngrok:
ngrok http 8000

# Or using Cloudflare Tunnel:
cloudflared tunnel --url http://localhost:8000
```

Copy the generated public URL, e.g.:
`https://abc123-your-subdomain.ngrok-free.app`

---

### Step 5: Configure Twilio Sandbox Webhook URLs
1. In the Twilio Console, go to **Messaging** &rarr; **Settings** &rarr; **WhatsApp sandbox settings**.
2. Set the following URLs:
   - **When a message comes in**:
     `https://abc123-your-subdomain.ngrok-free.app/webhooks/twilio/whatsapp`
     - Method: **HTTP POST**
   - **Status callback URL**:
     `https://abc123-your-subdomain.ngrok-free.app/webhooks/twilio/status`
     - Method: **HTTP POST**
3. Click **Save**.

---

### Step 6: Start LeadFlow AI Backend and Worker
In terminal 1:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

In terminal 2:
```bash
python scripts/run_worker.py
```

*(Or start everything using Docker Compose: `docker compose up -d`)*

---

### Step 7: Test Inbound Messaging and AI Reply
1. From your smartphone in WhatsApp, send a message to the sandbox:
   ```text
   Hi! I am interested in website development and SEO for my store.
   ```
2. **What happens in LeadFlow AI**:
   - Twilio POSTs form-encoded payload to `/webhooks/twilio/whatsapp`.
   - FastAPI validates `X-Twilio-Signature`.
   - Lead and conversation records are created in PostgreSQL.
   - Incoming message is saved, customer service window is set to 24 hours.
   - Background worker claims `PROCESS_MESSAGE` job with `FOR UPDATE SKIP LOCKED`.
   - Gemini AI retrieves business knowledge from PostgreSQL and generates a natural reply.
   - Lead qualification is extracted and lead score updated (+15 service, etc.).
   - Twilio sends reply back to your smartphone.
   - Twilio status callbacks deliver `delivered` / `read` receipts to `/webhooks/twilio/status`.

---

## 3. Sandbox Limitations

| Limitation | Impact & Recommended Mitigation |
| :--- | :--- |
| **72-Hour Session Expiry** | Participants must re-send `join <code>` every 72 hours. |
| **Pre-Approved Templates Only Outside Window** | Sending messages outside the 24h window requires sandbox-registered templates (e.g. `Your appointment is coming up on {{1}} at {{2}}`). |
| **Shared Number** | Multiple Twilio developers share `+14155238886`; always use your sandbox keyword. |
