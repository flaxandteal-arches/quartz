from django.db import migrations

from quartz.search_components.custom_filters import COMPONENT_NAME, details

STANDARD_SEARCH_VIEW_ID = "69695d63-6f03-4536-8da9-841b07116381"
LIFECYCLE_LAYOUT_SORTORDER = 6


def add_component(apps, schema_editor):
    SearchComponent = apps.get_model("models", "SearchComponent")
    component = SearchComponent.objects.create(**details)

    view = SearchComponent.objects.get(searchcomponentid=STANDARD_SEARCH_VIEW_ID)
    view.config["linkedSearchFilters"].append(
        {
            "componentname": COMPONENT_NAME,
            "searchcomponentid": str(component.searchcomponentid),
            "layoutSortorder": LIFECYCLE_LAYOUT_SORTORDER + 1,
        }
    )
    view.save()


def remove_component(apps, schema_editor):
    SearchComponent = apps.get_model("models", "SearchComponent")
    view = SearchComponent.objects.filter(
        searchcomponentid=STANDARD_SEARCH_VIEW_ID
    ).first()
    if view:
        view.config["linkedSearchFilters"] = [
            linked
            for linked in view.config["linkedSearchFilters"]
            if linked["componentname"] != COMPONENT_NAME
        ]
        view.save()
    SearchComponent.objects.filter(componentname=COMPONENT_NAME).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("quartz", "0013_single_pin_search_results"),
    ]

    operations = [
        migrations.RunPython(add_component, remove_component),
    ]
