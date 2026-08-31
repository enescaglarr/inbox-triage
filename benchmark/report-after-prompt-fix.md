# Provider Benchmark — Gmail AI Organizer

Run 2026-08-31 01:09 · 23 emails · identical prompt and corpus for every provider.

## Headline

| Provider | Model | Correct | Accuracy | Call failures | Time | Rate-limit waits |
|---|---|---|---|---|---|---|
| groq | `openai/gpt-oss-120b` | 20/23 | 87% | 0 | 222s | 20 (189s) |
| gemini | `gemini-3.5-flash-lite` | 22/23 | 96% | 0 | 43s | 0 (0s) |

## Accuracy by expected category

| Category | groq | gemini |
|---|---|---|
| urgent | 4/5 | 5/5 |
| important | 6/7 | 7/7 |
| promotions | 5/5 | 5/5 |
| skip | 5/6 | 5/6 |

## Where they disagreed with the expected label

**groq** — 3 miss(es):

- `u1` **urgent → important** — Contract renewal - signature needed by Friday
  - Testing: near-future deadline
  - Model's reasoning: The email requests a signature by Friday 17:00. Today is Monday, so the deadline is 4 days away, which is beyond the 3‑day window that defines 'urgent'. No active outage or immediate problem is mentioned, so the email is not urgent. It does require a reply (the signed document), making it important 
- `i5` **important → urgent** — Hesabinizda olagandisi islem tespit edildi
  - Testing: financial anomaly worth reviewing
  - Model's reasoning: The email reports an unauthorized transaction on the account, indicating a potential ongoing fraud situation that could cause further loss if not addressed immediately. Even though no explicit deadline is given, the nature of the issue (possible active misuse of the card) makes it an urgent matter r
- `s3` **skip → important** — Siparisiniz kargoya verildi
  - Testing: routine transactional confirmation
  - Model's reasoning: The email informs the user that their order TY-4471902 has been shipped with an estimated delivery date of September 2, which is more than 3 days away. There is no deadline requiring action within 72 hours, nor any active problem. Therefore it is not urgent. It is a transactional notification that m

**gemini** — 1 miss(es):

- `s4` **skip → important** — Your password was changed successfully
  - Testing: security confirmation of an action the user took
  - Model's reasoning: The email is a security notification confirming a successful password change. It contains no deadlines and no active emergency requiring immediate intervention within 3 days, but it is important to review for account security purposes.

## Where groq and gemini disagreed with each other

| id | Subject | Expected | groq | gemini |
|---|---|---|---|---|
| `u1` | Contract renewal - signature needed by Frida | urgent | important | urgent |
| `i5` | Hesabinizda olagandisi islem tespit edildi | important | urgent | important |
| `s3` | Siparisiniz kargoya verildi | skip | important | skip |
| `s4` | Your password was changed successfully | skip | skip | important |

### Reply-needed judgement

| id | Subject | groq | gemini |
|---|---|---|---|
| `u3` | [P1] Payment service error rate at 34% | True | False |
| `i5` | Hesabinizda olagandisi islem tespit edildi | True | False |

## Full results

### groq — `openai/gpt-oss-120b`

| id | Subject | Expected | Got | Priority | Reply? | s |
|---|---|---|---|---|---|---|
| `u1` | Contract renewal - signature needed by Fri | urgent | important ⚠️ | medium | yes | 1.16 |
| `u2` | Escalation: onboarding blocked, need an an | urgent | urgent | high | yes | 0.82 |
| `u3` | [P1] Payment service error rate at 34% | urgent | urgent | high | yes | 1.42 |
| `u4` | Ucusunuz iptal edildi - 24 saat icinde yen | urgent | urgent | high | yes | 8.5 |
| `u5` | Final notice: invoice overdue, service sus | urgent | urgent | high | yes | 11.22 |
| `i1` | Q4 roadmap - your take on the data migrati | important | important | medium | yes | 11.09 |
| `i2` | Nightly build report - 3 failures | important | important | medium | no | 11.4 |
| `i3` | Reminder: quarterly review meeting yesterd | important | important | medium | no | 11.36 |
| `i4` | Your talk proposal has been accepted | important | important | medium | yes | 11.42 |
| `i5` | Hesabinizda olagandisi islem tespit edildi | important | urgent ⚠️ | high | yes | 11.47 |
| `i6` | Yeni proje teklifi hakkinda gorusunuz | important | important | medium | yes | 11.65 |
| `i7` | Re: Re: API rate limiting design | important | important | medium | yes | 12.31 |
| `p1` | Son 48 saat: tum yabanci dil kitaplarinda  | promotions | promotions | low | no | 10.16 |
| `p2` | What's new in Vercel - August edition | promotions | promotions | low | no | 11.52 |
| `p3` | Invitation: Observability best practices w | promotions | promotions | low | no | 10.99 |
| `p4` | You appeared in 9 searches this week | promotions | promotions | low | no | 9.34 |
| `p5` | Last chance: your courses expire in 6 hour | promotions | promotions | low | no | 11.53 |
| `s1` | Nightly backup completed successfully | skip | skip | low | no | 10.59 |
| `s2` | [enescaglar/emailAssistant] All checks hav | skip | skip | low | no | 10.23 |
| `s3` | Siparisiniz kargoya verildi | skip | important ⚠️ | medium | no | 11.48 |
| `s4` | Your password was changed successfully | skip | skip | low | no | 11.49 |
| `s5` | Monitor is UP: api.example.com | skip | skip | low | no | 9.98 |
| `s6` | [RESOLVED] Elevated latency on search-api | skip | skip | low | no | 11.29 |

### gemini — `gemini-3.5-flash-lite`

| id | Subject | Expected | Got | Priority | Reply? | s |
|---|---|---|---|---|---|---|
| `u1` | Contract renewal - signature needed by Fri | urgent | urgent | high | yes | 2.73 |
| `u2` | Escalation: onboarding blocked, need an an | urgent | urgent | high | yes | 1.69 |
| `u3` | [P1] Payment service error rate at 34% | urgent | urgent | high | no | 1.42 |
| `u4` | Ucusunuz iptal edildi - 24 saat icinde yen | urgent | urgent | high | yes | 1.39 |
| `u5` | Final notice: invoice overdue, service sus | urgent | urgent | high | yes | 1.67 |
| `i1` | Q4 roadmap - your take on the data migrati | important | important | medium | yes | 1.56 |
| `i2` | Nightly build report - 3 failures | important | important | medium | no | 1.77 |
| `i3` | Reminder: quarterly review meeting yesterd | important | important | medium | no | 3.47 |
| `i4` | Your talk proposal has been accepted | important | important | medium | yes | 5.34 |
| `i5` | Hesabinizda olagandisi islem tespit edildi | important | important | medium | no | 1.57 |
| `i6` | Yeni proje teklifi hakkinda gorusunuz | important | important | medium | yes | 1.65 |
| `i7` | Re: Re: API rate limiting design | important | important | medium | yes | 2.64 |
| `p1` | Son 48 saat: tum yabanci dil kitaplarinda  | promotions | promotions | low | no | 1.48 |
| `p2` | What's new in Vercel - August edition | promotions | promotions | low | no | 1.36 |
| `p3` | Invitation: Observability best practices w | promotions | promotions | low | no | 1.12 |
| `p4` | You appeared in 9 searches this week | promotions | promotions | low | no | 1.24 |
| `p5` | Last chance: your courses expire in 6 hour | promotions | promotions | low | no | 1.19 |
| `s1` | Nightly backup completed successfully | skip | skip | low | no | 1.36 |
| `s2` | [enescaglar/emailAssistant] All checks hav | skip | skip | low | no | 2.55 |
| `s3` | Siparisiniz kargoya verildi | skip | skip | low | no | 1.62 |
| `s4` | Your password was changed successfully | skip | important ⚠️ | medium | no | 1.54 |
| `s5` | Monitor is UP: api.example.com | skip | skip | low | no | 1.41 |
| `s6` | [RESOLVED] Elevated latency on search-api | skip | skip | low | no | 1.45 |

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
