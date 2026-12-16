# Free domain for SkillProof

Today the app lives at <https://skillproof-2j9l.onrender.com>. Below are free ways to give it a
better address with a student email (@vit.edu). Offers were checked in December 2026 and can
change, so confirm on each linked page before you claim one.

## Quick answer

| Option | Example address | Cost | Lasts |
|---|---|---|---|
| **A. GitHub Student Pack: Namecheap .me** (recommended) | `skillproof.me` | Free | 1 year, then normal price |
| B. GitHub Student Pack: .TECH | `skillproof.tech` | Free | 1 year, then normal price |
| C. GitHub Student Pack: Name.com | `skillproof.dev`, `.app`, `.live`, `.software` | Free | 1 year, then normal price |
| D. is-a.dev subdomain | `skillproof.is-a.dev` | Free | As long as the project runs |
| E. Keep Render's address | `skillproof-2j9l.onrender.com` | Free | Forever |

Pick **one** of A, B or C (each pack offer is one domain). D can be added on top of it.

## Step 1: get the GitHub Student Developer Pack

1. Go to <https://education.github.com/pack> and click **Sign up for Student Developer Pack**.
2. Sign in to GitHub. Under **Settings → Emails**, add and verify your **@vit.edu** address.
3. Choose **VIT** as your school, select the @vit.edu email, and upload proof of enrolment
   if asked (a photo of your student ID card with a current date works).
4. Wait for approval: it can take a few minutes to a few days. GitHub emails you when it's done.

## Step 2: claim the domain

**A. Namecheap .me (recommended)**
1. Open <https://nc.me/landing/github> and sign in with GitHub.
2. Search for a name, for example `skillproof.me`, and pick it.
3. Check out (total $0). You also get one free SSL certificate, but you don't need it: Render
   gives you HTTPS for free.

**B. .TECH:** open the .TECH offer from the pack page, sign in with GitHub, and claim a name.

**C. Name.com:** open the Name.com offer from the pack page and claim one domain from the
listed extensions. `.dev` and `.app` only work over HTTPS; Render handles that.

**D. is-a.dev (free for as long as the project runs):**
1. Fork <https://github.com/is-a-dev/register>.
2. Add `domains/skillproof.json`:
   ```json
   {
     "owner": { "username": "janhaviib" },
     "records": { "CNAME": "skillproof-2j9l.onrender.com" }
   }
   ```
3. Open a pull request and wait for a maintainer to merge it. Follow the repository's
   current README if the format has changed.

## Step 3: point the domain at Render (free)

1. In the Render dashboard open the **skillproof** service → **Settings** →
   **Custom Domains** → **Add Custom Domain**. Add `skillproof.me`, then `www.skillproof.me`.
2. Render shows the DNS records it needs. At Namecheap open **Domain List → Manage →
   Advanced DNS**, delete the default parking records, and add:

   | Type | Host | Value |
   |---|---|---|
   | CNAME | `www` | `skillproof-2j9l.onrender.com` |
   | A (or ALIAS) | `@` | the IP address or target Render shows you |

3. Back in Render, wait until the domain shows **Verified** and **Certificate issued**
   (usually minutes, sometimes up to an hour).
4. Open `https://skillproof.me` and check that the app loads.

The app needs no code change: the web app and the API are served from the same address.

## Step 4: tidy up

- Put the new address in the README's "Live app" line and in the GitHub repository's
  **About → Website** field.
- Add a calendar reminder 11 months from now. Either renew the domain at the normal price,
  or let it lapse and keep `skillproof.is-a.dev` (option D) as the address that never expires.
