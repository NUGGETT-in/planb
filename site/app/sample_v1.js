// Loaded as a classic script so the snapshot works from file URLs.
const snapshot = {
  "_note": "saved responses from the demo workspace api, used only when the api cannot be reached.",
  "GET /api/workspace": {
    "workspace": {
      "name": "YourShop",
      "platform": "MoEngage",
      "member": {
        "name": "Demo user",
        "role": "CRM lead"
      },
      "note": "a sample workspace. the campaigns are made up; the checks are real."
    },
    "runs": [
      {
        "id": "run-108",
        "checked_at": "2026-12-18T17:58:00+05:30",
        "checked_by": "Ananya",
        "campaign_name": "weekend offer push",
        "channel": "push",
        "channel_label": "push",
        "audience_count": 400000,
        "verdict": "clean",
        "story": "re-checked after fixing the offer. goes out as briefed.",
        "findings": 0,
        "counts": {
          "passed": 16,
          "failed": 0,
          "could_not_verify": 2,
          "not_applicable": 10
        }
      },
      {
        "id": "run-107",
        "checked_at": "2026-12-18T17:52:00+05:30",
        "checked_by": "Ananya",
        "campaign_name": "weekend offer push",
        "channel": "push",
        "channel_label": "push",
        "audience_count": 400000,
        "verdict": "blocked_findings",
        "story": "the offer was copied as 50% instead of the briefed 20%.",
        "findings": 2,
        "counts": {
          "passed": 14,
          "failed": 2,
          "could_not_verify": 2,
          "not_applicable": 10
        }
      },
      {
        "id": "run-106",
        "checked_at": "2026-12-18T15:10:00+05:30",
        "checked_by": "Rohit",
        "campaign_name": "weekend offer whatsapp",
        "channel": "whatsapp",
        "channel_label": "whatsapp",
        "audience_count": 400000,
        "verdict": "blocked_findings",
        "story": "the approved template was paused by meta an hour before the send.",
        "findings": 1,
        "counts": {
          "passed": 16,
          "failed": 1,
          "could_not_verify": 2,
          "not_applicable": 9
        }
      },
      {
        "id": "run-105",
        "checked_at": "2026-12-17T19:30:00+05:30",
        "checked_by": "Rohit",
        "campaign_name": "weekend offer sms",
        "channel": "sms",
        "channel_label": "sms",
        "audience_count": 400000,
        "verdict": "advisory_only",
        "story": "a name placeholder with no fallback, and an emoji that makes the sms bill as two.",
        "findings": 3,
        "counts": {
          "passed": 13,
          "failed": 3,
          "could_not_verify": 2,
          "not_applicable": 10
        }
      },
      {
        "id": "run-104",
        "checked_at": "2026-12-17T12:05:00+05:30",
        "checked_by": "Meera",
        "campaign_name": "weekend offer email",
        "channel": "email",
        "channel_label": "email",
        "audience_count": 400000,
        "verdict": "blocked_findings",
        "story": "set to ignore do-not-disturb hours and the frequency cap, with no preview text.",
        "findings": 3,
        "counts": {
          "passed": 15,
          "failed": 3,
          "could_not_verify": 2,
          "not_applicable": 8
        }
      },
      {
        "id": "run-103",
        "checked_at": "2026-12-16T16:40:00+05:30",
        "checked_by": "Meera",
        "campaign_name": "weekend offer inapp",
        "channel": "inapp",
        "channel_label": "in-app",
        "audience_count": 400000,
        "verdict": "clean",
        "story": "matches the brief on every point.",
        "findings": 0,
        "counts": {
          "passed": 13,
          "failed": 0,
          "could_not_verify": 2,
          "not_applicable": 13
        }
      },
      {
        "id": "run-102",
        "checked_at": "2026-12-16T11:20:00+05:30",
        "checked_by": "Ananya",
        "campaign_name": "weekend offer email",
        "channel": "email",
        "channel_label": "email",
        "audience_count": 400000,
        "verdict": "blocked_findings",
        "story": "the audience was switched to lapsed users, and the send moved a day early.",
        "findings": 2,
        "counts": {
          "passed": 16,
          "failed": 2,
          "could_not_verify": 2,
          "not_applicable": 8
        }
      },
      {
        "id": "run-101",
        "checked_at": "2026-12-15T18:15:00+05:30",
        "checked_by": "Rohit",
        "campaign_name": "flash sale push",
        "channel": "push",
        "channel_label": "push",
        "audience_count": 400000,
        "verdict": "clean",
        "story": "a new campaign with no row in the brief, so the brief checks could not run.",
        "findings": 0,
        "counts": {
          "passed": 10,
          "failed": 0,
          "could_not_verify": 8,
          "not_applicable": 10
        }
      }
    ],
    "totals": {
      "runs": 8,
      "by_verdict": {
        "clean": 3,
        "blocked_findings": 4,
        "advisory_only": 1
      },
      "findings": 11
    }
  },
  "GET /api/workspace/briefs": {
    "briefs": [
      {
        "id": "weekend-sale",
        "name": "Weekend sale brief",
        "uploaded_at": "2026-12-15T10:00:00+05:30",
        "uploaded_by": "Meera",
        "rows": [
          {
            "campaign_name": "weekend offer push",
            "channel": "push",
            "channel_label": "push",
            "subject": "Weekend sale",
            "copy": "20% off everything this weekend. Use code WEEKEND.",
            "audience": "all customers",
            "send_at": "2026-12-19T10:00:00+05:30",
            "status": "approved"
          },
          {
            "campaign_name": "weekend offer sms",
            "channel": "sms",
            "channel_label": "sms",
            "subject": "Weekend sale",
            "copy": "20% off everything this weekend. Use code WEEKEND.",
            "audience": "all customers",
            "send_at": "2026-12-19T10:00:00+05:30",
            "status": "approved"
          },
          {
            "campaign_name": "weekend offer email",
            "channel": "email",
            "channel_label": "email",
            "subject": "Weekend sale",
            "copy": "20% off everything this weekend. Use code WEEKEND.",
            "audience": "all customers",
            "send_at": "2026-12-19T10:00:00+05:30",
            "status": "approved"
          },
          {
            "campaign_name": "weekend offer whatsapp",
            "channel": "whatsapp",
            "channel_label": "whatsapp",
            "subject": "Weekend sale",
            "copy": "20% off everything this weekend. Use code WEEKEND.",
            "audience": "all customers",
            "send_at": "2026-12-19T10:00:00+05:30",
            "status": "approved"
          },
          {
            "campaign_name": "weekend offer inapp",
            "channel": "inapp",
            "channel_label": "in-app",
            "subject": "Weekend sale",
            "copy": "20% off everything this weekend. Use code WEEKEND.",
            "audience": "all customers",
            "send_at": "2026-12-19T10:00:00+05:30",
            "status": "approved"
          }
        ]
      }
    ]
  },
  "GET /api/workspace/rules": {
    "groups": [
      {
        "group": "briefed",
        "question": "is this what we briefed?",
        "checks": [
          {
            "rule_id": "brief_channel_matches",
            "plain": "the campaign goes out on the channel the brief asked for.",
            "severity": "high",
            "channels": []
          },
          {
            "rule_id": "brief_segment_matches",
            "plain": "the campaign goes to the audience the brief asked for.",
            "severity": "high",
            "channels": []
          },
          {
            "rule_id": "brief_offer_matches",
            "plain": "the offer numbers, like discounts and prices, match the brief.",
            "severity": "high",
            "channels": []
          },
          {
            "rule_id": "brief_subject_matches",
            "plain": "the subject or title matches the brief.",
            "severity": "medium",
            "channels": []
          },
          {
            "rule_id": "brief_copy_matches",
            "plain": "the message text matches the brief.",
            "severity": "medium",
            "channels": []
          },
          {
            "rule_id": "brief_send_time_matches",
            "plain": "the send time matches the brief.",
            "severity": "medium",
            "channels": []
          }
        ]
      },
      {
        "group": "reach",
        "question": "will it reach people?",
        "checks": [
          {
            "rule_id": "wa_template_chosen",
            "plain": "a whatsapp template is attached, because whatsapp messages cannot send without one.",
            "severity": "high",
            "channels": [
              "whatsapp"
            ]
          },
          {
            "rule_id": "wa_template_active",
            "plain": "the whatsapp template is approved and active, so the message actually gets delivered.",
            "severity": "high",
            "channels": [
              "whatsapp"
            ]
          },
          {
            "rule_id": "opt_in_not_bypassed",
            "plain": "the message only goes to people who agreed to get whatsapp messages.",
            "severity": "high",
            "channels": [
              "whatsapp"
            ]
          },
          {
            "rule_id": "dnd_not_bypassed",
            "plain": "the message respects people's do-not-disturb hours.",
            "severity": "medium",
            "channels": []
          },
          {
            "rule_id": "fc_not_ignored",
            "plain": "people are not sent more messages than their daily limit allows.",
            "severity": "medium",
            "channels": []
          },
          {
            "rule_id": "sms_promo_on_trans_route",
            "plain": "an sms sent as transactional does not use promotional wording, which carriers can block.",
            "severity": "medium",
            "channels": [
              "sms"
            ]
          }
        ]
      },
      {
        "group": "read",
        "question": "will it read right?",
        "checks": [
          {
            "rule_id": "campaign_named",
            "plain": "every campaign has a name, so it is easy to find later.",
            "severity": "low",
            "channels": []
          },
          {
            "rule_id": "subject_present",
            "plain": "every email has a subject line.",
            "severity": "high",
            "channels": [
              "email"
            ]
          },
          {
            "rule_id": "body_present",
            "plain": "the message is not empty.",
            "severity": "high",
            "channels": [
              "email",
              "push",
              "sms"
            ]
          },
          {
            "rule_id": "unresolved_tokens",
            "plain": "placeholders for personal details, like a first name, are written so the platform can fill them in.",
            "severity": "high",
            "channels": []
          },
          {
            "rule_id": "unresolved_tokens_subject",
            "plain": "placeholders in the subject or title are written so the platform can fill them in.",
            "severity": "high",
            "channels": [
              "email",
              "push"
            ]
          },
          {
            "rule_id": "unrecognised_tokens",
            "plain": "placeholders use names the platform recognises, so they are not sent blank.",
            "severity": "high",
            "channels": []
          },
          {
            "rule_id": "personalisation_fallback",
            "plain": "placeholders have a fallback, so people missing that detail still get the message.",
            "severity": "medium",
            "channels": []
          },
          {
            "rule_id": "sms_length",
            "plain": "the sms fits in 160 characters, so it is charged as one message.",
            "severity": "medium",
            "channels": [
              "sms"
            ]
          },
          {
            "rule_id": "push_title_length",
            "plain": "the push title is short enough to show in full on phones.",
            "severity": "medium",
            "channels": [
              "push"
            ]
          },
          {
            "rule_id": "whatsapp_length",
            "plain": "the whatsapp message stays within whatsapp's 1024 character limit.",
            "severity": "medium",
            "channels": [
              "whatsapp"
            ]
          },
          {
            "rule_id": "email_preview_text_present",
            "plain": "the email has preview text, the short line people see next to the subject in their inbox.",
            "severity": "low",
            "channels": [
              "email"
            ]
          },
          {
            "rule_id": "email_subject_length",
            "plain": "the email subject is short enough to show in full on phones.",
            "severity": "low",
            "channels": [
              "email"
            ]
          },
          {
            "rule_id": "sms_unicode_cost",
            "plain": "the sms avoids emojis and special characters that make it cost more to send.",
            "severity": "medium",
            "channels": [
              "sms"
            ]
          }
        ]
      },
      {
        "group": "tap",
        "question": "will the tap work?",
        "checks": [
          {
            "rule_id": "links_resolve",
            "plain": "every link in the message opens a working page.",
            "severity": "high",
            "channels": []
          },
          {
            "rule_id": "link_tokens_unresolved",
            "plain": "links do not contain placeholders the platform cannot fill in.",
            "severity": "high",
            "channels": []
          },
          {
            "rule_id": "deeplink_lands_on_content",
            "plain": "links take people to the exact page they point to, not somewhere else like the homepage.",
            "severity": "medium",
            "channels": []
          }
        ]
      }
    ],
    "total": 28,
    "ungrouped": []
  },
  "GET /api/workspace/runs/run-108": {
    "id": "run-108",
    "checked_at": "2026-12-18T17:58:00+05:30",
    "checked_by": "Ananya",
    "story": "re-checked after fixing the offer. goes out as briefed.",
    "campaign": {
      "name": "weekend offer push",
      "channel": "push",
      "channel_label": "push",
      "subject": "Weekend sale",
      "body": "20% off everything this weekend. Use code WEEKEND.",
      "preview": null,
      "links": [
        "https://shop.example/weekend-offer"
      ],
      "audience": "all customers",
      "audience_count": 400000,
      "send_at": "2026-12-19T10:00:00+05:30",
      "settings": {
        "bypass_opt_in": false,
        "bypass_dnd": false,
        "ignore_fc": false,
        "message_type": "PROMO"
      },
      "template": null
    },
    "verdict": "clean",
    "brief_matched": true,
    "brief_match_reason": "matched on channel and name",
    "findings": [],
    "not_verified": [
      {
        "rule_id": "deeplink_lands_on_content",
        "reason": "link resolution needs a network run; this was an offline check."
      },
      {
        "rule_id": "links_resolve",
        "reason": "link resolution needs a network run; this was an offline check."
      }
    ],
    "checks": [
      {
        "rule_id": "brief_channel_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_segment_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_offer_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_subject_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_copy_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_send_time_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "wa_template_chosen",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "wa_template_active",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "opt_in_not_bypassed",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "dnd_not_bypassed",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "fc_not_ignored",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "sms_promo_on_trans_route",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "campaign_named",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "subject_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "body_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens_subject",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unrecognised_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "personalisation_fallback",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "push_title_length",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "whatsapp_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_preview_text_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_subject_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "sms_unicode_cost",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "links_resolve",
        "group": "tap",
        "status": "could_not_verify"
      },
      {
        "rule_id": "link_tokens_unresolved",
        "group": "tap",
        "status": "passed"
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "group": "tap",
        "status": "could_not_verify"
      }
    ],
    "duration_ms": 53
  },
  "GET /api/workspace/runs/run-107": {
    "id": "run-107",
    "checked_at": "2026-12-18T17:52:00+05:30",
    "checked_by": "Ananya",
    "story": "the offer was copied as 50% instead of the briefed 20%.",
    "campaign": {
      "name": "weekend offer push",
      "channel": "push",
      "channel_label": "push",
      "subject": "Weekend sale",
      "body": "50% off everything this weekend. Use code WEEKEND.",
      "preview": null,
      "links": [
        "https://shop.example/weekend-offer"
      ],
      "audience": "all customers",
      "audience_count": 400000,
      "send_at": "2026-12-19T10:00:00+05:30",
      "settings": {
        "bypass_opt_in": false,
        "bypass_dnd": false,
        "ignore_fc": false,
        "message_type": "PROMO"
      },
      "template": null
    },
    "verdict": "blocked_findings",
    "brief_matched": true,
    "brief_match_reason": "matched on channel and name",
    "findings": [
      {
        "rule_id": "brief_offer_matches",
        "severity": "high",
        "determinism": "strict",
        "message": "the numbers in the copy do not match the brief: the brief's 20% is not in the campaign. an offer that differs from what was signed off goes out to every recipient.",
        "evidence": {
          "field": "body",
          "compared": "numbers_match",
          "brief_says": "20%",
          "campaign_says": "50%",
          "brief_key": "showcase:push:weekend offer push",
          "brief_id": "",
          "brief_hash": ""
        },
        "estimated_saving_paise": 0,
        "fix_in": "content › message body"
      },
      {
        "rule_id": "brief_copy_matches",
        "severity": "medium",
        "determinism": "advisory",
        "message": "the copy is not the message the brief asked for: they differ from the start: the brief says '20% off everything this weekend. use...' and the campaign says '50% off everything this weekend. use...'.",
        "evidence": {
          "field": "body",
          "compared": "equals_normalised",
          "brief_says": "20% off everything this weekend. Use code WEEKEND.",
          "campaign_says": "50% off everything this weekend. Use code WEEKEND.",
          "brief_key": "showcase:push:weekend offer push",
          "brief_id": "",
          "brief_hash": ""
        },
        "estimated_saving_paise": 0,
        "fix_in": "content › message body"
      }
    ],
    "not_verified": [
      {
        "rule_id": "deeplink_lands_on_content",
        "reason": "link resolution needs a network run; this was an offline check."
      },
      {
        "rule_id": "links_resolve",
        "reason": "link resolution needs a network run; this was an offline check."
      }
    ],
    "checks": [
      {
        "rule_id": "brief_channel_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_segment_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_offer_matches",
        "group": "briefed",
        "status": "failed"
      },
      {
        "rule_id": "brief_subject_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_copy_matches",
        "group": "briefed",
        "status": "failed"
      },
      {
        "rule_id": "brief_send_time_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "wa_template_chosen",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "wa_template_active",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "opt_in_not_bypassed",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "dnd_not_bypassed",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "fc_not_ignored",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "sms_promo_on_trans_route",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "campaign_named",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "subject_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "body_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens_subject",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unrecognised_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "personalisation_fallback",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "push_title_length",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "whatsapp_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_preview_text_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_subject_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "sms_unicode_cost",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "links_resolve",
        "group": "tap",
        "status": "could_not_verify"
      },
      {
        "rule_id": "link_tokens_unresolved",
        "group": "tap",
        "status": "passed"
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "group": "tap",
        "status": "could_not_verify"
      }
    ],
    "duration_ms": 15
  },
  "GET /api/workspace/runs/run-106": {
    "id": "run-106",
    "checked_at": "2026-12-18T15:10:00+05:30",
    "checked_by": "Rohit",
    "story": "the approved template was paused by meta an hour before the send.",
    "campaign": {
      "name": "weekend offer whatsapp",
      "channel": "whatsapp",
      "channel_label": "whatsapp",
      "subject": "Weekend sale",
      "body": "20% off everything this weekend. Use code WEEKEND.",
      "preview": null,
      "links": [
        "https://shop.example/weekend-offer"
      ],
      "audience": "all customers",
      "audience_count": 400000,
      "send_at": "2026-12-19T10:00:00+05:30",
      "settings": {
        "bypass_opt_in": false,
        "bypass_dnd": false,
        "ignore_fc": false,
        "message_type": "PROMO"
      },
      "template": {
        "id": "synthetic-weekend-template",
        "status": "PAUSED",
        "body": "20% off everything this weekend. Use code WEEKEND."
      }
    },
    "verdict": "blocked_findings",
    "brief_matched": true,
    "brief_match_reason": "matched on channel and name",
    "findings": [
      {
        "rule_id": "wa_template_active",
        "severity": "high",
        "determinism": "strict",
        "message": "the whatsapp template is 'PAUSED', not active. meta pauses or rejects templates without warning, and a campaign on an inactive template silently fails.",
        "evidence": {
          "field": "template_status",
          "value": "PAUSED",
          "allowed": [
            "ACTIVE",
            "active"
          ]
        },
        "estimated_saving_paise": 0,
        "fix_in": "template"
      }
    ],
    "not_verified": [
      {
        "rule_id": "deeplink_lands_on_content",
        "reason": "link resolution needs a network run; this was an offline check."
      },
      {
        "rule_id": "links_resolve",
        "reason": "link resolution needs a network run; this was an offline check."
      }
    ],
    "checks": [
      {
        "rule_id": "brief_channel_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_segment_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_offer_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_subject_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_copy_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_send_time_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "wa_template_chosen",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "wa_template_active",
        "group": "reach",
        "status": "failed"
      },
      {
        "rule_id": "opt_in_not_bypassed",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "dnd_not_bypassed",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "fc_not_ignored",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "sms_promo_on_trans_route",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "campaign_named",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "subject_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "body_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "unresolved_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens_subject",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "unrecognised_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "personalisation_fallback",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "push_title_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "whatsapp_length",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "email_preview_text_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_subject_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "sms_unicode_cost",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "links_resolve",
        "group": "tap",
        "status": "could_not_verify"
      },
      {
        "rule_id": "link_tokens_unresolved",
        "group": "tap",
        "status": "passed"
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "group": "tap",
        "status": "could_not_verify"
      }
    ],
    "duration_ms": 17
  },
  "GET /api/workspace/runs/run-105": {
    "id": "run-105",
    "checked_at": "2026-12-17T19:30:00+05:30",
    "checked_by": "Rohit",
    "story": "a name placeholder with no fallback, and an emoji that makes the sms bill as two.",
    "campaign": {
      "name": "weekend offer sms",
      "channel": "sms",
      "channel_label": "sms",
      "subject": "Weekend sale",
      "body": "Hi {{user.first_name}} 🎉 20% off everything this weekend. Use code WEEKEND at checkout before Sunday midnight, on every order.",
      "preview": null,
      "links": [
        "https://shop.example/weekend-offer"
      ],
      "audience": "all customers",
      "audience_count": 400000,
      "send_at": "2026-12-19T10:00:00+05:30",
      "settings": {
        "bypass_opt_in": false,
        "bypass_dnd": false,
        "ignore_fc": false,
        "message_type": "PROMO"
      },
      "template": null
    },
    "verdict": "advisory_only",
    "brief_matched": true,
    "brief_match_reason": "matched on channel and name",
    "findings": [
      {
        "rule_id": "brief_copy_matches",
        "severity": "medium",
        "determinism": "advisory",
        "message": "the copy is not the message the brief asked for: they differ from the start: the brief says '20% off everything this weekend. use...' and the campaign says 'hi {token} 🎉 20% off everything this...'.",
        "evidence": {
          "field": "body",
          "compared": "equals_normalised",
          "brief_says": "20% off everything this weekend. Use code WEEKEND.",
          "campaign_says": "Hi {{user.first_name}} 🎉 20% off everything this weekend. Use code WEEKEND at checkout before Sunday midnight, on every order.",
          "brief_key": "showcase:sms:weekend offer sms",
          "brief_id": "",
          "brief_hash": ""
        },
        "estimated_saving_paise": 0,
        "fix_in": "content › message body"
      },
      {
        "rule_id": "personalisation_fallback",
        "severity": "medium",
        "determinism": "advisory",
        "message": "{{user.first_name}} has no fallback (placeholders affected: 1). anyone missing that detail will not get this message at all. add |default('...') unless skipping them is the point.",
        "evidence": {
          "fields": [
            "subject",
            "body",
            "links"
          ],
          "matches": [
            "{{user.first_name}}"
          ]
        },
        "estimated_saving_paise": 0,
        "fix_in": "content › message body"
      },
      {
        "rule_id": "sms_unicode_cost",
        "severity": "medium",
        "determinism": "advisory",
        "message": "unicode characters (🎉) switch this 126-char sms from gsm to ucs-2 encoding: 2 billed segments instead of 1. that multiplies the cost of every single send.",
        "evidence": {
          "field": "body",
          "length": 126,
          "unicode_chars": [
            "🎉"
          ],
          "billed_segments": 2,
          "gsm_segments": 1
        },
        "estimated_saving_paise": 0,
        "cost_unknown": "no collected sms history for this account yet, so this finding cannot be sized in rupees",
        "fix_in": "content › message body"
      }
    ],
    "not_verified": [
      {
        "rule_id": "deeplink_lands_on_content",
        "reason": "link resolution needs a network run; this was an offline check."
      },
      {
        "rule_id": "links_resolve",
        "reason": "link resolution needs a network run; this was an offline check."
      }
    ],
    "checks": [
      {
        "rule_id": "brief_channel_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_segment_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_offer_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_subject_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_copy_matches",
        "group": "briefed",
        "status": "failed"
      },
      {
        "rule_id": "brief_send_time_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "wa_template_chosen",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "wa_template_active",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "opt_in_not_bypassed",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "dnd_not_bypassed",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "fc_not_ignored",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "sms_promo_on_trans_route",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "campaign_named",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "subject_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "body_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens_subject",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "unrecognised_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "personalisation_fallback",
        "group": "read",
        "status": "failed"
      },
      {
        "rule_id": "sms_length",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "push_title_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "whatsapp_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_preview_text_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_subject_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "sms_unicode_cost",
        "group": "read",
        "status": "failed"
      },
      {
        "rule_id": "links_resolve",
        "group": "tap",
        "status": "could_not_verify"
      },
      {
        "rule_id": "link_tokens_unresolved",
        "group": "tap",
        "status": "passed"
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "group": "tap",
        "status": "could_not_verify"
      }
    ],
    "duration_ms": 16
  },
  "GET /api/workspace/runs/run-104": {
    "id": "run-104",
    "checked_at": "2026-12-17T12:05:00+05:30",
    "checked_by": "Meera",
    "story": "set to ignore do-not-disturb hours and the frequency cap, with no preview text.",
    "campaign": {
      "name": "weekend offer email",
      "channel": "email",
      "channel_label": "email",
      "subject": "Weekend sale",
      "body": "20% off everything this weekend. Use code WEEKEND.",
      "preview": null,
      "links": [
        "https://shop.example/weekend-offer"
      ],
      "audience": "all customers",
      "audience_count": 400000,
      "send_at": "2026-12-19T10:00:00+05:30",
      "settings": {
        "bypass_opt_in": false,
        "bypass_dnd": true,
        "ignore_fc": true,
        "message_type": "PROMO"
      },
      "template": null
    },
    "verdict": "blocked_findings",
    "brief_matched": true,
    "brief_match_reason": "matched on channel and name",
    "findings": [
      {
        "rule_id": "dnd_not_bypassed",
        "severity": "medium",
        "determinism": "strict",
        "message": "this campaign bypasses do-not-disturb hours. deliberate sometimes, but worth a second look every time.",
        "evidence": {
          "field": "bypass_dnd",
          "value": true
        },
        "estimated_saving_paise": 0,
        "fix_in": "delivery controls › do not disturb"
      },
      {
        "rule_id": "fc_not_ignored",
        "severity": "medium",
        "determinism": "strict",
        "message": "this campaign ignores the frequency cap, so recipients can be messaged past their daily limit.",
        "evidence": {
          "field": "ignore_fc",
          "value": true
        },
        "estimated_saving_paise": 0,
        "fix_in": "delivery controls › frequency capping"
      },
      {
        "rule_id": "email_preview_text_present",
        "severity": "low",
        "determinism": "advisory",
        "message": "the preview text is empty. inboxes will show whatever text comes first in the body instead - that line is free advertising space going unused.",
        "evidence": {
          "field": "email_preview_text"
        },
        "estimated_saving_paise": 0,
        "fix_in": "content › preview text"
      }
    ],
    "not_verified": [
      {
        "rule_id": "deeplink_lands_on_content",
        "reason": "link resolution needs a network run; this was an offline check."
      },
      {
        "rule_id": "links_resolve",
        "reason": "link resolution needs a network run; this was an offline check."
      }
    ],
    "checks": [
      {
        "rule_id": "brief_channel_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_segment_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_offer_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_subject_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_copy_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_send_time_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "wa_template_chosen",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "wa_template_active",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "opt_in_not_bypassed",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "dnd_not_bypassed",
        "group": "reach",
        "status": "failed"
      },
      {
        "rule_id": "fc_not_ignored",
        "group": "reach",
        "status": "failed"
      },
      {
        "rule_id": "sms_promo_on_trans_route",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "campaign_named",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "subject_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "body_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens_subject",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unrecognised_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "personalisation_fallback",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "push_title_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "whatsapp_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_preview_text_present",
        "group": "read",
        "status": "failed"
      },
      {
        "rule_id": "email_subject_length",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_unicode_cost",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "links_resolve",
        "group": "tap",
        "status": "could_not_verify"
      },
      {
        "rule_id": "link_tokens_unresolved",
        "group": "tap",
        "status": "passed"
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "group": "tap",
        "status": "could_not_verify"
      }
    ],
    "duration_ms": 16
  },
  "GET /api/workspace/runs/run-103": {
    "id": "run-103",
    "checked_at": "2026-12-16T16:40:00+05:30",
    "checked_by": "Meera",
    "story": "matches the brief on every point.",
    "campaign": {
      "name": "weekend offer inapp",
      "channel": "inapp",
      "channel_label": "in-app",
      "subject": "Weekend sale",
      "body": "20% off everything this weekend. Use code WEEKEND.",
      "preview": null,
      "links": [
        "https://shop.example/weekend-offer"
      ],
      "audience": "all customers",
      "audience_count": 400000,
      "send_at": "2026-12-19T10:00:00+05:30",
      "settings": {
        "bypass_opt_in": false,
        "bypass_dnd": false,
        "ignore_fc": false,
        "message_type": "PROMO"
      },
      "template": null
    },
    "verdict": "clean",
    "brief_matched": true,
    "brief_match_reason": "matched on channel and name",
    "findings": [],
    "not_verified": [
      {
        "rule_id": "deeplink_lands_on_content",
        "reason": "link resolution needs a network run; this was an offline check."
      },
      {
        "rule_id": "links_resolve",
        "reason": "link resolution needs a network run; this was an offline check."
      }
    ],
    "checks": [
      {
        "rule_id": "brief_channel_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_segment_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_offer_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_subject_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_copy_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_send_time_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "wa_template_chosen",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "wa_template_active",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "opt_in_not_bypassed",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "dnd_not_bypassed",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "fc_not_ignored",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "sms_promo_on_trans_route",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "campaign_named",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "subject_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "body_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "unresolved_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens_subject",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "unrecognised_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "personalisation_fallback",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "push_title_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "whatsapp_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_preview_text_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_subject_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "sms_unicode_cost",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "links_resolve",
        "group": "tap",
        "status": "could_not_verify"
      },
      {
        "rule_id": "link_tokens_unresolved",
        "group": "tap",
        "status": "passed"
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "group": "tap",
        "status": "could_not_verify"
      }
    ],
    "duration_ms": 16
  },
  "GET /api/workspace/runs/run-102": {
    "id": "run-102",
    "checked_at": "2026-12-16T11:20:00+05:30",
    "checked_by": "Ananya",
    "story": "the audience was switched to lapsed users, and the send moved a day early.",
    "campaign": {
      "name": "weekend offer email",
      "channel": "email",
      "channel_label": "email",
      "subject": "Weekend sale",
      "body": "20% off everything this weekend. Use code WEEKEND.",
      "preview": "your weekend offer is here",
      "links": [
        "https://shop.example/weekend-offer"
      ],
      "audience": "lapsed users",
      "audience_count": 400000,
      "send_at": "2026-12-18T10:00:00+05:30",
      "settings": {
        "bypass_opt_in": false,
        "bypass_dnd": false,
        "ignore_fc": false,
        "message_type": "PROMO"
      },
      "template": null
    },
    "verdict": "blocked_findings",
    "brief_matched": true,
    "brief_match_reason": "matched on channel and name",
    "findings": [
      {
        "rule_id": "brief_segment_matches",
        "severity": "high",
        "determinism": "strict",
        "message": "this is going to a different audience than the brief asked for. the brief says all customers, the campaign says lapsed users.",
        "evidence": {
          "field": "target_audience",
          "compared": "equals_normalised",
          "brief_says": "all customers",
          "campaign_says": "lapsed users",
          "brief_key": "showcase:email:weekend offer email",
          "brief_id": "",
          "brief_hash": ""
        },
        "estimated_saving_paise": 0,
        "fix_in": "audience"
      },
      {
        "rule_id": "brief_send_time_matches",
        "severity": "medium",
        "determinism": "advisory",
        "message": "the send time differs from the brief. brief: 2026-12-19T10:00:00+05:30. campaign: 2026-12-18T10:00:00+05:30.",
        "evidence": {
          "field": "send_time",
          "compared": "equals_normalised",
          "brief_says": "2026-12-19T10:00:00+05:30",
          "campaign_says": "2026-12-18T10:00:00+05:30",
          "brief_key": "showcase:email:weekend offer email",
          "brief_id": "",
          "brief_hash": ""
        },
        "estimated_saving_paise": 0,
        "fix_in": "schedule"
      }
    ],
    "not_verified": [
      {
        "rule_id": "deeplink_lands_on_content",
        "reason": "link resolution needs a network run; this was an offline check."
      },
      {
        "rule_id": "links_resolve",
        "reason": "link resolution needs a network run; this was an offline check."
      }
    ],
    "checks": [
      {
        "rule_id": "brief_channel_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_segment_matches",
        "group": "briefed",
        "status": "failed"
      },
      {
        "rule_id": "brief_offer_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_subject_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_copy_matches",
        "group": "briefed",
        "status": "passed"
      },
      {
        "rule_id": "brief_send_time_matches",
        "group": "briefed",
        "status": "failed"
      },
      {
        "rule_id": "wa_template_chosen",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "wa_template_active",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "opt_in_not_bypassed",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "dnd_not_bypassed",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "fc_not_ignored",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "sms_promo_on_trans_route",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "campaign_named",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "subject_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "body_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens_subject",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unrecognised_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "personalisation_fallback",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "push_title_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "whatsapp_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_preview_text_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "email_subject_length",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_unicode_cost",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "links_resolve",
        "group": "tap",
        "status": "could_not_verify"
      },
      {
        "rule_id": "link_tokens_unresolved",
        "group": "tap",
        "status": "passed"
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "group": "tap",
        "status": "could_not_verify"
      }
    ],
    "duration_ms": 16
  },
  "GET /api/workspace/runs/run-101": {
    "id": "run-101",
    "checked_at": "2026-12-15T18:15:00+05:30",
    "checked_by": "Rohit",
    "story": "a new campaign with no row in the brief, so the brief checks could not run.",
    "campaign": {
      "name": "flash sale push",
      "channel": "push",
      "channel_label": "push",
      "subject": "Weekend sale",
      "body": "20% off everything this weekend. Use code WEEKEND.",
      "preview": null,
      "links": [
        "https://shop.example/weekend-offer"
      ],
      "audience": "all customers",
      "audience_count": 400000,
      "send_at": "2026-12-19T10:00:00+05:30",
      "settings": {
        "bypass_opt_in": false,
        "bypass_dnd": false,
        "ignore_fc": false,
        "message_type": "PROMO"
      },
      "template": null
    },
    "verdict": "clean",
    "brief_matched": false,
    "brief_match_reason": "no row in the sheet is a push campaign called 'flash sale push'.",
    "findings": [],
    "not_verified": [
      {
        "rule_id": "brief_channel_matches",
        "reason": "no row in the sheet is a push campaign called 'flash sale push'."
      },
      {
        "rule_id": "brief_copy_matches",
        "reason": "no row in the sheet is a push campaign called 'flash sale push'."
      },
      {
        "rule_id": "brief_offer_matches",
        "reason": "no row in the sheet is a push campaign called 'flash sale push'."
      },
      {
        "rule_id": "brief_segment_matches",
        "reason": "no row in the sheet is a push campaign called 'flash sale push'."
      },
      {
        "rule_id": "brief_send_time_matches",
        "reason": "no row in the sheet is a push campaign called 'flash sale push'."
      },
      {
        "rule_id": "brief_subject_matches",
        "reason": "no row in the sheet is a push campaign called 'flash sale push'."
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "reason": "link resolution needs a network run; this was an offline check."
      },
      {
        "rule_id": "links_resolve",
        "reason": "link resolution needs a network run; this was an offline check."
      }
    ],
    "checks": [
      {
        "rule_id": "brief_channel_matches",
        "group": "briefed",
        "status": "could_not_verify"
      },
      {
        "rule_id": "brief_segment_matches",
        "group": "briefed",
        "status": "could_not_verify"
      },
      {
        "rule_id": "brief_offer_matches",
        "group": "briefed",
        "status": "could_not_verify"
      },
      {
        "rule_id": "brief_subject_matches",
        "group": "briefed",
        "status": "could_not_verify"
      },
      {
        "rule_id": "brief_copy_matches",
        "group": "briefed",
        "status": "could_not_verify"
      },
      {
        "rule_id": "brief_send_time_matches",
        "group": "briefed",
        "status": "could_not_verify"
      },
      {
        "rule_id": "wa_template_chosen",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "wa_template_active",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "opt_in_not_bypassed",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "dnd_not_bypassed",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "fc_not_ignored",
        "group": "reach",
        "status": "passed"
      },
      {
        "rule_id": "sms_promo_on_trans_route",
        "group": "reach",
        "status": "not_applicable"
      },
      {
        "rule_id": "campaign_named",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "subject_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "body_present",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unresolved_tokens_subject",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "unrecognised_tokens",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "personalisation_fallback",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "sms_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "push_title_length",
        "group": "read",
        "status": "passed"
      },
      {
        "rule_id": "whatsapp_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_preview_text_present",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "email_subject_length",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "sms_unicode_cost",
        "group": "read",
        "status": "not_applicable"
      },
      {
        "rule_id": "links_resolve",
        "group": "tap",
        "status": "could_not_verify"
      },
      {
        "rule_id": "link_tokens_unresolved",
        "group": "tap",
        "status": "passed"
      },
      {
        "rule_id": "deeplink_lands_on_content",
        "group": "tap",
        "status": "could_not_verify"
      }
    ],
    "duration_ms": 16
  }
};
