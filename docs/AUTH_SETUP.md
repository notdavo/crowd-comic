# Auth setup (owner guide)

One-time dashboard work for sign-in, per decision **D3 (revised 2026-12-16)**:

- **Google sign-in is the main method.** The "Continue with Google" button on `/signin` uses it.
- **Email + password stays as a fallback**, with confirmation emails sent through **Gmail SMTP**.
- **Everything is $0.** No domain yet. If the project takes off: buy a domain, switch SMTP to
  Resend, and brand/verify the Google consent screen. Supabase links identities that share the
  same verified email, so switching later loses no users.

Takes about 30 minutes. No secret goes into git or chat: the Google client secret and the Gmail
app password are pasted **only** into the Supabase dashboard.

| | dev | prod |
|---|---|---|
| Supabase project | `crowd-comic-dev` | `crowd-comic` |
| Project ref | `uejtlvtxfyzalmfofrds` | `hvcxkdnuxxjcuymnusnc` |
| OAuth callback URL | `https://uejtlvtxfyzalmfofrds.supabase.co/auth/v1/callback` | `https://hvcxkdnuxxjcuymnusnc.supabase.co/auth/v1/callback` |
| Site URL | `http://localhost:5173` | `https://crowd-comic.vercel.app` |

Do the parts in order: A → B → C (dev) → C (prod) → D. Then tell Claude it's done.

---

## A. Google Cloud: project, consent screen, OAuth client

One Google Cloud project and **one** OAuth client serve both Supabase projects.

### A1. Create the project
1. Open https://console.cloud.google.com/ and sign in with the Google account that will own the app.
2. Project picker (top bar) → **New project** → name `crowd-comic` → **Create**. Select it.
   No billing account is needed for OAuth.

### A2. OAuth consent screen (Google Auth Platform)
1. Menu → **APIs & Services → OAuth consent screen** (it opens **Google Auth Platform**).
   Click **Get started** if asked.
2. **App information:** App name `CrowdComic`, User support email = your Gmail → Next.
3. **Audience:** **External** → Next.
4. **Contact information:** your Gmail → Next → accept the policy → **Create**.
5. **Data Access** (left menu) → **Add or remove scopes** → tick only:
   - `openid`
   - `.../auth/userinfo.email`
   - `.../auth/userinfo.profile`

   → **Update** → **Save**. These are non-sensitive scopes, so Google requires no review.
6. **Branding** (left menu). Google requires it before publishing:
   - App name `CrowdComic`, user support email and developer contact email = your Gmail
   - **No logo:** a logo makes Google require brand verification
   - Application home page `https://crowd-comic.vercel.app`, privacy policy
     `https://crowd-comic.vercel.app/privacy` (the app's `/privacy` page), terms of service empty
   - Authorized domains: `crowd-comic.vercel.app`, `hvcxkdnuxxjcuymnusnc.supabase.co`,
     `uejtlvtxfyzalmfofrds.supabase.co` (shared-hosting subdomains, so no ownership proof needed)
   - **Save**
7. **Audience** (left menu) → Publishing status **Testing** → **Publish app** → Confirm.
   It should now read **In production**. If you stay in Testing, only listed test users can
   sign in, and their tokens expire after 7 days.

> Until branding is verified, Google's consent screen says "Sign in to continue to
> `<ref>.supabase.co`" and not "CrowdComic". That is expected at $0. Fixing it needs a domain
> (and a Supabase custom domain or verified branding), which is planned for later.

### A3. OAuth client (Web application)
1. **Clients** (left menu) → **Create client** → Application type **Web application**,
   name `crowd-comic web`.
2. **Authorized JavaScript origins:** add
   - `https://crowd-comic.vercel.app`
   - `http://localhost:5173`
3. **Authorized redirect URIs:** add both Supabase callbacks:
   - `https://uejtlvtxfyzalmfofrds.supabase.co/auth/v1/callback`
   - `https://hvcxkdnuxxjcuymnusnc.supabase.co/auth/v1/callback`
4. **Create.** Copy the **Client ID** and **Client secret** somewhere temporary (for example
   a password manager). You'll paste them into Supabase in C1, then you can discard the copy.
   You can always create a new secret on the client page later.

---

## B. Gmail: app password for SMTP

Supabase sends the email + password fallback's confirmation and reset emails through your Gmail.

1. https://myaccount.google.com/security → turn on **2-Step Verification** if it's off
   (app passwords need it).
2. https://myaccount.google.com/apppasswords → app name `crowd-comic supabase` → **Create**.
   Copy the 16-character password (spaces don't matter). Google shows it only once.
3. Limits: Gmail allows about **500 recipients/day**, far more than this project needs. Emails go
   out **from your Gmail address**, so recipients see it. Use a dedicated Gmail account
   (for example `crowdcomic.noreply@gmail.com`) if you'd rather not expose your personal one.
   Then create the app password in **that** account.

---

## C. Supabase: do this in **dev**, then repeat in **prod**

Open https://supabase.com/dashboard → pick the project (check the ref in the URL).

### C1. Google provider
**Authentication → Sign In / Providers → Google**:
- **Enable Sign in with Google:** on
- **Client IDs:** the Client ID from A3
- **Client Secret (for OAuth):** the secret from A3
- Leave "Skip nonce checks" **off** and "Allow users without an email" **off**.
- The **Callback URL** shown there must match the redirect URI you added in A3 for this project.
- **Save.**

### C2. URL configuration (pending from #72)
**Authentication → URL Configuration**:
- **Site URL:** `http://localhost:5173` on dev · `https://crowd-comic.vercel.app` on prod
- **Redirect URLs:** add both on **both** projects:
  - `https://crowd-comic.vercel.app/**`
  - `http://localhost:5173/**`
- **Save.** The Google button sends users back to `/signin?next=…` or to the page they came
  from. Supabase rejects any redirect that isn't on this list and falls back to the Site URL.

### C3. Email provider (pending from #72)
**Authentication → Sign In / Providers → Email**:
- **Enable Email provider:** on
- **Confirm email:** **on**
- **Minimum password length:** **8**
- **Save.**

### C4. Gmail SMTP
**Authentication → Emails → SMTP Settings** → **Enable custom SMTP**:

| Field | Value |
|---|---|
| Sender email | the Gmail address from B |
| Sender name | `CrowdComic` |
| Host | `smtp.gmail.com` |
| Port | `465` |
| Username | the same Gmail address |
| Password | the app password from B |
| Minimum interval between emails | leave the default (60 s) |

**Save.** Then open **Authentication → Rate Limits**. Once custom SMTP is on, "emails sent per
hour" can be raised (Supabase defaults to 30/h). Keep it at **30**. Raise it only if needed,
and never above Gmail's daily limit divided by 24 (about 20/h sustained).

### C5. Repeat C1–C4 for the other project
Same Client ID and secret, same Gmail app password. Only the Site URL differs (see the table).

---

## D. Quick check (5 min, $0)

On **prod** (https://crowd-comic.vercel.app/signin):
1. Create an email + password account with an address you own → the confirmation email arrives
   from your Gmail (check spam) → the link brings you back to the site, signed in.
2. Sign out. Sign in again with the same email + password → works.
3. Delete that test user afterwards: **Authentication → Users → … → Delete user**.

The Google button is live since #100 (V4G): try "Continue with Google" on the same page too.

---

## Later, when there's a domain (not now)

1. Buy the domain, point it at Vercel, and update Site URL / redirect URLs / authorized origins.
2. Resend: verify the domain and swap the SMTP settings in C4 (`smtp.resend.com`, port 465,
   user `resend`, password = API key). Raise the email rate limit.
3. Google Auth Platform → Branding: logo, home page, privacy policy, authorized domain → submit
   for brand verification. Optionally a Supabase custom domain so the consent screen shows it.
4. Existing users keep working: Google and email identities with the same verified email are
   linked to one Supabase user.
