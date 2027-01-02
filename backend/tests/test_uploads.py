"""The list of saved files, and deleting a file with everything that came from it.

Uses the small gym of test_payment_import.py: Asha and Bala in branch 1, who came from no file.
"""

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.auth import get_current_user
from app.helpers.models import Campaign, CampaignDraft, Member, Payment, Upload
from app.main import app
from app.management import uploads
from test_payment_import import (  # noqa: F401 (engine, client and learned are fixtures)
    ASHA, TODAY, client, engine, excel, learned, login_as, member, payments_in, upload,
)

MEMBER_HEADER = ["Full Name", "Phone", "Join Date", "Expiry Date"]
CHITRA = "9000000001"


@pytest.fixture(autouse=True)
def learned_after_delete(monkeypatch):
    calls = []
    monkeypatch.setattr(uploads, "learn_from_payments", lambda engine, today: calls.append(today))
    return calls


def save_payments(client, *rows, name="payments.xlsx"):
    assert upload(client, excel(*rows), save=True, name=name).status_code == 201


def save_members(client, *rows, name="members.xlsx"):
    files = {"file": (name, excel(*rows, header=MEMBER_HEADER))}
    assert client.post("/members/import", files=files, data={"branch_id": "1"}).status_code == 201


def files(client, kind):
    return client.get("/uploads", params={"kind": kind}).json()


def delete(client, kind, name):
    file = next(file for file in files(client, kind) if file["file_name"] == name)
    return client.delete(f"/uploads/{file['id']}")


def values(engine, member_id):
    found = member(engine, member_id)
    return found.expiry_date, found.plan_id, found.has_pt, found.pt_package_id


MONTHLY = [ASHA, "", "10/12/2026", 2000, "Membership", "Monthly"]
QUARTERLY = [ASHA, "", "12/12/2026", 5500, "Membership", "Quarterly"]
PT = [ASHA, "", "11/12/2026", 9000, "PT", "PT 12"]


def test_the_list_shows_the_saved_files_newest_first(client):
    upload(client, excel(MONTHLY))  # only a preview
    save_payments(client, ["", "", "", "", "", "x"], name="all_bad.xlsx")
    assert files(client, "payments") == []
    save_payments(client, MONTHLY, name="one.xlsx")
    save_payments(client, QUARTERLY, PT, name="two.xlsx")
    save_members(client, ["Chitra", CHITRA, "01/12/2026", "01/01/2027"])
    found = files(client, "payments")
    assert [(file["file_name"], file["row_count"], file["branch_name"]) for file in found] == [
        ("two.xlsx", 2, "Adyar"), ("one.xlsx", 1, "Adyar"),
    ]
    assert [file["file_name"] for file in files(client, "members")] == ["members.xlsx"]


def test_deleting_payments_puts_the_member_back(client, engine, learned_after_delete):
    before = values(engine, 1)
    save_payments(client, MONTHLY, PT)
    assert values(engine, 1) != before
    assert delete(client, "payments", "payments.xlsx").status_code == 204
    assert values(engine, 1) == before
    assert payments_in(engine) == [] and files(client, "payments") == []
    assert learned_after_delete == [TODAY]
    save_payments(client, MONTHLY)  # the same file can be uploaded again
    assert len(payments_in(engine)) == 1


def test_deleting_an_older_file_keeps_the_newer_ones(client, engine):
    before = values(engine, 1)
    save_payments(client, MONTHLY, PT, name="one.xlsx")
    save_payments(client, QUARTERLY, name="two.xlsx")
    assert values(engine, 1) == (date(2027, 4, 25), 2, True, 1)  # 1 + 3 months

    delete(client, "payments", "one.xlsx")
    assert values(engine, 1) == (date(2027, 3, 25), 2, False, None)  # only the 3 months
    assert [payment.plan_id for payment in payments_in(engine)] == [2]
    delete(client, "payments", "two.xlsx")
    assert values(engine, 1) == before


def test_deleting_members_deletes_only_those_of_the_file(client, engine):
    save_members(client, ["Chitra", CHITRA, "01/12/2026", "01/01/2027"])
    assert delete(client, "members", "members.xlsx").status_code == 204
    with Session(engine) as session:
        assert session.scalars(select(Member.full_name).order_by(Member.id)).all() == ["Asha", "Bala"]
        assert session.scalars(select(Upload)).all() == []


def test_members_with_payments_stay_until_the_payments_file_is_deleted(client, engine):
    save_members(client, ["Chitra", CHITRA, "01/12/2026", "01/01/2027"])
    save_payments(client, [CHITRA, "", "10/12/2026", 2000, "Membership", "Monthly"], name="paid.xlsx")
    response = delete(client, "members", "members.xlsx")
    assert response.status_code == 409 and "paid.xlsx" in response.json()["detail"]
    assert len(files(client, "members")) == 1 and len(payments_in(engine)) == 1

    assert delete(client, "payments", "paid.xlsx").status_code == 204
    assert delete(client, "members", "members.xlsx").status_code == 204


def test_the_messages_of_deleted_members_go_too(client, engine):
    save_members(client, ["Chitra", CHITRA, "01/12/2026", "01/01/2027"])
    with Session(engine) as session:
        chitra = session.scalar(select(Member.id).where(Member.phone == CHITRA))
        session.add_all([
            Campaign(id=1, branch_id=1, campaign_type="renewal"),  # only for Chitra
            Campaign(id=2, branch_id=1, campaign_type="renewal"),  # also for Asha
        ])
        session.flush()
        session.add_all([
            CampaignDraft(campaign_id=1, member_id=chitra, message="Hi"),
            CampaignDraft(campaign_id=2, member_id=chitra, message="Hi"),
            CampaignDraft(campaign_id=2, member_id=1, message="Hi"),
        ])
        session.commit()
    assert delete(client, "members", "members.xlsx").status_code == 204
    with Session(engine) as session:
        assert session.scalars(select(Campaign.id)).all() == [2]
        assert session.scalars(select(CampaignDraft.member_id)).all() == [1]


def test_a_manager_cannot_see_or_delete_files(client, engine):
    save_payments(client, MONTHLY)
    upload_id = files(client, "payments")[0]["id"]
    login_as("manager", branch_id=1)  # also not in their own branch
    assert client.get("/uploads", params={"kind": "payments"}).status_code == 403
    assert client.delete(f"/uploads/{upload_id}").status_code == 403
    assert len(payments_in(engine)) == 1


def test_a_file_can_be_deleted_only_once(client):
    save_payments(client, MONTHLY)
    upload_id = files(client, "payments")[0]["id"]
    assert client.delete(f"/uploads/{upload_id}").status_code == 204
    assert client.delete(f"/uploads/{upload_id}").status_code == 404


def test_login_needed(client):
    del app.dependency_overrides[get_current_user]
    assert client.get("/uploads", params={"kind": "members"}).status_code == 401
    assert client.delete("/uploads/1").status_code == 401
