# 28-Dec: the market prices read on 23-Dec go into the price list, once. 0035_price_list_rows.json next to this file is a
# frozen copy only this migration reads: never change it, prices change on the Price list page.
# Safe to run again: a key that is already there is left as it is, so a price somebody changed is never overwritten.
import datetime
import json
from decimal import Decimal
from pathlib import Path

from django.db import migrations

ROWS = Path(__file__).with_name("0035_price_list_rows.json")
KINDS = {"INR/kg": "material", "INR/piece": "bought", "INR/hour": "machine"}
TEXTS = ("name", "specification", "unit", "price_date", "confidence", "basis", "quantity")


def money(value):
    return None if value is None else Decimal(str(value)).quantize(Decimal("0.01"))


def fill(apps, schema_editor):
    rows = apps.get_model("portal", "PriceListEntry").objects.using(schema_editor.connection.alias)
    for entry in json.loads(ROWS.read_text(encoding="utf-8")):
        rows.get_or_create(key=entry["key"], defaults={
            **{name: entry[name] or "" for name in TEXTS}, "kind": KINDS[entry["unit"]],
            "price": money(entry["typical"]), "market_price": money(entry["typical"]),
            "low": money(entry["low"]), "high": money(entry["high"]), "gst_included": entry["gst_included"],
            "read_on": datetime.date.fromisoformat(entry["read_on"]), "sources": entry["sources"], "status": "market"})


def take_out(apps, schema_editor):
    """Only the rows nobody changed go; a changed or confirmed price stays."""
    rows = apps.get_model("portal", "PriceListEntry").objects.using(schema_editor.connection.alias)
    keys = [entry["key"] for entry in json.loads(ROWS.read_text(encoding="utf-8"))]
    rows.filter(key__in=keys, updated_at__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0034_price_list'),
    ]

    operations = [
        migrations.RunPython(fill, take_out),
    ]
