# Free domain options

The app lives at <https://skillproof-2j9l.onrender.com>. Options for a nicer address, all
free for a student. Offers were checked in December 2026; they change, so confirm on the
linked page before you claim one.

## 1. GitHub Student Developer Pack (best: a real domain, free for a year)

Apply at <https://education.github.com/pack> with your **@vit.edu** email (and a photo of your
student ID if asked). Approval usually takes from a few minutes to a few days. Then pick **one**:

| Offer | What you get | Notes |
|---|---|---|
| Namecheap, via <https://nc.me/landing/github> | A free **.me** domain for 1 year, plus one SSL certificate | e.g. `skillproof.me` or `janhavi.me` |
| .TECH Domains | A free **.tech** domain for 1 year | e.g. `skillproof.tech` |
| Name.com | A free domain from 25+ extensions (`.live`, `.studio`, `.software`, `.app`, `.dev`, …) for 1 year | `.dev` and `.app` need HTTPS, which Render gives you |

All of these renew at the normal price after the first year, so set a reminder, or let it
lapse and move to option 2.

**Recommendation:** `skillproof.me` or `skillproof.tech` for the product, or `yourname.me` as a
portfolio that links to it.

## 2. Free subdomains (free forever)

| Service | Address | How |
|---|---|---|
| is-a.dev | `skillproof.is-a.dev` | Open a pull request to <https://github.com/is-a-dev/register> with a small JSON file pointing a CNAME at your Render host |
| Render's own | `*.onrender.com` | What you have now |

## 3. Pointing a domain at Render (free)

Custom domains are free on Render, including on the free plan, and Render issues the HTTPS
certificate automatically.

1. Render dashboard → the `skillproof` service → **Settings → Custom Domains → Add** →
   enter `skillproof.me` (and `www.skillproof.me`).
2. At your registrar's DNS settings:
   - `www` → **CNAME** → `skillproof-2j9l.onrender.com`
   - the bare domain (`@`) → the **A** record (or ALIAS/ANAME) value that Render shows you
3. Wait for Render to show *Verified* and *Certificate issued* (minutes to an hour).
4. Optional: add the new URL to the README and to the GitHub repository's "Website" field.

The app needs no change: it serves the web app and the API from the same origin.
