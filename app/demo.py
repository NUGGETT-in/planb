"""Synthetic five-channel scenarios, sent through the real capture/check pipeline."""
import csv
import io
import json

CHANNELS = ("push", "sms", "email", "whatsapp", "inapp")


def fields(channel, corrected=False):
    campaign = {"name": f"weekend offer {channel}", "channel": channel,
            "content": {"subject": "your weekend offer", "body": f"Save {'20' if corrected else '50'}% this weekend. Use WEEKEND. Terms apply.", "links": []},
            "audience": {"description": "engaged customers", "count": 1500},
            "schedule": {"send_at": "2026-10-10T10:00:00+05:30"}}
    if channel == "whatsapp":
        campaign["template"] = {"id": "synthetic-weekend-template", "status": "ACTIVE"}
    if channel == "email":
        campaign["content"]["preview"] = "your weekend offer is here"
    return campaign


def brief_bytes():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["campaign name", "channel", "subject", "approved copy", "copy status", "target audience"])
    for channel in CHANNELS:
        c = fields(channel, True)
        writer.writerow([c["name"], channel, c["content"]["subject"], c["content"]["body"], "approved", "engaged customers"])
    return output.getvalue().encode()


def capture_bytes(channel, corrected=False):
    if channel not in CHANNELS:
        raise ValueError("choose one of the five demo channels")
    campaign = fields(channel, corrected)
    return json.dumps({"log": {"version": "1.2", "entries": [{
        "request": {"method": "GET", "url": f"https://demo-platform.example/api/campaigns/{channel}"},
        "response": {"status": 200, "content": {"mimeType": "application/json", "text": json.dumps({"data": {"campaign": campaign}})}}
    }]}}).encode()
