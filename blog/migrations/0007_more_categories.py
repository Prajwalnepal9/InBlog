from django.db import migrations


CATEGORIES = (
    ("Science", "science", "Research, experiments, and new discoveries."),
    ("Business", "business", "Entrepreneurship, careers, and the economy."),
    ("Culture", "culture", "Art, society, media, and shared ideas."),
    ("Education", "education", "Learning, teaching, and useful knowledge."),
    ("Environment", "environment", "Nature, climate, and sustainability."),
    ("Food", "food", "Food, cooking, and the stories around what we eat."),
    ("Health & Wellness", "health-wellness", "Health, wellbeing, and mindful living."),
    ("Lifestyle", "lifestyle", "Everyday life, habits, and personal experiences."),
    ("Travel", "travel", "Places, journeys, and travel experiences."),
    ("Books & Writing", "books-writing", "Reading, authors, and the craft of writing."),
    ("Creativity", "creativity", "Creative practice, design, and making things."),
    ("Personal Finance", "personal-finance", "Money, saving, and practical finance."),
)


def add_categories(apps, schema_editor):
    Category = apps.get_model("blog", "Category")
    for name, slug, description in CATEGORIES:
        Category.objects.get_or_create(
            slug=slug,
            defaults={"name": name, "description": description},
        )


def remove_categories(apps, schema_editor):
    Category = apps.get_model("blog", "Category")
    Category.objects.filter(slug__in=[item[1] for item in CATEGORIES]).delete()


class Migration(migrations.Migration):
    dependencies = [("blog", "0006_seed_core_categories")]

    operations = [
        migrations.RunPython(add_categories, remove_categories),
    ]
