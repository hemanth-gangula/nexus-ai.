"""Shared helpers for the Module 12 (org management / RBAC / audit) tests."""

PASSWORD = "correct-horse-battery-staple"
SALES_CSV = b"region,revenue\nEast,100\nWest,200\nEast,150\n"


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def register(client, email: str, org_name: str = "Acme Corp") -> tuple[str, str]:
    """Registers a new user with their own organization; returns (token, org_id)."""
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": email.split("@")[0], "organization_name": org_name},
    )
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers=auth(token))
    return token, me.json()["memberships"][0]["organization_id"]


async def invite(client, token: str, org_id: str, email: str, role: str):
    return await client.post(
        f"/api/v1/organizations/{org_id}/invitations", headers=auth(token), json={"email": email, "role": role}
    )


async def register_via_invite(client, invite_token: str, email: str):
    return await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Invitee", "invite_token": invite_token},
    )


async def add_member(client, owner_token: str, org_id: str, email: str, role: str) -> str:
    """Invites `email` as `role` and registers them through the link; returns their token."""
    r = await invite(client, owner_token, org_id, email, role)
    assert r.status_code == 201, r.text
    r = await register_via_invite(client, r.json()["token"], email)
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


async def user_id_of(client, token: str) -> str:
    return (await client.get("/api/v1/auth/me", headers=auth(token))).json()["id"]


async def upload_csv(client, token: str, org_id: str):
    return await client.post(
        "/api/v1/ingestion/upload",
        headers=auth(token),
        data={"organization_id": org_id},
        files={"file": ("sales.csv", SALES_CSV, "text/csv")},
    )
