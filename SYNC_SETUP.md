# Automatic Schedule Sync Setup (GitHub Pages + GitHub Actions)

This project uses a two-part automatic update system so tournament schedules stay fresh **4 times daily** with zero server cost:

1. **GitHub Actions (`.github/workflows/sync-schedules.yml`)** runs `scripts/sync_tournaments.py` every 6 hours (`0 */6 * * *`) and commits any additions, changes, or removals to `tournaments.json`.
2. **Live Schedule Sync** inside `FL_TravelBall_Hub_Code.txt` (and `florida_travelball_hub.html`) quietly loads `tournaments.json` on startup, refreshes automatically every 4 hours while open (or when returning to the tab), caches the latest copy in `localStorage`, and provides a **Last updated** timestamp + **Check Now** button.

---

## 5-Minute GitHub Setup

1. **Create a GitHub repository** (public repo gives free GitHub Pages + unlimited free Actions minutes) and push this entire folder, including:
   - `FL_TravelBall_Hub_Code.txt` / `florida_travelball_hub.html`
   - `logo.png`, `favicon.png`, `apple-touch-icon.png`
   - `tournaments.json`
   - `scripts/sync_tournaments.py` and `scripts/requirements.txt`
   - `.github/workflows/sync-schedules.yml`

2. **Enable GitHub Pages**
   - Go to **Settings → Pages**.
   - Under **Build and deployment**, set **Source** to **Deploy from a branch**, pick `main` and `/ (root)`, and click **Save**.
   - Your hosted schedule JSON will be live at:
     `https://<your-username>.github.io/<your-repo>/tournaments.json`
   - *(Note: Because you kept the HTML file named `FL_TravelBall_Hub_Code` instead of `index.html`, open the page directly by filename on GitHub Pages—e.g. `.../florida_travelball_hub.html`—or copy `FL_TravelBall_Hub_Code.txt` into your preferred web host and set `feedUrl` in Step 4 below.)*

3. **Allow GitHub Actions to commit updates**
   - Go to **Settings → Actions → General → Workflow permissions**.
   - Select **Read and write permissions** and click **Save**.
   - Go to the **Actions** tab → **Sync Florida TravelBall Schedules** → click **Run workflow** to test your first sync immediately.

4. **(Only if hosting the HTML on a different site than GitHub Pages)**
   - In `FL_TravelBall_Hub_Code.txt`, find `SCHEDULE_FEED_CONFIG`:
     ```js
     var SCHEDULE_FEED_CONFIG = {
       feedUrl: "./tournaments.json",
       autoCheckIntervalMs: 4 * 60 * 60 * 1000
     };
     ```
   - Change `feedUrl` to your full GitHub Pages JSON URL:
     ```js
     feedUrl: "https://<your-username>.github.io/<your-repo>/tournaments.json",
     ```

---

## Safety & Manual Overrides

- **Anti-wipe protection:** If any league website temporarily times out, changes markup, or blocks bots, `scripts/sync_tournaments.py` automatically keeps that league's last-known-good tournaments instead of wiping them out.
- **Stable team assignments:** Matching events keep their existing `id`, and removed tournaments stay visible as `Archived` snapshots on any team that assigned them.
- **Optional manual overrides:** If a league site temporarily blocks automated fetching, create a `tournaments_overrides.json` file in the repo root to manually add, edit, or remove events during each sync:
  ```json
  {
    "upsert": {
      "usssa": [
        {
          "id": "usssa-2027-06-05-summer-slam",
          "sortDate": "2027-06-05",
          "name": "Summer Slam NIT",
          "dates": "Jun 5–6, 2027",
          "venue": "BOOMBAH Sports Complex",
          "city": "Sanford, FL",
          "region": "Central",
          "ages": "9U–14U",
          "fee": "$350",
          "sourceUrl": "https://flbaseball.usssa.com/events/"
        }
      ]
    },
    "remove": {
      "usssa": ["usssa-old-canceled-id"]
    }
  }
  ```
