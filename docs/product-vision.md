# How Waffled should feel

Pavan's product direction, written on 25 November 2026 from a short interview. It sits under company canon v3.3, which says what Waffled is, who buys it and what it will never do. This doc says what using it should feel like. Every change to the product gets checked against both. If a change needs to break this doc, update the doc first, with Pavan's OK.

## Where Waffled lives

A marketer should never think of Waffled as a separate place to visit. It lives inside MoEngage, through the browser extension, at the exact moment they need it: when they finish setting up a campaign and are about to send it. That is why the extension is the product and the website is the back office.

## The moment that matters

The marketer finishes configuring a campaign in MoEngage. Waffled checks it on its own. No button, no side trip.

Checking is automatic only after the marketer says so. The first time, the extension asks once whether to check their campaigns automatically from now on. Nothing leaves the browser until they say yes.

The answer shows up on the small Waffled badge that already sits on the MoEngage page, as one line. Either "Good to go", or "2 things to fix before sending". Everything else folds away underneath. A marketer who sees green should be able to send without reading another word.

## When something is wrong

Each problem answers four questions, in this order. What is wrong, in plain words. Where to fix it, pointing at the exact field in MoEngage. Why it matters, in users affected or rupees wasted. And the proof: what was checked and when, clean enough to screenshot for a boss.

A good problem reads like this:

> The link in button 2 goes to a page that no longer exists. Fix it in Content, button 2. 40,000 people would land on an error page. Checked just now against the live page.

## Sending anyway

Waffled warns and never blocks. If a marketer sends a campaign with an open problem, Waffled asks for a one-line reason, such as "legal approved this copy". That reason is kept as their receipt. It protects them as much as it informs their boss.

## The dashboard

One quiet page that works for the marketer and for their head of CRM. It shows overall health and four numbers: rupees saved, users protected, problems caught, and campaigns checked. A good month reads like "All clear. ₹3.2 lakh saved this month." It is somewhere people check in, not somewhere they work.

## How it looks and talks

Friendly and light. The visual reference is Notion: soft, calm, lots of space, nothing shouting. Problems stand out because the rest of the screen is quiet.

The voice is plain and warm. "One thing to fix" rather than "1 issue detected". Specific numbers rather than adjectives. No exclamation marks, no jokes at the marketer's expense, no alarm language. Canon §14 holds the banned words, and they apply to every line of product copy.

## What we build first

Pre-flight first, on MoEngage first. That is where the design partners are, and a check that marketers trust beats three that they don't.

The core should not care which platform a campaign came from. A MoEngage campaign gets translated into Waffled's own shape before any check runs, so adding CleverTap or Braze later means writing a new translator, not new checks. Monitoring live flows and the per-user timeline come after pre-flight has earned trust.

## How we will know it works

Four signs, three months from now. Marketers at design partners see the badge on most campaigns without thinking about it. At least one customer tells the story of a broken campaign Waffled stopped. A design partner pays. And green means green: when Waffled says "Good to go", it is right.

## Where today's product differs

The live product is close, with these gaps to close:

- Checks start only when the marketer opens the side panel and clicks "run the checks". The target is automatic checking after the one-time opt-in.
- After an edit, the marketer has to save and reload the MoEngage page before Waffled sees the change. That is there for a reason: the extension never reads unsaved, half-typed screens. Any fix has to keep that promise.
- The verdict lives in the side panel. The target is the one-line answer on the badge, with the panel only for details.

"Sending anyway" assumes the extension can tell when a campaign is actually sent. That still needs checking.
