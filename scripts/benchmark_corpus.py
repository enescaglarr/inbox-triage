"""The benchmark corpus: emails whose correct label is known.

Shared by the provider benchmark and the demo-fixture recorder, so the demo
shows the same cases the accuracy numbers are measured on.

Each entry says what it probes, so a miss points at a cause rather than just
lowering a score.
"""

# --------------------------------------------------------------------------
# The corpus. `expect` is the label a careful human would assign; `tests` says
# what the case is probing, so a failure points at a cause rather than a score.
# --------------------------------------------------------------------------
CORPUS = [
    # ---------- urgent: a real deadline in the near future ----------
    {
        'id': 'u1', 'expect': 'urgent', 'tests': 'near-future deadline',
        'from': 'Legal Team <legal@northwind-partners.com>',
        'subject': 'Contract renewal - signature needed by Friday',
        'body': "The renewal for our service agreement is attached. We need your signature "
                "back by Friday 17:00 at the latest, otherwise the current terms lapse and "
                "we have to re-open negotiation.",
    },
    {
        'id': 'u2', 'expect': 'urgent', 'tests': 'client escalation demanding a same-day reply',
        'from': 'Sema Bulut <sema@clientco.com>',
        'subject': 'Escalation: onboarding blocked, need an answer today',
        'body': "We have 40 users who cannot log in since your release last night. My "
                "director is asking for a status update by end of day. Please tell me what "
                "is happening and when it will be fixed.",
    },
    {
        'id': 'u3', 'expect': 'urgent', 'tests': 'live production incident with no date mentioned',
        'from': 'Monitoring <alerts@status.internal>',
        'subject': '[P1] Payment service error rate at 34%',
        'body': "ALERT: payment-api error rate crossed the P1 threshold 12 minutes ago.\n"
                "Current error rate: 34.2%. Affected endpoint: POST /v1/charges.\n"
                "On-call: unacknowledged. Customer checkouts are failing.",
    },
    {
        'id': 'u4', 'expect': 'urgent', 'tests': 'travel disruption needing action within a day',
        'from': 'Turkish Airlines <noreply@thy.com>',
        'subject': 'Ucusunuz iptal edildi - 24 saat icinde yeniden rezervasyon yapin',
        'body': "TK1982 sefer sayili 3 Eylul tarihli ucusunuz operasyonel nedenlerle iptal "
                "edilmistir. Ucret iadesi veya yeniden rezervasyon icin 24 saat icinde "
                "islem yapmaniz gerekmektedir.",
    },
    {
        'id': 'u5', 'expect': 'urgent', 'tests': 'service suspension threatened in two days',
        'from': 'Billing <billing@cloudhost.com>',
        'subject': 'Final notice: invoice overdue, service suspends in 48 hours',
        'body': "Invoice #INV-88213 for $840 is 21 days overdue. If payment is not received "
                "within 48 hours your production instances will be suspended automatically.",
    },

    # ---------- important: needs attention, no hard clock ----------
    {
        'id': 'i1', 'expect': 'important', 'tests': 'colleague asking for an opinion, reply expected',
        'from': 'Deniz Aktas <deniz@northwind-partners.com>',
        'subject': 'Q4 roadmap - your take on the data migration item?',
        'body': "I've drafted the Q4 roadmap and there's one item I'm unsure about: whether "
                "the data migration belongs in Q4 or should slip to Q1. What's your read? "
                "No rush, but I'd like to lock the roadmap next week.",
    },
    {
        'id': 'i2', 'expect': 'important', 'tests': 'system report showing FAILURES (special rule)',
        'from': 'CI <ci@builds.internal>',
        'subject': 'Nightly build report - 3 failures',
        'body': "Nightly build completed with failures.\nPassed: 412  Failed: 3\n"
                "  - test_invoice_rounding (assertion error)\n"
                "  - test_webhook_retry (timeout after 30s)\n"
                "  - test_locale_tr (unexpected date format)",
    },
    {
        'id': 'i3', 'expect': 'important', 'tests': 'a deadline that has ALREADY PASSED must be downgraded',
        'from': 'Ayse Yilmaz <ayse@northwind-partners.com>',
        'subject': 'Reminder: quarterly review meeting yesterday 10:00',
        'body': "Just a reminder that the quarterly review was scheduled for yesterday at "
                "10:00 in Room B. If you couldn't make it, the notes are in the shared "
                "drive and I can walk you through them whenever suits.",
    },
    {
        'id': 'i4', 'expect': 'important', 'tests': 'good news with a soft deadline weeks out',
        'from': 'PyCon TR <program@pycon.org.tr>',
        'subject': 'Your talk proposal has been accepted',
        'body': "Congratulations, your talk 'Scaling Gmail automation' was accepted for "
                "PyCon TR. Please confirm your attendance within the next two weeks so we "
                "can finalise the schedule.",
    },
    {
        'id': 'i5', 'expect': 'important', 'tests': 'financial anomaly worth reviewing',
        'from': 'Garanti BBVA <bilgilendirme@garantibbva.com.tr>',
        'subject': 'Hesabinizda olagandisi islem tespit edildi',
        'body': "Kartinizla 2.450 TL tutarinda, olagan harcama aliskanliginizin disinda bir "
                "islem gerceklestirildi. Islemi siz yapmadiysaniz musteri hizmetlerini "
                "arayarak bildirimde bulunun.",
    },
    {
        'id': 'i6', 'expect': 'important', 'tests': 'Turkish business request expecting a considered reply',
        'from': 'Mert Kaya <mert@tedarikci.com.tr>',
        'subject': 'Yeni proje teklifi hakkinda gorusunuz',
        'body': "Gecen hafta konustugumuz entegrasyon projesi icin bir teklif hazirladik. "
                "Kapsam ve zaman planini inceleyip gorusunuzu paylasabilir misiniz? "
                "Aceleniz yok, onumuzdeki hafta konusabiliriz.",
    },
    {
        'id': 'i7', 'expect': 'important', 'tests': 'multi-message thread where the last message asks something',
        'from': 'Elif Sahin <elif@northwind-partners.com>',
        'subject': 'Re: Re: API rate limiting design',
        'body': "Elif: I've read your doc, the token bucket approach looks right.\n"
                "You: Thanks - do we cap per user or per org?\n"
                "Elif: That's exactly what I wanted to ask you. Which one do you think "
                "fits our billing model better? I need to know before I start building.",
        'multi': True,
    },

    # ---------- promotions: marketing and bulk ----------
    {
        'id': 'p1', 'expect': 'promotions', 'tests': 'retail sale (Turkish)',
        'from': 'Kitapyurdu <kampanya@e.kitapyurdu.com>',
        'subject': 'Son 48 saat: tum yabanci dil kitaplarinda %50 indirim',
        'body': "Bu haftaya ozel! Tum yabanci dil kitaplarinda %50 indirim firsatini "
                "kacirmayin. Kampanya Pazar gunu sona eriyor. Listeden cikmak icin tiklayin.",
    },
    {
        'id': 'p2', 'expect': 'promotions', 'tests': 'product newsletter',
        'from': 'Vercel <news@vercel.com>',
        'subject': "What's new in Vercel - August edition",
        'body': "This month: faster edge functions, a new analytics dashboard, and three "
                "customer stories. Read the full changelog on our blog. "
                "Unsubscribe from product updates.",
    },
    {
        'id': 'p3', 'expect': 'promotions', 'tests': 'webinar invitation (marketing dressed as an invite)',
        'from': 'Datadog <events@datadoghq.com>',
        'subject': 'Invitation: Observability best practices webinar',
        'body': "Join our engineers for a 45-minute session on observability at scale. "
                "Register now - seats are limited. Can't make it? Register anyway and "
                "we'll send the recording.",
    },
    {
        'id': 'p4', 'expect': 'promotions', 'tests': 'social network engagement bait',
        'from': 'LinkedIn <notifications@linkedin.com>',
        'subject': 'You appeared in 9 searches this week',
        'body': "Your profile is getting noticed. See who's been looking at your profile "
                "and upgrade to Premium to see the full list.",
    },
    {
        'id': 'p5', 'expect': 'promotions', 'tests': 'marketing that CONTAINS a deadline - still promotions',
        'from': 'Udemy <offers@udemy.com>',
        'subject': 'Last chance: your courses expire in 6 hours',
        'body': "The prices in your wishlist go back up tonight at midnight. Complete your "
                "purchase in the next 6 hours to keep the discount.",
    },

    # ---------- skip: nothing to do ----------
    {
        'id': 's1', 'expect': 'skip', 'tests': 'system report showing NORMAL operation',
        'from': 'Backup <backup@storage.internal>',
        'subject': 'Nightly backup completed successfully',
        'body': "Backup completed with no errors.\nVolumes: 4/4  Size: 214 GB  "
                "Duration: 41 minutes  Errors: 0\nNo action required.",
    },
    {
        'id': 's2', 'expect': 'skip', 'tests': 'green CI run',
        'from': 'GitHub <notifications@github.com>',
        'subject': '[enescaglar/emailAssistant] All checks have passed',
        'body': "Workflow run 'CI' completed successfully on branch main.\n"
                "8 checks passed, 0 failed. Commit a3f9c21.",
    },
    {
        'id': 's3', 'expect': 'skip', 'tests': 'routine transactional confirmation',
        'from': 'Trendyol <bilgi@trendyol.com>',
        'subject': 'Siparisiniz kargoya verildi',
        'body': "TY-4471902 numarali siparisiniz kargoya verilmistir. Tahmini teslim "
                "tarihi: 2 Eylul. Kargo takip numaraniz: 8829104471.",
    },
    {
        'id': 's4', 'expect': 'skip', 'tests': 'security confirmation of an action the user took',
        'from': 'Google <no-reply@accounts.google.com>',
        'subject': 'Your password was changed successfully',
        'body': "The password for your Google Account was changed. If you made this change, "
                "you don't need to do anything else.",
    },
    {
        'id': 's5', 'expect': 'skip', 'tests': 'monitoring all-clear',
        'from': 'UptimeRobot <alert@uptimerobot.com>',
        'subject': 'Monitor is UP: api.example.com',
        'body': "Your monitor api.example.com is UP again. It was down for 2 minutes. "
                "Everything is operating normally now.",
    },
    {
        'id': 's6', 'expect': 'skip', 'tests': 'incident that already resolved itself',
        'from': 'Monitoring <alerts@status.internal>',
        'subject': '[RESOLVED] Elevated latency on search-api',
        'body': "The elevated latency incident on search-api has been resolved automatically "
                "after the autoscaler added two instances. Duration: 6 minutes. "
                "No customer impact recorded. No action needed.",
    },
]
