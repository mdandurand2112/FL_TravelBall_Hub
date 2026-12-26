# Accounts, Invite-Only Access & Cloud Profile Sync

Florida TravelBall Hub now uses **Supabase Auth + Postgres (Row-Level Security)** for invite-only access and automatic cross-browser profile syncing.

- **Supabase Project:** `FL-TravelBall-Hub` (`xawmavdmxpxzbweondqf`, `us-east-1`)
- **Pre-Seeded Admin Account:** `dandurand.mike@gmail.com`
- **Current Access Mode:** `Invite-Only Beta` (`public.app_settings.invite_only = true`)

---

## First-Time Sign-In (Admin)

1. Open your live app:
   `https://mdandurand2112.github.io/FL_TravelBall_Hub/florida_travelball_hub.html`
2. Click the **Activate Invite** tab.
3. Enter your display name, your admin email (`dandurand.mike@gmail.com`), and choose a password (8+ characters), then click **Activate Account**.
4. Confirm your email from the Supabase verification message, then sign in!
   - *(Tip: In **Supabase Dashboard → Authentication → URL Configuration**, set **Site URL** to `https://mdandurand2112.github.io/FL_TravelBall_Hub/florida_travelball_hub.html` so confirmation and password-reset links land directly back on your live app.)*

---

## Inviting Testers & Opening to the Public

1. Once signed in as `dandurand.mike@gmail.com`, click **Profile [Admin]** in the top header bar.
2. Under **Admin: Access & Invites**:
   - Enter a tester's email, pick `Member` or `Admin`, add an optional note, and click **+ Invite**.
   - Share your live app URL with them—they click **Activate Invite**, enter their invited email + password, and get their own cloud-synced profile!
   - Click **Revoke** next to any invited email to remove their access.
3. **Ready to open to the public?**
   - In **Profile [Admin]**, click **Mode: Invite-Only** to switch to **Open Public Registration**—no code changes or redeploy required!

---

## How to Revert Back to `v1.0-base` (No Accounts / Local-Only Base)

Your exact pre-account working version is preserved in **three places**:
1. **GitHub Branch:** `base-v1`
2. **GitHub Tag:** `v1.0-base`
3. **Local Folder:** `backups/v1.0-base/` (`FL_TravelBall_Hub_Code.txt`, `florida_travelball_hub.html`, `tournaments.json`)

To restore locally, simply copy the files from `backups/v1.0-base/` back into the root folder. On GitHub, you can restore `main` from the `base-v1` branch or `v1.0-base` tag anytime.
