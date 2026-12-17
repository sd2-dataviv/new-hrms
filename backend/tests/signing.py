"""28 O: a drawn signature for tests (a PNG data URL with a few strokes)."""
import base64
import io

from PIL import Image, ImageDraw


def drawing() -> str:
    img = Image.new("RGBA", (300, 100), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    d.line([(10, 70), (60, 20), (110, 80), (160, 25), (220, 75), (290, 30)], fill=(10, 10, 60, 255), width=5)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


SIG = drawing()


def signatory(db, c, hr):
    """48 A5: the joiner's company with this HR on its signatory list."""
    from app.models.org import LegalEntity
    from app.services import candidates, signatories
    ent = candidates.entity_of(db, c)
    if ent is None:
        ent = LegalEntity(name="ABC Industries", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india",
                          is_default=True)
        db.add(ent)
        db.commit()
        if c.location is not None:
            c.location.entity_id = ent.id
            db.commit()
    mine = next((x for x in signatories.listed(db, ent.id) if x["person_id"] == hr.id), None)
    return mine["id"] if mine else signatories.add(db, hr, ent.id, hr.id, "HR Head", "Board resolution").id


def company_signs(db, o, hr):
    """The company's signature on a draft letter, so it can go out."""
    from app.services import candidates, signatories
    signatories.ask(db, o, hr, signatories.pick(db, o.candidate, hr, signatory(db, o.candidate, hr)))
    db.commit()
    return signatories.sign(db, o, hr, candidates.drawing_bytes(SIG))


def signatory_http(client, h, cid) -> int:
    """Over HTTP: the signed-in HR person on the joiner's company's signatory list."""
    me = client.get("/api/auth/me", headers=h).json()["id"]
    got = client.get(f"/api/candidates/{cid}/signatories", headers=h).json()
    mine = next((x["id"] for x in got["signatories"] if x["person_id"] == me), None)
    if mine:
        return mine
    r = client.post(f"/api/org/entities/{got['entity_id']}/signatories", headers=h,
                    json={"person_id": me, "designation": "HR Head", "authority": "Board resolution"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def offer_signed_http(client, h, cid, oid) -> None:
    """Over HTTP: the company's signature on a draft offer."""
    r = client.post(f"/api/offers/{oid}/signatory", headers=h, json={"signatory_id": signatory_http(client, h, cid)})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/letters/{oid}/sign", headers=h, json={"drawing": SIG})
    assert r.status_code == 200 and r.json()["status"] == "signed", r.text


def appointment_sent_http(client, h, cid) -> dict:
    """Over HTTP: the appointment letter made, signed for the company and sent."""
    a = client.post(f"/api/candidates/{cid}/appointment", headers=h, json={"signatory_id": signatory_http(client, h, cid)})
    assert a.status_code == 201, a.text
    r = client.post(f"/api/letters/{a.json()['id']}/sign", headers=h, json={"drawing": SIG})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/candidates/{cid}/appointment/send", headers=h)
    assert r.status_code == 200, r.text
    return r.json()
