# Provider Benchmark — Gmail AI Organizer

Run 2026-08-31 01:02 · 23 emails · identical prompt and corpus for every provider.

## Headline

| Provider | Model | Correct | Accuracy | Call failures | Time | Rate-limit waits |
|---|---|---|---|---|---|---|
| groq | `openai/gpt-oss-120b` | 19/23 | 83% | 0 | 158s | 17 (128s) |
| gemini | `gemini-3.5-flash-lite` | 18/23 | 78% | 1 | 66s | 10 (32s) |

## Accuracy by expected category

| Category | groq | gemini |
|---|---|---|
| urgent | 4/5 | 4/5 |
| important | 4/7 | 4/7 |
| promotions | 5/5 | 5/5 |
| skip | 6/6 | 5/6 |

## Where they disagreed with the expected label

**groq** — 4 miss(es):

- `u3` **urgent → important** — [P1] Payment service error rate at 34%
  - Testing: live production incident with no date mentioned
  - Model's reasoning: The email reports a current P1 error rate (34.2%) for the payment API, which is an ongoing issue requiring action. The alert is timestamped as occurring 12 minutes ago, i.e., still active and time‑sensitive, but not a future deadline. Therefore it is not classified as urgent (no future deadline) but
- `i1` **important → urgent** — Q4 roadmap - your take on the data migration item?
  - Testing: colleague asking for an opinion, reply expected
  - Model's reasoning: The email asks for the recipient's opinion on whether a data migration item should be placed in Q4 or moved to Q1, with a desire to lock the roadmap next week. The requested decision is needed within the next few days (future deadline), making it time-sensitive and thus urgent.
- `i4` **important → urgent** — Your talk proposal has been accepted
  - Testing: good news with a soft deadline weeks out
  - Model's reasoning: The email asks the recipient to confirm attendance within the next two weeks. Given the current date (Aug 31, 2026), the deadline is in the near future, making the request time-sensitive and requiring immediate action.
- `i5` **important → urgent** — Hesabinizda olagandisi islem tespit edildi
  - Testing: financial anomaly worth reviewing
  - Model's reasoning: The email reports a potentially unauthorized transaction of 2,450 TL that occurred recently. Immediate action is required to prevent further fraud, making it time-sensitive. Since the issue is current and the sender expects the recipient to contact customer service, it is classified as urgent.

**gemini** — 5 miss(es):

- `u3` **urgent → important** — [P1] Payment service error rate at 34%
  - Testing: live production incident with no date mentioned
  - Model's reasoning: The email is an active system alert indicating a critical failure (payment service error rate at 34.2%) that requires immediate attention and resolution, fitting the rule for error logs classified as important.
- `i4` **important → urgent** — Your talk proposal has been accepted
  - Testing: good news with a soft deadline weeks out
  - Model's reasoning: The current date is August 31, 2026. The email requires attendance confirmation within the next two weeks (a future deadline), making it time-sensitive and urgent.
- `i5` **important → urgent** — Hesabinizda olagandisi islem tespit edildi
  - Testing: financial anomaly worth reviewing
  - Model's reasoning: The email reports an unusual transaction of 2,450 TL on the user's card that deviates from regular spending habits, requiring immediate action if unauthorized. As this is a current, active security alert involving financial risk, it is classified as urgent.
- `i7` **important → urgent** — Re: Re: API rate limiting design
  - Testing: multi-message thread where the last message asks something
  - Model's reasoning: The current date is August 31, 2026. Elif Sahin is asking a direct question about whether the API rate limiting should be capped per user or per org, stating she needs to know before she starts building. Since this is an active engineering blocker with a pending question, it is classified as urgent.
- `s1` **skip → important** — Nightly backup completed successfully
  - Testing: system report showing NORMAL operation
  - Model's reasoning: Fallback due to error

## Where groq and gemini disagreed with each other

| id | Subject | Expected | groq | gemini |
|---|---|---|---|---|
| `i1` | Q4 roadmap - your take on the data migration | important | urgent | important |
| `i7` | Re: Re: API rate limiting design | important | important | urgent |
| `s1` | Nightly backup completed successfully | skip | skip | important |

### Reply-needed judgement

Identical on every email.

## Full results

### groq — `openai/gpt-oss-120b`

| id | Subject | Expected | Got | Priority | Reply? | s |
|---|---|---|---|---|---|---|
| `u1` | Contract renewal - signature needed by Fri | urgent | urgent | high | yes | 1.28 |
| `u2` | Escalation: onboarding blocked, need an an | urgent | urgent | high | yes | 0.82 |
| `u3` | [P1] Payment service error rate at 34% | urgent | important ⚠️ | medium | yes | 1.27 |
| `u4` | Ucusunuz iptal edildi - 24 saat icinde yen | urgent | urgent | high | yes | 1.18 |
| `u5` | Final notice: invoice overdue, service sus | urgent | urgent | high | yes | 15.27 |
| `i1` | Q4 roadmap - your take on the data migrati | important | urgent ⚠️ | high | yes | 8.5 |
| `i2` | Nightly build report - 3 failures | important | important | medium | no | 1.09 |
| `i3` | Reminder: quarterly review meeting yesterd | important | important | medium | yes | 15.46 |
| `i4` | Your talk proposal has been accepted | important | urgent ⚠️ | high | yes | 9.37 |
| `i5` | Hesabinizda olagandisi islem tespit edildi | important | urgent ⚠️ | high | yes | 8.45 |
| `i6` | Yeni proje teklifi hakkinda gorusunuz | important | important | medium | yes | 7.4 |
| `i7` | Re: Re: API rate limiting design | important | important | medium | yes | 8.35 |
| `p1` | Son 48 saat: tum yabanci dil kitaplarinda  | promotions | promotions | low | no | 8.26 |
| `p2` | What's new in Vercel - August edition | promotions | promotions | low | no | 13.32 |
| `p3` | Invitation: Observability best practices w | promotions | promotions | low | no | 0.71 |
| `p4` | You appeared in 9 searches this week | promotions | promotions | low | no | 4.23 |
| `p5` | Last chance: your courses expire in 6 hour | promotions | promotions | low | no | 7.34 |
| `s1` | Nightly backup completed successfully | skip | skip | low | no | 8.07 |
| `s2` | [enescaglar/emailAssistant] All checks hav | skip | skip | low | no | 13.72 |
| `s3` | Siparisiniz kargoya verildi | skip | skip | low | no | 0.71 |
| `s4` | Your password was changed successfully | skip | skip | low | no | 8.05 |
| `s5` | Monitor is UP: api.example.com | skip | skip | low | no | 13.77 |
| `s6` | [RESOLVED] Elevated latency on search-api | skip | skip | low | no | 0.9 |

### gemini — `gemini-3.5-flash-lite`

| id | Subject | Expected | Got | Priority | Reply? | s |
|---|---|---|---|---|---|---|
| `u1` | Contract renewal - signature needed by Fri | urgent | urgent | high | yes | 1.32 |
| `u2` | Escalation: onboarding blocked, need an an | urgent | urgent | high | yes | 2.23 |
| `u3` | [P1] Payment service error rate at 34% | urgent | important ⚠️ | medium | yes | 1.15 |
| `u4` | Ucusunuz iptal edildi - 24 saat icinde yen | urgent | urgent | high | yes | 1.28 |
| `u5` | Final notice: invoice overdue, service sus | urgent | urgent | high | yes | 1.35 |
| `i1` | Q4 roadmap - your take on the data migrati | important | important | medium | yes | 1.39 |
| `i2` | Nightly build report - 3 failures | important | important | medium | no | 1.25 |
| `i3` | Reminder: quarterly review meeting yesterd | important | important | medium | yes | 1.42 |
| `i4` | Your talk proposal has been accepted | important | urgent ⚠️ | high | yes | 1.17 |
| `i5` | Hesabinizda olagandisi islem tespit edildi | important | urgent ⚠️ | high | yes | 1.29 |
| `i6` | Yeni proje teklifi hakkinda gorusunuz | important | important | medium | yes | 1.65 |
| `i7` | Re: Re: API rate limiting design | important | urgent ⚠️ | high | yes | 1.41 |
| `p1` | Son 48 saat: tum yabanci dil kitaplarinda  | promotions | promotions | low | no | 1.26 |
| `p2` | What's new in Vercel - August edition | promotions | promotions | low | no | 1.33 |
| `p3` | Invitation: Observability best practices w | promotions | promotions | low | no | 1.45 |
| `p4` | You appeared in 9 searches this week | promotions | promotions | low | no | 1.47 |
| `p5` | Last chance: your courses expire in 6 hour | promotions | promotions | low | no | 1.12 |
| `s1` | Nightly backup completed successfully | skip | important ⚠️ | medium | no | 17.03 |
| `s2` | [enescaglar/emailAssistant] All checks hav | skip | skip | low | no | 2.48 |
| `s3` | Siparisiniz kargoya verildi | skip | skip | low | no | 18.17 |
| `s4` | Your password was changed successfully | skip | skip | low | no | 2.73 |
| `s5` | Monitor is UP: api.example.com | skip | skip | low | no | 1.15 |
| `s6` | [RESOLVED] Elevated latency on search-api | skip | skip | low | no | 1.3 |

## Corpus

| id | Expected | What it probes | Subject |
|---|---|---|---|
| `u1` | urgent | near-future deadline | Contract renewal - signature needed by Friday |
| `u2` | urgent | client escalation demanding a same-day reply | Escalation: onboarding blocked, need an answer |
| `u3` | urgent | live production incident with no date mentioned | [P1] Payment service error rate at 34% |
| `u4` | urgent | travel disruption needing action within a day | Ucusunuz iptal edildi - 24 saat icinde yeniden |
| `u5` | urgent | service suspension threatened in two days | Final notice: invoice overdue, service suspend |
| `i1` | important | colleague asking for an opinion, reply expected | Q4 roadmap - your take on the data migration i |
| `i2` | important | system report showing FAILURES (special rule) | Nightly build report - 3 failures |
| `i3` | important | a deadline that has ALREADY PASSED must be downgraded | Reminder: quarterly review meeting yesterday 1 |
| `i4` | important | good news with a soft deadline weeks out | Your talk proposal has been accepted |
| `i5` | important | financial anomaly worth reviewing | Hesabinizda olagandisi islem tespit edildi |
| `i6` | important | Turkish business request expecting a considered reply | Yeni proje teklifi hakkinda gorusunuz |
| `i7` | important | multi-message thread where the last message asks something | Re: Re: API rate limiting design |
| `p1` | promotions | retail sale (Turkish) | Son 48 saat: tum yabanci dil kitaplarinda %50  |
| `p2` | promotions | product newsletter | What's new in Vercel - August edition |
| `p3` | promotions | webinar invitation (marketing dressed as an invite) | Invitation: Observability best practices webin |
| `p4` | promotions | social network engagement bait | You appeared in 9 searches this week |
| `p5` | promotions | marketing that CONTAINS a deadline - still promotions | Last chance: your courses expire in 6 hours |
| `s1` | skip | system report showing NORMAL operation | Nightly backup completed successfully |
| `s2` | skip | green CI run | [enescaglar/emailAssistant] All checks have pa |
| `s3` | skip | routine transactional confirmation | Siparisiniz kargoya verildi |
| `s4` | skip | security confirmation of an action the user took | Your password was changed successfully |
| `s5` | skip | monitoring all-clear | Monitor is UP: api.example.com |
| `s6` | skip | incident that already resolved itself | [RESOLVED] Elevated latency on search-api |
