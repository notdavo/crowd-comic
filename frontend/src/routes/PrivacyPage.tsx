import { Link } from 'react-router'

const REPO = 'https://github.com/notdavo/crowd-comic'

/** Plain-language privacy policy. Linked from sign-in and from Google's consent screen branding. */
export function PrivacyPage() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-2xl flex-col gap-5 px-6 py-10 leading-relaxed">
      <p>
        <Link to="/" className="text-sm text-stone-600 underline">
          ← Back to the comic
        </Link>
      </p>
      <h1 className="text-3xl font-black tracking-tight">Privacy</h1>
      <p className="text-stone-600">CrowdComic is a small, non-commercial portfolio project. Last updated 2026-12-16.</p>

      <section className="flex flex-col gap-2">
        <h2 className="text-xl font-bold">What we keep</h2>
        <ul className="list-disc pl-6">
          <li>
            <strong>Your account:</strong> your email address and a display name. If you continue with Google, we
            receive only your name, email address and Google account ID (scopes <code>openid</code>,{' '}
            <code>email</code>, <code>profile</code>). We never see your Google password.
          </li>
          <li>
            <strong>Your ideas:</strong> the ideas you suggest for the next page, and whether they were accepted.
          </li>
          <li>
            <strong>Abuse protection:</strong> a salted hash of your IP address when you submit an idea, never the
            address itself.
          </li>
        </ul>
        <p>Reading the comic needs no account, and we use no ads or tracking cookies.</p>
      </section>

      <section className="flex flex-col gap-2">
        <h2 className="text-xl font-bold">Who processes it</h2>
        <p>
          Accounts and data live in Supabase; the site runs on Vercel and Render. Submitted ideas are sent to OpenAI
          and Anthropic to check them for harmful content and to write and draw the comic. They are not linked to your
          name or email there. We don’t sell or share your data with anyone else.
        </p>
      </section>

      <section className="flex flex-col gap-2">
        <h2 className="text-xl font-bold">Your choices</h2>
        <p>
          You can change your display name anytime. To delete your account and everything linked to it, open an issue
          on{' '}
          <a href={`${REPO}/issues`} className="underline" rel="noreferrer">
            GitHub
          </a>{' '}
          with your display name (not your email) asking for deletion; we’ll follow up there.
        </p>
      </section>
    </main>
  )
}
