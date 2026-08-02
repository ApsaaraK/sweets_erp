"""Backfills barcodes for existing RawMaterial/Product rows with a blank barcode."""

from django.db import migrations


def backfill_barcodes(apps, schema_editor):
    RawMaterial = apps.get_model("inventory", "RawMaterial")
    Product = apps.get_model("inventory", "Product")
    BarcodeSequence = apps.get_model("inventory", "BarcodeSequence")

    def next_code(prefix):
        seq, _ = BarcodeSequence.objects.get_or_create(prefix=prefix)
        seq.last_number += 1
        seq.save(update_fields=["last_number"])
        return f"{prefix}-{seq.last_number:06d}"

    for material in RawMaterial.objects.filter(barcode__isnull=True):
        material.barcode = next_code("RM")
        material.save(update_fields=["barcode"])

    for product in Product.objects.filter(barcode__isnull=True):
        product.barcode = next_code("FG")
        product.save(update_fields=["barcode"])


def reverse_noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0002_barcodesequence_alter_product_barcode_and_more"),
    ]

    operations = [migrations.RunPython(backfill_barcodes, reverse_noop)]