from django.db import migrations


CATEGORIES = (
    ("Tech", "tech", "Technology, software, gadgets, and digital culture."),
    ("Space", "space", "Space exploration, astronomy, and discoveries."),
    ("Normal Blog", "normal-blog", "Everyday stories and general blog posts."),
    ("Other", "other", "Stories that don't fit another category."),
)


def seed_categories(apps, schema_editor):
    Category = apps.get_model("blog", "Category")
    for name, slug, description in CATEGORIES:
        Category.objects.get_or_create(
            slug=slug,
            defaults={"name": name, "description": description},
        )


def remove_seeded_categories(apps, schema_editor):
    Category = apps.get_model("blog", "Category")
    Category.objects.filter(slug__in=[item[1] for item in CATEGORIES]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("blog", "0005_category_tag_post_canonical_url_post_featured_image_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_categories, remove_seeded_categories),
    ]
