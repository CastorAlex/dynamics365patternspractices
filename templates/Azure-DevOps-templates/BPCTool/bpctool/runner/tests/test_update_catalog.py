from unittest.mock import Mock

import pytest

from app.catalog_import import WorkItemDraft
from app.mapping import TemplateMapping
from update_catalog import MICROSOFT_ID, apply, plan


@pytest.fixture
def case():
    client = Mock(organization_url="https://dev.azure.com/org")
    client.get_work_items_batch.return_value = [{"id": 42, "fields": {
        "System.Rev": 7, "System.TeamProject": "Demo", "System.WorkItemType": "Epic",
        MICROSOFT_ID: "abc", "System.Title": "Old",
    }}]
    draft = WorkItemDraft("key", None, "Epic", "New", {
        MICROSOFT_ID: "abc", "System.Title": "New", "System.State": "Active",
    }, "catalog.xlsx", 2)
    return client, "Demo", [draft], [{"Key": "key", "WorkItemId": "42"}], TemplateMapping()


def test_review_and_apply(case):
    client = case[0]
    preview = plan(*case, {"System.Title"})
    client.patch.assert_not_called()
    with pytest.raises(ValueError):
        apply(client, preview, {})
    client.patch.assert_not_called()
    apply(client, preview, preview)
    client.patch.assert_called_once_with("/_apis/wit/workitems/42", [
        {"op": "test", "path": "/rev", "value": 7},
        {"op": "add", "path": "/fields/System.Title", "value": "New"},
    ], project="Demo", content_type="application/json-patch+json")


@pytest.mark.parametrize("field", ["System.State", MICROSOFT_ID, "System.Tags"])
def test_protected(case, field):
    with pytest.raises(ValueError):
        plan(*case, {field})


def test_wrong_identity(case):
    case[2][0].fields[MICROSOFT_ID] = "other"
    with pytest.raises(ValueError):
        plan(*case, {"System.Title"})


def test_duplicate_map(case):
    case[3].append(case[3][0])
    with pytest.raises(ValueError):
        plan(*case, {"System.Title"})
