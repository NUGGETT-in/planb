# 11. The check catalog

What a senior lifecycle lead would check before any campaign goes out, channel by
channel, and which of those Waffled actually runs. Written 26 November 2026
(pavan: "act as a master CRM manager ... add all of those as part of the QA
check, for each and every channel"). India rules first: TRAI and DLT for SMS,
Meta's WhatsApp policy, and inbox provider sender rules for email. Global rules
(CAN-SPAM, GDPR) come when a customer outside India does.

Every item is in one of three groups, because the limit on what Waffled can
check is not knowledge of good practice. It is what MoEngage loads into the page
for a draft. A check that can never see its input would only ever say "couldn't
check", which is noise.

- **Built**: in `rulepacks/pack_v1.yaml` and running today.
- **Needs one more field**: the rule is clear, but the field it needs has not
  been seen in a real MoEngage capture yet. Each line says what is missing.
- **Not checkable read-only**: needs data no draft contains (delivery logs, a
  second system, the user's phone). Listed so nothing is forgotten.

How strict each one is follows one rule (pavan, 26 nov 2026): legal and hard
failures block the send, taste and judgement warn. A company can change any
built-in check's numbers, choose block or warn, or turn it off, on the checks
page. Turning one off is how a built-in check is deleted, so it can always come
back.

## Every channel

| Check | What it catches | Strictness | Group |
|---|---|---|---|
| `campaign_named` | an unnamed campaign nobody can find later | block | built |
| `leftover_draft_text` | "lorem ipsum", "TBD", "[insert name]", "xxx" left in the copy | block | built |
| `repeated_word` | "the the", "your your": the typo nobody reads twice | warn | built |
| `unresolved_tokens` and the other placeholder checks | personal details that cannot fill in, have no fallback, or use an unknown name | block / warn | built |
| `links_resolve`, `link_tokens_unresolved`, `deeplink_lands_on_content` | dead links, broken placeholders in links, links that land on the homepage | block / warn | built |
| `links_https` | a link on plain `http://`, which browsers and in-app web views warn about or block | warn | built |
| `link_shortener` | public shorteners (bit.ly, tinyurl). In SMS TRAI blocks links that are not whitelisted on DLT, and in email they read as spam | warn | built |
| `utm_tracking_on` | push and WhatsApp links going out with MoEngage's tracking tags turned off, so the campaign cannot be measured | warn | built |
| `scheduled_timezone` | a one-time push scheduled in a time zone other than India's (+05:30). A real draft was set to Hong Kong time, which sends 2.5 hours early here | warn | built for push; needs one more field for email, SMS and WhatsApp, whose drafts did not carry the schedule |
| `quiet_hours` | a one-time push scheduled between 9 pm and 8 am (both hours editable) | warn | built for push; needs one more field for the other channels, same reason |
| `dnd_not_bypassed`, `fc_not_ignored` | skipping do-not-disturb hours or the daily message limit | warn | built |
| `brief_*` (six checks) | the campaign differs from the planning sheet | block / warn | built |
| control group held out | no one is held back, so lift cannot be measured | warn | needs one more field: MoEngage's control group flag (`c_c_g_v2`) is in the draft but what it means is not confirmed |
| audience size is sane | a segment of 12 people, or the whole user base by mistake | warn | needs one more field: real drafts do not carry the audience count |
| test campaign going to everyone | a campaign named "test" sent to all users | block | needs one more field: the "all users" setting has not been read reliably yet |
| frequency across campaigns | the same person getting five messages today from different campaigns | | not checkable read-only: needs every campaign's sends, not one draft |
| journey overlap | a user in two journeys that message about the same thing | | not checkable read-only from one draft |

## Push

| Check | What it catches | Strictness | Group |
|---|---|---|---|
| `body_present` | an empty message | block | built |
| `push_title_length` | a title cut off on phones (65 characters) | block | built |
| `push_body_length` | a message longer than an iPhone lock screen shows (178 characters) | warn | built |
| `push_title_repeats_body` | title and message say the same thing, wasting one of the two lines | warn | built |
| `push_tap_destination_valid` | a tap-through link with no `https://` or app scheme, like `google.com`, which does not open | block | built |
| `push_conversion_goal_set` | no conversion goal, so nobody can say if the push worked | warn | built |
| `push_expiry_reasonable` | an expiry over 72 hours, so a "today only" offer arrives days later | warn | built |
| `shouting_subject` | a title in capitals (also runs on email subjects) | warn | built |
| `emoji_overload` | more than three emojis in the title | warn | built |
| rich image is the right size | an image Android crops or iOS will not show | warn | needs one more field: no captured draft had an image yet |
| buttons have labels and links | an action button with no destination | block | needs one more field: no captured draft had buttons yet |
| deeplink opens the right app screen | the screen exists in the current app build | | not checkable read-only: needs the app on a device |

## Email

| Check | What it catches | Strictness | Group |
|---|---|---|---|
| `subject_present`, `email_subject_length`, `email_preview_text_present` | missing or cut-off subject, empty preview text | block / warn | built |
| `email_from_free_domain` | sending from a gmail, yahoo or outlook address. Gmail and Yahoo reject or spam bulk mail that claims their domain but comes from an email platform | block | built |
| `email_from_noreply` | a "noreply" address: replies bounce and inboxes trust it less | warn | built |
| `email_sender_name_set` | no sender name, so the inbox shows a bare address. Only judged once MoEngage has loaded the from address | warn | built |
| `email_preview_repeats_subject` | preview text that repeats the subject instead of adding to it | warn | built |
| `email_subscription_category_set` | a promotional email with no subscription category, so people cannot opt out of just this kind of mail | warn | built |
| `spammy_subject` | "100% free", "act now", "winner", "risk free" and similar words spam filters score | warn | built |
| `shouting_subject` | a subject in capitals (the same check as push titles) | warn | built |
| unsubscribe link present | Gmail and Yahoo require one-click unsubscribe for bulk senders | block | needs one more field: the email body has not been captured as readable HTML yet |
| email not clipped by Gmail | HTML over 102 KB gets cut off with "view entire message" | warn | needs one more field: the email body |
| images have alt text | images blocked by default leave a blank email | warn | needs one more field: the email body |
| physical address in the footer | expected by inbox providers and required abroad | warn | needs one more field: the email body |
| sending domain is authenticated (SPF, DKIM, DMARC) | mail that fails authentication goes to spam | | not checkable read-only from the draft: it is a DNS lookup on the sending domain, a candidate for a later network check |
| sender reputation, bounce and complaint rates | | | not checkable read-only: needs delivery data |

## SMS

| Check | What it catches | Strictness | Group |
|---|---|---|---|
| `body_present`, `sms_length`, `sms_unicode_cost` | empty message, more than one billed part, emojis that double the cost | block / warn | built |
| `sms_promo_on_trans_route` | promotional wording on the transactional route, which TRAI treats as route abuse | warn | built |
| `sms_sender_set` | no sender picked, so the message cannot go | block | built |
| `link_shortener` | public shorteners, which TRAI blocks unless whitelisted on DLT | warn | built |
| promotional SMS outside 10 am to 9 pm | TRAI only delivers promotional SMS in that window | block | needs one more field: no real SMS capture has shown its schedule yet |
| DLT template ID and header present | without a registered template the operator drops the message | block | needs one more field: no real SMS capture yet |
| text matches the registered DLT template | any change from the registered text is rejected | block | not checkable read-only: the registered text lives on the DLT portal |

## WhatsApp

| Check | What it catches | Strictness | Group |
|---|---|---|---|
| `wa_template_chosen`, `wa_template_active`, `whatsapp_length` | no template, a paused or rejected template, over the length limit | block / warn | built |
| `opt_in_not_bypassed` | sending to people who did not opt in, against Meta policy and DPDP consent | block | built |
| `wa_sender_set` | no sending number picked, so the message cannot go | block | built |
| marketing message at night | a WhatsApp marketing message scheduled late at night | warn | needs one more field: WhatsApp drafts did not carry the schedule |
| marketing template sent as utility | Meta re-categorises it and the price changes | warn | needs one more field: the template category is read, the campaign's intent is not |
| media header has a file | an image or video header with nothing attached | block | needs one more field: no captured template had a media header yet |
| per-user message limits | Meta caps marketing messages per person per day | | not checkable read-only: Meta's own limits |

## In-app

In-app content is a tree of widgets that Waffled does not read yet, so in-app
campaigns get the every-channel checks (name, links, placeholders, schedule)
and nothing that claims to have read the message.

| Check | What it catches | Strictness | Group |
|---|---|---|---|
| has a close button | a popup people cannot dismiss | block | needs one more field: the widget tree |
| message and button text present | an empty popup | block | needs one more field: the widget tree |
| trigger screen is set | a popup that never shows, or shows everywhere | warn | needs one more field: the trigger is read, the screen it fires on is not yet |
